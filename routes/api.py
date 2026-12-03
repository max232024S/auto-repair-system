"""JSON API for customers, vehicles and repair orders.

Uses the same validation (validation.py) and SQL (models.py) as the HTML pages.

Responses:
  200/201  the record (or list of records)
  400      {"errors": {field: message}}  validation failed or a referenced row doesn't exist
  404      {"error": "Not found"}
  409      {"error": message}             duplicate value, delete blocked by related records,
                                          or a business rule (out of stock, already invoiced, ...)
  502      {"error": message}             VIN lookup service unavailable
"""
import mysql.connector
from flask import Blueprint, abort, jsonify, request

import db
import models
import vin as vin_lookup
from validation import (
    APPOINTMENT_STATUSES, PAYMENT_STATUSES, REPAIR_STATUSES,
    validate_appointment, validate_customer, validate_mechanic, validate_part,
    validate_part_usage, validate_payment, validate_repair, validate_restock, validate_vehicle,
)

bp = Blueprint("api", __name__, url_prefix="/api")

# MySQL error codes that mean "conflicts with existing data" rather than "bad input"
_CONFLICT_ERRNOS = {1062, 1451}


def _json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(_error(400, "Expected a JSON object body."))
    return data


def _error(status, message):
    response = jsonify(error=message)
    response.status_code = status
    return response


def _validation_error(errors):
    return jsonify(errors=errors), 400


def _db_error(err):
    field, msg = db.describe_error(err)  # re-raises anything unrecognized -> 500
    if err.errno in _CONFLICT_ERRNOS:
        return _error(409, msg)
    return _validation_error({field or "_form": msg})


def _found(row):
    if row is None:
        abort(404)
    return row


@bp.errorhandler(404)
def _not_found(e):
    return _error(404, "Not found")


# ---------------------------------------------------------------- customers

@bp.get("/customers")
def list_customers():
    return jsonify(models.list_customers())


@bp.get("/customers/<int:customer_id>")
def get_customer(customer_id):
    customer = _found(models.get_customer(customer_id))
    customer["vehicles"] = models.list_vehicles(customer_id=customer_id)
    return jsonify(customer)


@bp.post("/customers")
def create_customer():
    values, errors = validate_customer(_json_body())
    if errors:
        return _validation_error(errors)
    try:
        new_id = models.create_customer(values)
    except mysql.connector.Error as err:
        return _db_error(err)
    return jsonify(models.get_customer(new_id)), 201


@bp.put("/customers/<int:customer_id>")
def update_customer(customer_id):
    _found(models.get_customer(customer_id))
    values, errors = validate_customer(_json_body())
    if errors:
        return _validation_error(errors)
    try:
        models.update_customer(customer_id, values)
    except mysql.connector.Error as err:
        return _db_error(err)
    return jsonify(models.get_customer(customer_id))


@bp.delete("/customers/<int:customer_id>")
def delete_customer(customer_id):
    _found(models.get_customer(customer_id))
    try:
        models.delete_customer(customer_id)
    except mysql.connector.Error as err:
        return _db_error(err)
    return "", 204


# ----------------------------------------------------------------- vehicles

@bp.get("/vehicles")
def list_vehicles():
    customer_id = request.args.get("customer_id", type=int)
    return jsonify(models.list_vehicles(customer_id=customer_id))


@bp.get("/vehicles/<int:vehicle_id>")
def get_vehicle(vehicle_id):
    vehicle = _found(models.get_vehicle(vehicle_id))
    vehicle["repairs"] = models.list_repairs(vehicle_id=vehicle_id)
    return jsonify(vehicle)


@bp.post("/vehicles")
def create_vehicle():
    values, errors = validate_vehicle(_json_body())
    if errors:
        return _validation_error(errors)
    try:
        new_id = models.create_vehicle(values)
    except mysql.connector.Error as err:
        return _db_error(err)
    return jsonify(models.get_vehicle(new_id)), 201


@bp.put("/vehicles/<int:vehicle_id>")
def update_vehicle(vehicle_id):
    _found(models.get_vehicle(vehicle_id))
    values, errors = validate_vehicle(_json_body())
    if errors:
        return _validation_error(errors)
    try:
        models.update_vehicle(vehicle_id, values)
    except mysql.connector.Error as err:
        return _db_error(err)
    return jsonify(models.get_vehicle(vehicle_id))


@bp.delete("/vehicles/<int:vehicle_id>")
def delete_vehicle(vehicle_id):
    _found(models.get_vehicle(vehicle_id))
    try:
        models.delete_vehicle(vehicle_id)
    except mysql.connector.Error as err:
        return _db_error(err)
    return "", 204


# ------------------------------------------------------------------ repairs

def _repair_detail(repair_id):
    repair = _found(models.get_repair(repair_id))
    repair["parts"] = models.repair_parts(repair_id)
    repair["invoice"] = models.repair_invoice(repair_id)
    return repair


@bp.get("/repairs")
def list_repairs():
    status = request.args.get("status")
    if status is not None and status not in REPAIR_STATUSES:
        return _validation_error({"status": f"Must be one of: {', '.join(REPAIR_STATUSES)}."})
    vehicle_id = request.args.get("vehicle_id", type=int)
    return jsonify(models.list_repairs(status=status, vehicle_id=vehicle_id))


@bp.get("/repairs/<int:repair_id>")
def get_repair(repair_id):
    return jsonify(_repair_detail(repair_id))


def _save_repair(repair_id=None):
    if repair_id is not None and models.repair_invoice(repair_id):
        return None, _error(409, "This repair order has been invoiced. Void the invoice before editing it.")
    values, errors = validate_repair(_json_body())
    if not errors:
        errors = models.check_repair_refs(values, repair_id=repair_id)
    if errors:
        return None, _validation_error(errors)
    try:
        if repair_id is None:
            repair_id = models.create_repair(values)
        else:
            models.update_repair(repair_id, values)
    except mysql.connector.Error as err:
        return None, _db_error(err)
    except models.RuleError as err:  # e.g. invoiced in the meantime
        return None, _error(409, err.message)
    return repair_id, None


@bp.post("/repairs")
def create_repair():
    new_id, error = _save_repair()
    if error:
        return error
    return jsonify(_repair_detail(new_id)), 201


@bp.put("/repairs/<int:repair_id>")
def update_repair(repair_id):
    _found(models.get_repair(repair_id))
    _, error = _save_repair(repair_id)
    if error:
        return error
    return jsonify(_repair_detail(repair_id))


@bp.delete("/repairs/<int:repair_id>")
def delete_repair(repair_id):
    _found(models.get_repair(repair_id))
    try:
        models.delete_repair(repair_id)
    except mysql.connector.Error as err:
        return _db_error(err)
    return "", 204


# ------------------------------------------- repair parts and invoice issuing

def _rule(action):
    """Run a model call that may raise RuleError / mysql errors; return an error response or None."""
    try:
        action()
    except models.RuleError as err:
        if err.field:
            return _validation_error({err.field: err.message})
        return _error(409, err.message)
    except mysql.connector.Error as err:
        return _db_error(err)
    return None


@bp.post("/repairs/<int:repair_id>/parts")
def add_repair_part(repair_id):
    _found(models.get_repair(repair_id))
    values, errors = validate_part_usage(_json_body())
    if errors:
        return _validation_error(errors)
    error = _rule(lambda: models.add_part_to_repair(repair_id, values["part_id"], values["quantity"]))
    return error or (jsonify(_repair_detail(repair_id)), 201)


@bp.delete("/repairs/<int:repair_id>/parts/<int:part_id>")
def remove_repair_part(repair_id, part_id):
    _found(models.get_repair(repair_id))
    error = _rule(lambda: models.remove_part_from_repair(repair_id, part_id))
    return error or (jsonify(_repair_detail(repair_id)), 200)


@bp.post("/repairs/<int:repair_id>/invoice")
def create_repair_invoice(repair_id):
    _found(models.get_repair(repair_id))
    result = {}
    error = _rule(lambda: result.update(id=models.create_invoice(repair_id)))
    return error or (jsonify(models.get_invoice(result["id"])), 201)


# ----------------------------------------------------------------- invoices

@bp.get("/invoices")
def list_invoices():
    status = request.args.get("payment_status")
    if status is not None and status not in PAYMENT_STATUSES:
        return _validation_error({"payment_status": f"Must be one of: {', '.join(PAYMENT_STATUSES)}."})
    return jsonify(models.list_invoices(payment_status=status))


@bp.get("/invoices/<int:invoice_id>")
def get_invoice(invoice_id):
    invoice = _found(models.get_invoice(invoice_id))
    invoice["parts"] = models.repair_parts(invoice["repair_id"])
    return jsonify(invoice)


@bp.put("/invoices/<int:invoice_id>/payment")
def set_invoice_payment(invoice_id):
    _found(models.get_invoice(invoice_id))
    values, errors = validate_payment(_json_body())
    if errors:
        return _validation_error(errors)
    models.set_invoice_payment(invoice_id, values["payment_status"])
    return jsonify(models.get_invoice(invoice_id))


@bp.delete("/invoices/<int:invoice_id>")
def void_invoice(invoice_id):
    _found(models.get_invoice(invoice_id))
    return _rule(lambda: models.void_invoice(invoice_id)) or ("", 204)


# ------------------------- appointments, mechanics, parts: standard CRUD routes

def _crud(name, get_fn, list_fn, validate, create_fn, update_fn, delete_fn, rules=None):
    """Register GET list, GET one, POST, PUT and DELETE for /api/<name>.

    rules(values, record_id) -> {field: message} runs after validation for
    checks that need the database.
    """
    def list_view():
        return jsonify(list_fn())

    def get_view(record_id):
        return jsonify(_found(get_fn(record_id)))

    def save(record_id=None):
        values, errors = validate(_json_body(), record_id is None)
        if not errors and rules:
            errors = rules(values, record_id)
        if errors:
            return _validation_error(errors)
        try:
            if record_id is None:
                record_id = create_fn(values)
            else:
                update_fn(record_id, values)
        except mysql.connector.Error as err:
            return _db_error(err)
        return jsonify(get_fn(record_id)), 201 if request.method == "POST" else 200

    def update_view(record_id):
        _found(get_fn(record_id))
        return save(record_id)

    def delete_view(record_id):
        _found(get_fn(record_id))
        return _rule(lambda: delete_fn(record_id)) or ("", 204)

    bp.add_url_rule(f"/{name}", f"list_{name}", list_view, methods=["GET"])
    bp.add_url_rule(f"/{name}", f"create_{name}", save, methods=["POST"])
    bp.add_url_rule(f"/{name}/<int:record_id>", f"get_{name}", get_view, methods=["GET"])
    bp.add_url_rule(f"/{name}/<int:record_id>", f"update_{name}", update_view, methods=["PUT"])
    bp.add_url_rule(f"/{name}/<int:record_id>", f"delete_{name}", delete_view, methods=["DELETE"])


def _list_appointments():
    status = request.args.get("status")
    if status not in APPOINTMENT_STATUSES:
        status = None
    return models.list_appointments(
        status=status,
        vehicle_id=request.args.get("vehicle_id", type=int),
        upcoming=request.args.get("upcoming") == "1",
    )


_crud("appointments", models.get_appointment, _list_appointments,
      lambda data, is_new: validate_appointment(data, is_new=is_new),
      models.create_appointment, models.update_appointment, models.delete_appointment,
      rules=lambda v, record_id: models.check_appointment_rules(v, record_id))

_crud("mechanics", models.get_mechanic, models.list_mechanics,
      lambda data, is_new: validate_mechanic(data),
      models.create_mechanic, models.update_mechanic, models.delete_mechanic)

_crud("parts", models.get_part, lambda: models.list_parts(low_stock=request.args.get("low_stock") == "1"),
      lambda data, is_new: validate_part(data),
      models.create_part, models.update_part, models.delete_part)


@bp.post("/appointments/<int:appointment_id>/cancel")
def cancel_appointment(appointment_id):
    _found(models.get_appointment(appointment_id))
    return _rule(lambda: models.cancel_appointment(appointment_id)) or jsonify(models.get_appointment(appointment_id))


@bp.post("/parts/<int:part_id>/restock")
def restock_part(part_id):
    _found(models.get_part(part_id))
    values, errors = validate_restock(_json_body())
    if errors:
        return _validation_error(errors)
    models.restock_part(part_id, values["quantity"])
    return jsonify(models.get_part(part_id))


# --------------------------------------------------------------------- VIN

@bp.get("/vin/<vin>")
def decode_vin(vin):
    try:
        return jsonify(vin_lookup.decode_vin(vin))
    except vin_lookup.VinLookupError as err:
        # Bad or unknown VIN is the caller's problem; anything else is the upstream service.
        return _error(400 if err.bad_input else 502, str(err))
