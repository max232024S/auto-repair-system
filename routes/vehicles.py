import mysql.connector
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import db
import models
from validation import validate_vehicle

bp = Blueprint("vehicles", __name__, url_prefix="/vehicles")


def _get_vehicle(vehicle_id):
    vehicle = models.get_vehicle(vehicle_id)
    if vehicle is None:
        abort(404)
    return vehicle


def _render_form(title, values, errors, cancel_url):
    return render_template(
        "vehicles/form.html", title=title, values=values, errors=errors,
        customers=models.customer_options(), cancel_url=cancel_url,
    ), (400 if errors else 200)


@bp.route("/")
def index():
    return render_template("vehicles/index.html", vehicles=models.list_vehicles())


@bp.route("/<int:vehicle_id>")
def detail(vehicle_id):
    vehicle = _get_vehicle(vehicle_id)
    repairs = models.list_repairs(vehicle_id=vehicle_id)
    # labor + parts (at the price charged), completed work only
    completed_total = sum(r["total_cost"] for r in repairs if r["status"] == "Completed")
    return render_template(
        "vehicles/detail.html", vehicle=vehicle, repairs=repairs, completed_total=completed_total,
        appointments=models.list_appointments(vehicle_id=vehicle_id),
    )


@bp.route("/new", methods=["GET", "POST"])
def create():
    # ?customer_id=3 pre-selects the owner when coming from a customer's page
    values, errors = {"customer_id": request.args.get("customer_id")}, {}
    if request.method == "POST":
        values, errors = validate_vehicle(request.form)
        if not errors:
            try:
                new_id = models.create_vehicle(values)
            except mysql.connector.Error as err:
                field, msg = db.describe_error(err)
                errors[field or "_form"] = msg
            else:
                flash("Vehicle added.", "success")
                return redirect(url_for(".detail", vehicle_id=new_id))
    return _render_form("New vehicle", values, errors, url_for(".index"))


@bp.route("/<int:vehicle_id>/edit", methods=["GET", "POST"])
def edit(vehicle_id):
    values, errors = _get_vehicle(vehicle_id), {}
    if request.method == "POST":
        values, errors = validate_vehicle(request.form)
        if not errors:
            try:
                models.update_vehicle(vehicle_id, values)
            except mysql.connector.Error as err:
                field, msg = db.describe_error(err)
                errors[field or "_form"] = msg
            else:
                flash("Vehicle updated.", "success")
                return redirect(url_for(".detail", vehicle_id=vehicle_id))
    return _render_form("Edit vehicle", values, errors, url_for(".detail", vehicle_id=vehicle_id))


@bp.route("/<int:vehicle_id>/delete", methods=["POST"])
def delete(vehicle_id):
    vehicle = _get_vehicle(vehicle_id)
    try:
        models.delete_vehicle(vehicle_id)
    except mysql.connector.Error as err:
        _, msg = db.describe_error(err)
        flash(msg, "error")
        return redirect(url_for(".detail", vehicle_id=vehicle_id))
    flash("Vehicle deleted.", "success")
    return redirect(url_for("customers.detail", customer_id=vehicle["customer_id"]))
