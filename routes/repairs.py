from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import models
from routes.helpers import try_action, try_save
from validation import REPAIR_STATUSES, validate_part_usage, validate_repair

bp = Blueprint("repairs", __name__, url_prefix="/repairs")


def _get_repair(repair_id):
    repair = models.get_repair(repair_id)
    if repair is None:
        abort(404)
    return repair


def _render_form(title, values, errors, cancel_url, repair_id=None):
    return render_template(
        "repairs/form.html", title=title, values=values, errors=errors,
        vehicles=models.vehicle_options(),
        mechanics=models.mechanic_options(),
        appointments=models.appointment_options(current_repair_id=repair_id),
        statuses=REPAIR_STATUSES, cancel_url=cancel_url,
    ), (400 if errors else 200)


def _save(values, repair_id=None):
    """Validate cross-table rules, then insert/update. Returns (errors, repair_id)."""
    errors = models.check_repair_refs(values, repair_id=repair_id)
    if repair_id is None:
        return try_save(values, errors, models.create_repair)
    errors, _ = try_save(values, errors, lambda v: models.update_repair(repair_id, v))
    return errors, repair_id


@bp.route("/")
def index():
    # Optional ?status=Pending and ?mechanic_id=3 filters
    status = request.args.get("status")
    if status not in REPAIR_STATUSES:
        status = None
    mechanic_id = request.args.get("mechanic_id", type=int)
    mechanic = models.get_mechanic(mechanic_id) if mechanic_id else None
    return render_template(
        "repairs/index.html",
        repairs=models.list_repairs(status=status, mechanic_id=mechanic["mechanic_id"] if mechanic else None),
        statuses=REPAIR_STATUSES, current_status=status, mechanic=mechanic,
    )


@bp.route("/<int:repair_id>")
def detail(repair_id):
    repair = _get_repair(repair_id)
    return render_template(
        "repairs/detail.html", repair=repair,
        parts=models.repair_parts(repair_id),
        part_options=models.part_options(),
        appointment=models.get_appointment(repair["appointment_id"]),
        form_values=request.args, form_errors={},
    )


@bp.route("/new", methods=["GET", "POST"])
def create():
    # ?vehicle_id= and ?appointment_id= pre-fill when coming from a vehicle or appointment
    values = {
        "vehicle_id": request.args.get("vehicle_id"),
        "appointment_id": request.args.get("appointment_id"),
        "date_opened": date.today().isoformat(),
        "status": "Pending",
        "labor_cost": "0.00",
    }
    errors = {}
    if request.method == "POST":
        values, errors = validate_repair(request.form)
        if not errors:
            errors, new_id = _save(values)
            if not errors:
                flash("Repair order opened. Add any parts used below.", "success")
                return redirect(url_for(".detail", repair_id=new_id))
    return _render_form("New repair order", values, errors, url_for(".index"))


@bp.route("/<int:repair_id>/edit", methods=["GET", "POST"])
def edit(repair_id):
    repair = _get_repair(repair_id)
    if repair["invoice_id"] and request.method == "GET":
        flash("This repair order has been invoiced. Void the invoice before editing it.", "error")
        return redirect(url_for(".detail", repair_id=repair_id))
    values, errors = repair, {}
    if request.method == "POST":
        values, errors = validate_repair(request.form)
        if not errors:
            errors, _ = _save(values, repair_id=repair_id)
            if not errors:
                flash("Repair order updated.", "success")
                return redirect(url_for(".detail", repair_id=repair_id))
    return _render_form("Edit repair order", values, errors,
                        url_for(".detail", repair_id=repair_id), repair_id=repair_id)


@bp.route("/<int:repair_id>/delete", methods=["POST"])
def delete(repair_id):
    repair = _get_repair(repair_id)
    # Blocked by the FKs when parts or an invoice are attached (ON DELETE RESTRICT)
    if try_action(lambda: models.delete_repair(repair_id), "Repair order deleted."):
        return redirect(url_for("vehicles.detail", vehicle_id=repair["vehicle_id"]))
    return redirect(url_for(".detail", repair_id=repair_id))


@bp.route("/<int:repair_id>/parts", methods=["POST"])
def add_part(repair_id):
    repair = _get_repair(repair_id)
    values, errors = validate_part_usage(request.form)
    errors, _ = try_save(values, errors,
                         lambda v: models.add_part_to_repair(repair_id, v["part_id"], v["quantity"]))
    if not errors:
        flash("Part added and taken out of stock.", "success")
        return redirect(url_for(".detail", repair_id=repair_id))
    return render_template(
        "repairs/detail.html", repair=repair,
        parts=models.repair_parts(repair_id),
        part_options=models.part_options(),
        appointment=models.get_appointment(repair["appointment_id"]),
        form_values=values, form_errors=errors,
    ), 400


@bp.route("/<int:repair_id>/parts/<int:part_id>/delete", methods=["POST"])
def remove_part(repair_id, part_id):
    _get_repair(repair_id)
    try_action(lambda: models.remove_part_from_repair(repair_id, part_id),
               "Part removed and returned to stock.")
    return redirect(url_for(".detail", repair_id=repair_id))


@bp.route("/<int:repair_id>/invoice", methods=["POST"])
def create_invoice(repair_id):
    _get_repair(repair_id)
    result = {}

    def issue():
        result["id"] = models.create_invoice(repair_id)

    if try_action(issue, "Invoice issued."):
        return redirect(url_for("invoices.detail", invoice_id=result["id"]))
    return redirect(url_for(".detail", repair_id=repair_id))
