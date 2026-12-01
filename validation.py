"""Input validation for each table.

Each validate_* function takes a mapping (request.form for the HTML pages, or the
parsed JSON body for /api routes) and returns (values, errors):
- values: cleaned data ready to pass to SQL (invalid fields keep the raw input
  so the form can be re-shown with what the user typed)
- errors: {field_name: message}; empty means the input is valid

These mirror the constraints in sql/schema.sql so users get a readable message
instead of a raw MySQL error. The DB constraints are still the final safety net.
Rules that need a database lookup (e.g. "the appointment belongs to this
vehicle") live in models.check_repair_refs.
"""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Real VINs are 17 chars and never use I, O, or Q
VIN_RE = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")
REPAIR_STATUSES = ("Pending", "In Progress", "Completed")
APPOINTMENT_STATUSES = ("Scheduled", "Canceled", "Completed")
PAYMENT_STATUSES = ("Unpaid", "Paid")
MAX_INT = 2_147_483_647  # MySQL INT


def _raw(data, name):
    """Field as a stripped string. JSON bodies may send numbers, so don't assume str."""
    value = data.get(name)
    if value is None or isinstance(value, bool):
        return ""
    return str(value).strip()


def _text(data, name, label, max_len, errors, required=True):
    value = _raw(data, name)
    if not value:
        if required:
            errors[name] = f"{label} is required."
            return ""
        return None  # store optional blanks as NULL
    if len(value) > max_len:
        errors[name] = f"{label} must be {max_len} characters or fewer."
    return value


def _int(data, name, label, errors, min_value=None, max_value=None, required=True):
    raw = _raw(data, name)
    if not raw:
        if required:
            errors[name] = f"{label} is required."
        return None
    try:
        value = int(raw)
    except ValueError:
        errors[name] = f"{label} must be a whole number."
        return raw
    if min_value is not None and value < min_value:
        errors[name] = f"{label} must be at least {min_value}."
    elif max_value is not None and value > max_value:
        errors[name] = f"{label} must be at most {max_value}."
    return value


def _date(data, name, label, errors, required=True):
    raw = _raw(data, name)
    if not raw:
        if required:
            errors[name] = f"{label} is required."
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        errors[name] = "Enter a valid date (YYYY-MM-DD)."
        return raw


def _datetime(data, name, label, errors):
    raw = _raw(data, name)
    if not raw:
        errors[name] = f"{label} is required."
        return None
    try:
        # Accepts "2026-12-03T11:00" (HTML datetime-local) and "2026-12-03 11:00:00"
        return datetime.fromisoformat(raw).replace(tzinfo=None, microsecond=0)
    except ValueError:
        errors[name] = "Enter a valid date and time (YYYY-MM-DD HH:MM)."
        return raw


def _money(data, name, label, errors):
    raw = _raw(data, name)
    if not raw:
        errors[name] = f"{label} is required."
        return raw
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        errors[name] = f"{label} must be a number."
        return raw
    if not amount.is_finite() or amount < 0:
        errors[name] = f"{label} must be 0 or more."
    elif amount.as_tuple().exponent < -2:
        errors[name] = f"{label} can have at most 2 decimal places."
    elif amount >= Decimal("100000000"):  # DECIMAL(10,2) limit
        errors[name] = f"{label} is too large."
    else:
        return amount
    return raw


def validate_customer(data):
    errors = {}
    values = {
        "first_name": _text(data, "first_name", "First name", 50, errors),
        "last_name": _text(data, "last_name", "Last name", 50, errors),
        "email": _text(data, "email", "Email", 255, errors),
        "phone": _text(data, "phone", "Phone", 20, errors, required=False),
    }
    if values["email"] and "email" not in errors:
        values["email"] = values["email"].lower()
        if not EMAIL_RE.match(values["email"]):
            errors["email"] = "Enter a valid email address."
    return values, errors


def validate_vehicle(data):
    errors = {}
    values = {
        "customer_id": _int(data, "customer_id", "Owner", errors, min_value=1),
        "vin": _text(data, "vin", "VIN", 17, errors),
        "make": _text(data, "make", "Make", 50, errors),
        "model": _text(data, "model", "Model", 50, errors),
        "model_year": _int(data, "model_year", "Model year", errors,
                           min_value=1886, max_value=date.today().year + 1),
        "mileage": _int(data, "mileage", "Mileage", errors, min_value=0, required=False),
    }
    if values["vin"] and "vin" not in errors:
        values["vin"] = values["vin"].upper()
        if not VIN_RE.match(values["vin"]):
            errors["vin"] = "VIN must be exactly 17 letters/digits (no I, O, or Q)."
    if values["mileage"] is None:
        values["mileage"] = 0
    return values, errors


def validate_repair(data):
    errors = {}
    values = {
        "vehicle_id": _int(data, "vehicle_id", "Vehicle", errors, min_value=1),
        "mechanic_id": _int(data, "mechanic_id", "Mechanic", errors, min_value=1),
        "appointment_id": _int(data, "appointment_id", "Appointment", errors, min_value=1),
        "description": _text(data, "description", "Description", 500, errors),
        "status": _raw(data, "status") or "Pending",
        "date_opened": _date(data, "date_opened", "Date opened", errors),
        "date_completed": _date(data, "date_completed", "Date completed", errors, required=False),
        "labor_cost": _money(data, "labor_cost", "Labor cost", errors),
    }

    if values["status"] not in REPAIR_STATUSES:
        errors["status"] = "Pick a valid status."

    # Keep status and completion date consistent with each other.
    opened, completed = values["date_opened"], values["date_completed"]
    if "date_completed" not in errors:
        if values["status"] == "Completed" and completed is None:
            errors["date_completed"] = "A completed repair needs a completion date."
        elif values["status"] != "Completed" and completed is not None:
            errors["date_completed"] = "Only completed repairs have a completion date."
        elif isinstance(opened, date) and isinstance(completed, date) and completed < opened:
            errors["date_completed"] = "Completion date can't be before the date opened."
    return values, errors


def validate_appointment(data, is_new=False):
    errors = {}
    values = {
        "vehicle_id": _int(data, "vehicle_id", "Vehicle", errors, min_value=1),
        "scheduled_at": _datetime(data, "scheduled_at", "Date and time", errors),
        "reason": _text(data, "reason", "Reason", 255, errors),
        "status": _raw(data, "status") or "Scheduled",
    }
    if values["status"] not in APPOINTMENT_STATUSES:
        errors["status"] = "Pick a valid status."
    # Booking a new visit in the past is almost always a typo. Existing
    # appointments can keep their past times when edited.
    if (is_new and values["status"] == "Scheduled" and isinstance(values["scheduled_at"], datetime)
            and values["scheduled_at"] < datetime.now()):
        errors["scheduled_at"] = "A new scheduled appointment must be in the future."
    return values, errors


def validate_mechanic(data):
    errors = {}
    values = {
        "first_name": _text(data, "first_name", "First name", 50, errors),
        "last_name": _text(data, "last_name", "Last name", 50, errors),
        "specialty": _text(data, "specialty", "Specialty", 100, errors, required=False),
    }
    return values, errors


def validate_part(data):
    errors = {}
    values = {
        "part_name": _text(data, "part_name", "Part name", 100, errors),
        "unit_price": _money(data, "unit_price", "Unit price", errors),
        "stock_quantity": _int(data, "stock_quantity", "Stock quantity", errors,
                               min_value=0, max_value=MAX_INT, required=False),
    }
    if values["stock_quantity"] is None:
        values["stock_quantity"] = 0
    return values, errors


def validate_part_usage(data):
    """Adding a part to a repair order."""
    errors = {}
    values = {
        "part_id": _int(data, "part_id", "Part", errors, min_value=1),
        "quantity": _int(data, "quantity", "Quantity", errors, min_value=1, max_value=10_000),
    }
    return values, errors


def validate_restock(data):
    errors = {}
    values = {"quantity": _int(data, "quantity", "Quantity", errors, min_value=1, max_value=100_000)}
    return values, errors


def validate_payment(data):
    errors = {}
    values = {"payment_status": _raw(data, "payment_status")}
    if values["payment_status"] not in PAYMENT_STATUSES:
        errors["payment_status"] = f"Must be one of: {', '.join(PAYMENT_STATUSES)}."
    return values, errors
