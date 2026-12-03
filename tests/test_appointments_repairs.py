"""Appointments and repair orders: cross-table rules and status/date rules."""
from datetime import date, datetime, timedelta

import mysql.connector
import pytest

import models
from validation import validate_appointment, validate_repair

TOMORROW = (datetime.now() + timedelta(days=1)).replace(microsecond=0)


def _repair(**overrides):
    values = {"vehicle_id": 3, "mechanic_id": 2, "appointment_id": 10,
              "description": "Replace tires", "status": "Pending",
              "date_opened": date.today(), "date_completed": None, "labor_cost": "60.00"}
    values.update(overrides)
    return values


def test_create_appointment_for_existing_vehicle():
    values = {"vehicle_id": 4, "scheduled_at": TOMORROW, "reason": "Brake check", "status": "Scheduled"}
    assert models.check_appointment_rules(values) == {}
    new_id = models.create_appointment(values)
    appt = models.get_appointment(new_id)
    assert appt["vehicle_id"] == 4 and appt["status"] == "Scheduled" and appt["repair_id"] is None


def test_appointment_for_missing_vehicle():
    values = {"vehicle_id": 9999, "scheduled_at": TOMORROW, "reason": "x", "status": "Scheduled"}
    assert "vehicle_id" in models.check_appointment_rules(values)
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_appointment(values)
    assert exc.value.errno == 1452


def test_new_appointment_cannot_be_in_the_past():
    past = (datetime.now() - timedelta(days=1)).isoformat(timespec="minutes")
    _, errors = validate_appointment({"vehicle_id": 1, "scheduled_at": past, "reason": "x"}, is_new=True)
    assert "scheduled_at" in errors


def test_create_repair_marks_appointment_completed():
    assert models.check_repair_refs(_repair()) == {}
    new_id = models.create_repair(_repair())
    assert models.get_repair(new_id)["appointment_id"] == 10
    assert models.get_appointment(10)["status"] == "Completed"


@pytest.mark.parametrize("overrides, field", [
    ({"mechanic_id": 9999}, "mechanic_id"),
    ({"vehicle_id": 9999}, "vehicle_id"),
    ({"appointment_id": 9999}, "appointment_id"),
    ({"vehicle_id": 1}, "appointment_id"),               # appointment 10 is for vehicle 3
    ({"vehicle_id": 2, "appointment_id": 12}, "appointment_id"),  # canceled appointment
    ({"vehicle_id": 1, "appointment_id": 1}, "appointment_id"),   # already has repair order 1
])
def test_repair_reference_rules(overrides, field):
    assert field in models.check_repair_refs(_repair(**overrides))


def test_database_enforces_one_repair_per_appointment(sql):
    """Even if the app's check were skipped, UNIQUE(appointment_id) blocks it."""
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_repair(_repair(vehicle_id=1, appointment_id=1))
    assert exc.value.errno == 1062
    assert sql("SELECT COUNT(*) AS n FROM repair_order WHERE appointment_id = 1")[0]["n"] == 1


def test_database_rejects_missing_mechanic():
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_repair(_repair(mechanic_id=9999))
    assert exc.value.errno == 1452


def test_failed_repair_insert_leaves_appointment_unchanged():
    with pytest.raises(mysql.connector.Error):
        models.create_repair(_repair(mechanic_id=9999))
    assert models.get_appointment(10)["status"] == "Scheduled"


@pytest.mark.parametrize("overrides, message_part", [
    ({"status": "Completed"}, "needs a completion date"),
    ({"status": "Pending", "date_completed": "2026-11-01"}, "Only completed repairs"),
    ({"status": "Completed", "date_opened": "2026-11-10", "date_completed": "2026-11-01"}, "before the date opened"),
    ({"status": "Done"}, None),
])
def test_repair_status_and_completion_rules(overrides, message_part):
    data = {**_repair(), "date_opened": "2026-11-05", "date_completed": "", **overrides}
    _, errors = validate_repair(data)
    field = "status" if message_part is None else "date_completed"
    assert field in errors
    if message_part:
        assert message_part in errors[field]


def test_negative_labor_rejected():
    _, errors = validate_repair({**_repair(), "date_opened": "2026-11-05", "labor_cost": "-5"})
    assert "labor_cost" in errors


def test_valid_completion():
    values, errors = validate_repair({**_repair(), "status": "Completed",
                                      "date_opened": "2026-11-05", "date_completed": "2026-11-06"})
    assert errors == {}
    assert values["date_completed"] == date(2026, 11, 6)


def test_cannot_cancel_appointment_with_repair():
    with pytest.raises(models.RuleError):
        models.cancel_appointment(1)
    errors = models.check_appointment_rules(
        {"vehicle_id": 1, "scheduled_at": TOMORROW, "reason": "x", "status": "Canceled"}, appointment_id=1)
    assert "status" in errors


def test_cannot_move_appointment_with_repair_to_other_vehicle():
    errors = models.check_appointment_rules(
        {"vehicle_id": 2, "scheduled_at": TOMORROW, "reason": "x", "status": "Completed"}, appointment_id=1)
    assert "vehicle_id" in errors


def test_cancel_scheduled_appointment():
    models.cancel_appointment(11)
    assert models.get_appointment(11)["status"] == "Canceled"
    with pytest.raises(models.RuleError):
        models.cancel_appointment(11)  # already canceled


def test_update_repair_status():
    models.update_repair(9, _repair(vehicle_id=7, mechanic_id=4, appointment_id=9, status="In Progress",
                                    date_opened=date(2026, 11, 20)))
    assert models.get_repair(9)["status"] == "In Progress"


def test_invoiced_repair_cannot_be_edited():
    assert "_form" in models.check_repair_refs(_repair(vehicle_id=1, appointment_id=1), repair_id=1)
    # And the model refuses it too, even if the route-level check were skipped.
    with pytest.raises(models.RuleError):
        models.update_repair(1, _repair(vehicle_id=1, appointment_id=1, labor_cost="1.00"))
    assert str(models.get_repair(1)["labor_cost"]) == "45.00"
