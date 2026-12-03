"""Customers and vehicles: creation, uniqueness and foreign-key rules."""
import mysql.connector
import pytest

import db
import models
from validation import validate_customer, validate_vehicle

NEW_CUSTOMER = {"first_name": "Test", "last_name": "Driver",
                "email": "test.driver@example.com", "phone": "540-555-0199"}
NEW_VIN = "2T1BURHE5JC123456"


def _vehicle(**overrides):
    values = {"customer_id": 1, "vin": NEW_VIN, "make": "Toyota", "model": "Corolla",
              "model_year": 2018, "mileage": 60000}
    values.update(overrides)
    return values


def test_create_and_get_customer(sql):
    new_id = models.create_customer(NEW_CUSTOMER)
    customer = models.get_customer(new_id)
    assert customer["email"] == "test.driver@example.com"
    assert customer["last_name"] == "Driver"
    assert sql("SELECT COUNT(*) AS n FROM customer")[0]["n"] == 6
    assert any(c["customer_id"] == new_id and c["vehicle_count"] == 0 for c in models.list_customers())


def test_customer_validation_normalizes_and_rejects():
    values, errors = validate_customer({**NEW_CUSTOMER, "email": "  Test.Driver@Example.COM "})
    assert not errors and values["email"] == "test.driver@example.com"
    _, errors = validate_customer({"first_name": "", "last_name": "X", "email": "not-an-email"})
    assert set(errors) == {"first_name", "email"}


def test_duplicate_email_rejected():
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_customer({**NEW_CUSTOMER, "email": "john.smith@example.com"})
    assert exc.value.errno == 1062
    assert db.describe_error(exc.value)[0] == "email"


def test_update_to_duplicate_email_rejected():
    with pytest.raises(mysql.connector.Error) as exc:
        models.update_customer(2, {**NEW_CUSTOMER, "email": "john.smith@example.com"})
    assert exc.value.errno == 1062
    assert models.get_customer(2)["email"] == "sarah.johnson@example.com"


def test_duplicate_vin_rejected():
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_vehicle(_vehicle(vin="1HGCM82633A004352"))  # vehicle 1's VIN
    assert exc.value.errno == 1062
    assert db.describe_error(exc.value)[0] == "vin"


def test_vehicle_requires_existing_customer(sql):
    with pytest.raises(mysql.connector.Error) as exc:
        models.create_vehicle(_vehicle(customer_id=9999))
    assert exc.value.errno == 1452
    assert db.describe_error(exc.value) == ("customer_id", "That customer doesn't exist.")
    assert sql("SELECT COUNT(*) AS n FROM vehicle WHERE vin = %s", (NEW_VIN,))[0]["n"] == 0


def test_vehicle_validation():
    values, errors = validate_vehicle({**_vehicle(), "vin": "2t1burhe5jc123456", "mileage": ""})
    assert not errors and values["vin"] == NEW_VIN and values["mileage"] == 0
    _, errors = validate_vehicle(_vehicle(vin="IOQ0000000000000Q", model_year=1700, mileage=-1))
    assert set(errors) == {"vin", "model_year", "mileage"}


def test_create_vehicle_and_list_by_owner():
    new_id = models.create_vehicle(_vehicle(customer_id=3))
    assert [v["vehicle_id"] for v in models.list_vehicles(customer_id=3)] == [4, new_id]  # newest model year first
    assert models.get_vehicle(new_id)["last_name"] == "Brown"


def test_cannot_delete_customer_with_vehicles():
    with pytest.raises(mysql.connector.Error) as exc:
        models.delete_customer(1)
    assert exc.value.errno == 1451
    assert models.get_customer(1) is not None


def test_cannot_delete_vehicle_with_history():
    with pytest.raises(mysql.connector.Error) as exc:
        models.delete_vehicle(1)  # has appointments and repairs
    assert exc.value.errno == 1451


def test_delete_customer_without_vehicles():
    new_id = models.create_customer(NEW_CUSTOMER)
    models.delete_customer(new_id)
    assert models.get_customer(new_id) is None


def test_moving_vehicle_to_missing_owner_rejected():
    with pytest.raises(mysql.connector.Error) as exc:
        models.update_vehicle(1, _vehicle(customer_id=9999, vin="1HGCM82633A004352"))
    assert exc.value.errno == 1452
    assert models.get_vehicle(1)["customer_id"] == 1
