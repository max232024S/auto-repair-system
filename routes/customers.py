import mysql.connector
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import db
import models
from validation import validate_customer

bp = Blueprint("customers", __name__, url_prefix="/customers")


def _get_customer(customer_id):
    customer = models.get_customer(customer_id)
    if customer is None:
        abort(404)
    return customer


@bp.route("/")
def index():
    return render_template("customers/index.html", customers=models.list_customers())


@bp.route("/<int:customer_id>")
def detail(customer_id):
    customer = _get_customer(customer_id)
    vehicles = models.list_vehicles(customer_id=customer_id)
    return render_template("customers/detail.html", customer=customer, vehicles=vehicles)


@bp.route("/new", methods=["GET", "POST"])
def create():
    values, errors = {}, {}
    if request.method == "POST":
        values, errors = validate_customer(request.form)
        if not errors:
            try:
                new_id = models.create_customer(values)
            except mysql.connector.Error as err:
                field, msg = db.describe_error(err)
                errors[field or "_form"] = msg
            else:
                flash("Customer added.", "success")
                return redirect(url_for(".detail", customer_id=new_id))
    return render_template(
        "customers/form.html", title="New customer", values=values, errors=errors,
        cancel_url=url_for(".index"),
    ), (400 if errors else 200)


@bp.route("/<int:customer_id>/edit", methods=["GET", "POST"])
def edit(customer_id):
    values, errors = _get_customer(customer_id), {}
    if request.method == "POST":
        values, errors = validate_customer(request.form)
        if not errors:
            try:
                models.update_customer(customer_id, values)
            except mysql.connector.Error as err:
                field, msg = db.describe_error(err)
                errors[field or "_form"] = msg
            else:
                flash("Customer updated.", "success")
                return redirect(url_for(".detail", customer_id=customer_id))
    return render_template(
        "customers/form.html", title="Edit customer", values=values, errors=errors,
        cancel_url=url_for(".detail", customer_id=customer_id),
    ), (400 if errors else 200)


@bp.route("/<int:customer_id>/delete", methods=["POST"])
def delete(customer_id):
    _get_customer(customer_id)
    try:
        models.delete_customer(customer_id)
    except mysql.connector.Error as err:
        _, msg = db.describe_error(err)
        flash(msg, "error")
        return redirect(url_for(".detail", customer_id=customer_id))
    flash("Customer deleted.", "success")
    return redirect(url_for(".index"))
