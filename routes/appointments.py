from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import models
from routes.helpers import try_action, try_save
from validation import APPOINTMENT_STATUSES, validate_appointment

bp = Blueprint("appointments", __name__, url_prefix="/appointments")

# Tabs on the list page: key -> (label, filter kwargs for models.list_appointments)
VIEWS = {
    "upcoming": ("Upcoming", {"upcoming": True}),
    "all": ("All", {}),
    **{s.lower(): (s, {"status": s}) for s in APPOINTMENT_STATUSES},
}


def _get(appointment_id):
    appt = models.get_appointment(appointment_id)
    if appt is None:
        abort(404)
    return appt


def _for_input(values):
    """<input type="datetime-local"> needs "YYYY-MM-DDTHH:MM"."""
    values = dict(values)
    if isinstance(values.get("scheduled_at"), datetime):
        values["scheduled_at"] = values["scheduled_at"].strftime("%Y-%m-%dT%H:%M")
    return values


def _render_form(title, values, errors, cancel_url):
    return render_template(
        "appointments/form.html", title=title, values=_for_input(values), errors=errors,
        vehicles=models.vehicle_options(), statuses=APPOINTMENT_STATUSES, cancel_url=cancel_url,
    ), (400 if errors else 200)


@bp.route("/")
def index():
    view = request.args.get("view", "upcoming")
    if view not in VIEWS:
        view = "upcoming"
    return render_template(
        "appointments/index.html", appointments=models.list_appointments(**VIEWS[view][1]),
        views=VIEWS, current_view=view,
    )


@bp.route("/new", methods=["GET", "POST"])
def create():
    values, errors = {"vehicle_id": request.args.get("vehicle_id"), "status": "Scheduled"}, {}
    if request.method == "POST":
        values, errors = validate_appointment(request.form, is_new=True)
        if not errors:
            errors = models.check_appointment_rules(values)
        errors, _ = try_save(values, errors, models.create_appointment)
        if not errors:
            flash("Appointment scheduled.", "success")
            return redirect(url_for("vehicles.detail", vehicle_id=values["vehicle_id"]))
    return _render_form("Schedule appointment", values, errors, url_for(".index"))


@bp.route("/<int:appointment_id>/edit", methods=["GET", "POST"])
def edit(appointment_id):
    values, errors = _get(appointment_id), {}
    if request.method == "POST":
        values, errors = validate_appointment(request.form)
        if not errors:
            errors = models.check_appointment_rules(values, appointment_id)
        errors, _ = try_save(values, errors, lambda v: models.update_appointment(appointment_id, v))
        if not errors:
            flash("Appointment updated.", "success")
            return redirect(url_for(".index", view="all"))
    return _render_form("Edit appointment", values, errors, url_for(".index"))


@bp.route("/<int:appointment_id>/cancel", methods=["POST"])
def cancel(appointment_id):
    _get(appointment_id)
    try_action(lambda: models.cancel_appointment(appointment_id), "Appointment canceled.")
    return redirect(request.referrer or url_for(".index"))


@bp.route("/<int:appointment_id>/delete", methods=["POST"])
def delete(appointment_id):
    _get(appointment_id)
    try_action(lambda: models.delete_appointment(appointment_id), "Appointment deleted.")
    return redirect(url_for(".index", view="all"))
