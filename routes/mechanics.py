from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import models
from routes.helpers import try_action, try_save
from validation import validate_mechanic

bp = Blueprint("mechanics", __name__, url_prefix="/mechanics")


def _get(mechanic_id):
    mechanic = models.get_mechanic(mechanic_id)
    if mechanic is None:
        abort(404)
    return mechanic


def _render_form(title, values, errors):
    return render_template(
        "mechanics/form.html", title=title, values=values, errors=errors,
        cancel_url=url_for(".index"),
    ), (400 if errors else 200)


@bp.route("/")
def index():
    return render_template("mechanics/index.html", mechanics=models.list_mechanics())


@bp.route("/new", methods=["GET", "POST"])
def create():
    values, errors = {}, {}
    if request.method == "POST":
        values, errors = validate_mechanic(request.form)
        errors, _ = try_save(values, errors, models.create_mechanic)
        if not errors:
            flash("Mechanic added.", "success")
            return redirect(url_for(".index"))
    return _render_form("New mechanic", values, errors)


@bp.route("/<int:mechanic_id>/edit", methods=["GET", "POST"])
def edit(mechanic_id):
    values, errors = _get(mechanic_id), {}
    if request.method == "POST":
        values, errors = validate_mechanic(request.form)
        errors, _ = try_save(values, errors, lambda v: models.update_mechanic(mechanic_id, v))
        if not errors:
            flash("Mechanic updated.", "success")
            return redirect(url_for(".index"))
    return _render_form("Edit mechanic", values, errors)


@bp.route("/<int:mechanic_id>/delete", methods=["POST"])
def delete(mechanic_id):
    _get(mechanic_id)
    try_action(lambda: models.delete_mechanic(mechanic_id), "Mechanic removed.")
    return redirect(url_for(".index"))
