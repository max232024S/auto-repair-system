"""End-to-end: the brake-replacement demo, driven through the real web pages
(signed in, with CSRF tokens), checking the database after each step."""
import re
from datetime import date, datetime, timedelta
from decimal import Decimal


def _new_id(response, prefix):
    assert response.status_code == 302, response.get_data(as_text=True)[:500]
    match = re.search(rf"/{prefix}/(\d+)", response.headers["Location"])
    assert match, response.headers["Location"]
    return int(match.group(1))


def test_brake_replacement_workflow(staff, sql):
    post = lambda path, **data: staff.post(path, data={**data, "csrf_token": staff.csrf})  # noqa: E731

    # 1. Customer and vehicle
    customer_id = _new_id(post("/customers/new", first_name="Dana", last_name="Lee",
                               email="dana.lee@example.com", phone="540-555-0150"), "customers")
    vehicle_id = _new_id(post("/vehicles/new", customer_id=customer_id, vin="1FTFW1E50JFA00001",
                              make="Ford", model="F-150", model_year=2018, mileage=72000), "vehicles")

    # 2. Appointment (must be in the future)
    when = (datetime.now() + timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    response = post("/appointments/new", vehicle_id=vehicle_id,
                    scheduled_at=when.strftime("%Y-%m-%dT%H:%M"), reason="Grinding brakes", status="Scheduled")
    assert response.status_code == 302, response.get_data(as_text=True)[:800]
    appointment_id = sql("SELECT appointment_id FROM appointment WHERE vehicle_id = %s", (vehicle_id,))[0]["appointment_id"]

    # 3 + 4. Repair order with a mechanic (David Martinez, Brake Systems)
    today = date.today().isoformat()
    repair_fields = dict(vehicle_id=vehicle_id, mechanic_id=2, appointment_id=appointment_id,
                         description="Replace front brake pads", date_opened=today, labor_cost="120.00")
    repair_id = _new_id(post("/repairs/new", status="In Progress", date_completed="", **repair_fields), "repairs")
    assert sql("SELECT status FROM appointment WHERE appointment_id = %s", (appointment_id,))[0]["status"] == "Completed"

    # 5. Parts: stock goes down
    stock_before = sql("SELECT stock_quantity FROM part WHERE part_id = 3")[0]["stock_quantity"]
    assert post(f"/repairs/{repair_id}/parts", part_id=3, quantity=1).status_code == 302
    assert post(f"/repairs/{repair_id}/parts", part_id=9, quantity=1).status_code == 302
    assert sql("SELECT stock_quantity FROM part WHERE part_id = 3")[0]["stock_quantity"] == stock_before - 1
    # Asking for more than is in stock is refused with a message, not an error page.
    too_many = post(f"/repairs/{repair_id}/parts", part_id=12, quantity=99)
    assert too_many.status_code == 400 and "in stock" in too_many.get_data(as_text=True)

    # 6. Complete the repair
    response = post(f"/repairs/{repair_id}/edit", status="Completed", date_completed=today, **repair_fields)
    assert response.status_code == 302, response.get_data(as_text=True)[:800]

    # 7. Invoice: 120.00 labor + 85.00 brake pads + 18.00 brake fluid
    invoice_id = _new_id(post(f"/repairs/{repair_id}/invoice"), "invoices")
    invoice = sql("""SELECT i.payment_status, ro.labor_cost,
                            (SELECT SUM(quantity_used * unit_price_at_use) FROM repair_part WHERE repair_id = ro.repair_id) AS parts
                     FROM invoice i JOIN repair_order ro ON ro.repair_id = i.repair_id
                     WHERE i.invoice_id = %s""", (invoice_id,))[0]
    assert invoice["labor_cost"] + invoice["parts"] == Decimal("223.00")
    assert "$223.00" in staff.get(f"/invoices/{invoice_id}").get_data(as_text=True)

    # Invoiced repairs are locked
    locked = post(f"/repairs/{repair_id}/parts", part_id=1, quantity=1)
    assert locked.status_code == 400

    # 8. Payment
    assert post(f"/invoices/{invoice_id}/payment", payment_status="Paid").status_code == 302
    assert sql("SELECT payment_status FROM invoice WHERE invoice_id = %s", (invoice_id,))[0]["payment_status"] == "Paid"

    # 9. History and dashboard
    assert "Replace front brake pads" in staff.get(f"/vehicles/{vehicle_id}").get_data(as_text=True)
    assert staff.get("/").status_code == 200
    assert staff.get("/reports/").status_code == 200


def test_every_list_page_renders(staff):
    for path in ["/", "/appointments/", "/appointments/?view=all", "/repairs/", "/repairs/?status=Pending",
                 "/invoices/", "/customers/", "/customers/1", "/vehicles/", "/vehicles/1", "/parts/",
                 "/parts/?low=1", "/mechanics/", "/reports/", "/repairs/2", "/invoices/2"]:
        response = staff.get(path)
        assert response.status_code == 200, path


def test_missing_records_give_404(staff):
    assert staff.get("/customers/9999").status_code == 404
    assert staff.get("/api/repairs/9999").status_code == 404
