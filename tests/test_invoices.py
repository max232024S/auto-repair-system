"""Invoices: creation rules, totals, payment status and the invoiced-repair lock."""
from datetime import date
from decimal import Decimal

import mysql.connector
import pytest

import models


def complete_repair_9():
    """Seed repair 9 is Pending; mark it Completed so it can be invoiced."""
    models.update_repair(9, {"vehicle_id": 7, "mechanic_id": 4, "appointment_id": 9,
                             "description": "Oil change and tire inspection", "status": "Completed",
                             "date_opened": date(2026, 11, 20), "date_completed": date(2026, 11, 21),
                             "labor_cost": Decimal("45.00")})


def test_create_invoice_for_completed_repair():
    complete_repair_9()
    invoice_id = models.create_invoice(9)
    invoice = models.get_invoice(invoice_id)
    assert invoice["repair_id"] == 9
    assert invoice["payment_status"] == "Unpaid"
    assert invoice["issue_date"] == date.today()


def test_only_completed_repairs_can_be_invoiced(sql):
    with pytest.raises(models.RuleError):
        models.create_invoice(8)  # In Progress
    assert sql("SELECT COUNT(*) AS n FROM invoice WHERE repair_id = 8")[0]["n"] == 0


def test_only_one_invoice_per_repair(sql):
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_invoice(1)  # already has invoice 1
    assert exc.value.errno == 1062
    assert sql("SELECT COUNT(*) AS n FROM invoice WHERE repair_id = 1")[0]["n"] == 1


def test_invoice_total_is_labor_plus_parts_at_historical_price(sql):
    # Repair 2: labor 180.00 + brake pads 85.00 + 75.00 + brake fluid 18.00
    invoice = models.get_invoice(2)
    assert invoice["labor_cost"] == Decimal("180.00")
    assert invoice["parts_total"] == Decimal("178.00")
    assert invoice["total_cost"] == Decimal("358.00")

    sql("UPDATE part SET unit_price = unit_price * 2 WHERE part_id IN (3, 4, 9)")
    assert models.get_invoice(2)["total_cost"] == Decimal("358.00")


def test_invoice_totals_match_direct_sql(sql):
    expected = {r["invoice_id"]: r["total"] for r in sql(
        """SELECT i.invoice_id,
                  ro.labor_cost + COALESCE(SUM(rp.quantity_used * rp.unit_price_at_use), 0) AS total
           FROM invoice i JOIN repair_order ro ON ro.repair_id = i.repair_id
           LEFT JOIN repair_part rp ON rp.repair_id = ro.repair_id
           GROUP BY i.invoice_id, ro.labor_cost""")}
    assert {i["invoice_id"]: i["total_cost"] for i in models.list_invoices()} == expected


def test_new_invoice_includes_parts_added_before_invoicing():
    models.add_part_to_repair(9, 1, 1)  # 32.99
    models.add_part_to_repair(9, 2, 1)  # 12.50
    complete_repair_9()
    invoice = models.get_invoice(models.create_invoice(9))
    assert invoice["total_cost"] == Decimal("45.00") + Decimal("32.99") + Decimal("12.50")


def test_payment_status_updates():
    models.set_invoice_payment(4, "Paid")
    assert models.get_invoice(4)["payment_status"] == "Paid"
    assert [i["invoice_id"] for i in models.list_invoices(payment_status="Unpaid")] == [6]
    models.set_invoice_payment(4, "Unpaid")
    assert models.get_invoice(4)["payment_status"] == "Unpaid"


def test_invoiced_repair_is_locked(sql):
    stock_before = models.get_part(1)["stock_quantity"]
    with pytest.raises(models.RuleError):
        models.add_part_to_repair(4, 1, 1)
    with pytest.raises(models.RuleError):
        models.remove_part_from_repair(4, 10)
    with pytest.raises(models.RuleError):
        models.update_repair(4, {"vehicle_id": 3, "mechanic_id": 3, "appointment_id": 4,
                                 "description": "changed", "status": "Completed",
                                 "date_opened": date(2026, 10, 21), "date_completed": date(2026, 10, 22),
                                 "labor_cost": Decimal("1.00")})
    with pytest.raises(mysql.connector.Error) as exc:
        models.delete_repair(4)
    assert exc.value.errno == 1451
    assert models.get_invoice(4)["total_cost"] == Decimal("183.50")
    assert models.get_part(1)["stock_quantity"] == stock_before


def test_void_unpaid_invoice_unlocks_repair():
    models.void_invoice(4)
    assert models.repair_invoice(4) is None
    models.add_part_to_repair(4, 1, 1)  # allowed again


def test_paid_invoice_cannot_be_voided():
    with pytest.raises(models.RuleError):
        models.void_invoice(1)
    assert models.get_invoice(1) is not None
