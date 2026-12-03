"""Dashboard and reports: compare models.py results with direct SQL."""
from decimal import Decimal

import models


def test_dashboard_counts_match_sql(sql):
    counts = models.dashboard_counts()
    one = lambda q, p=(): list(sql(q, p)[0].values())[0]  # noqa: E731
    assert counts["customers"] == one("SELECT COUNT(*) FROM customer") == 5
    assert counts["vehicles"] == one("SELECT COUNT(*) FROM vehicle") == 7
    assert counts["open_repairs"] == one("SELECT COUNT(*) FROM repair_order WHERE status <> 'Completed'") == 3
    assert counts["upcoming_appointments"] == one(
        "SELECT COUNT(*) FROM appointment WHERE status = 'Scheduled' AND scheduled_at >= NOW()")
    assert counts["low_stock_parts"] == one(
        "SELECT COUNT(*) FROM part WHERE stock_quantity <= %s", (models.LOW_STOCK_THRESHOLD,))
    assert counts["unpaid_invoices"] == one("SELECT COUNT(*) FROM invoice WHERE payment_status = 'Unpaid'") == 2
    assert counts["ready_to_invoice"] == 0
    # Unpaid: invoice 4 (150.00 + 2 x 16.75) + invoice 6 (160.00 + 4 x 14.50 + 22.00 + 12.50)
    assert counts["outstanding"] == Decimal("183.50") + Decimal("252.50")


def test_low_stock_report():
    low = models.list_parts(low_stock=True)
    assert {p["part_name"] for p in low} == {"Windshield Wiper Set", "Serpentine Belt"}
    assert all(p["stock_quantity"] <= models.LOW_STOCK_THRESHOLD for p in low)


def test_low_stock_updates_after_part_use():
    models.add_part_to_repair(9, 5, 1)  # Car Battery 6 -> 5, now at the threshold
    assert "Car Battery" in {p["part_name"] for p in models.list_parts(low_stock=True)}
    assert models.dashboard_counts()["low_stock_parts"] == 3


def test_repair_status_report(sql):
    expected = {r["status"]: r["n"] for r in sql("SELECT status, COUNT(*) AS n FROM repair_order GROUP BY status")}
    assert {r["status"]: r["repairs"] for r in models.report_repair_status()} == expected
    assert expected == {"Completed": 6, "In Progress": 2, "Pending": 1}


def test_monthly_revenue_matches_sql(sql):
    rows = models.report_monthly_revenue()
    direct = sql("""SELECT SUM(ro.labor_cost) AS labor,
                           SUM((SELECT COALESCE(SUM(quantity_used * unit_price_at_use), 0)
                                FROM repair_part rp WHERE rp.repair_id = ro.repair_id)) AS parts
                    FROM invoice i JOIN repair_order ro ON ro.repair_id = i.repair_id""")[0]
    assert sum(r["labor"] for r in rows) == direct["labor"]
    assert sum(r["parts"] for r in rows) == direct["parts"]
    assert sum(r["invoices"] for r in rows) == 6
    for r in rows:
        assert r["total"] == r["labor"] + r["parts"]
        assert r["collected"] <= r["total"]


def test_mechanic_workload_matches_sql(sql):
    direct = {r["mechanic_id"]: r for r in sql(
        """SELECT mechanic_id, COUNT(*) AS total, SUM(status = 'Completed') AS completed
           FROM repair_order GROUP BY mechanic_id""")}
    for m in models.report_mechanic_workload():
        d = direct.get(m["mechanic_id"])
        assert m["total_repairs"] == (d["total"] if d else 0)
        assert m["completed"] == (d["completed"] if d else 0)


def test_customer_spend_totals_match_invoices():
    spend = models.report_customer_spend()
    invoices = models.list_invoices()
    assert sum(c["billed"] for c in spend) == sum(i["total_cost"] for i in invoices)
    assert sum(c["outstanding"] for c in spend) == models.dashboard_counts()["outstanding"]


def test_top_parts_revenue_matches_sql(sql):
    direct = {r["part_id"]: r["revenue"] for r in sql(
        "SELECT part_id, SUM(quantity_used * unit_price_at_use) AS revenue FROM repair_part GROUP BY part_id")}
    for p in models.report_top_parts(limit=100):
        assert p["revenue"] == direct[p["part_id"]]
