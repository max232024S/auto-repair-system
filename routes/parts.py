from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import models
from routes.helpers import back_url, try_action, try_save
from validation import validate_part, validate_restock

bp = Blueprint("parts", __name__, url_prefix="/parts")


def _get(part_id):
    part = models.get_part(part_id)
    if part is None:
        abort(404)
    return part


def _render_form(title, values, errors):
    return render_template(
        "parts/form.html", title=title, values=values, errors=errors,
        cancel_url=url_for(".index"),
    ), (400 if errors else 200)


@bp.route("/")
def index():
    low = request.args.get("low") == "1"
    return render_template(
        "parts/index.html", parts=models.list_parts(low_stock=low), low=low,
        threshold=models.LOW_STOCK_THRESHOLD,
    )


@bp.route("/new", methods=["GET", "POST"])
def create():
    values, errors = {"stock_quantity": 0}, {}
    if request.method == "POST":
        values, errors = validate_part(request.form)
        errors, _ = try_save(values, errors, models.create_part)
        if not errors:
            flash("Part added.", "success")
            return redirect(url_for(".index"))
    return _render_form("New part", values, errors)


@bp.route("/<int:part_id>/edit", methods=["GET", "POST"])
def edit(part_id):
    values, errors = _get(part_id), {}
    if request.method == "POST":
        values, errors = validate_part(request.form)
        errors, _ = try_save(values, errors, lambda v: models.update_part(part_id, v))
        if not errors:
            flash("Part updated.", "success")
            return redirect(url_for(".index"))
    return _render_form("Edit part", values, errors)


@bp.route("/<int:part_id>/restock", methods=["POST"])
def restock(part_id):
    part = _get(part_id)
    values, errors = validate_restock(request.form)
    if errors:
        flash(errors["quantity"], "error")
    else:
        try_action(lambda: models.restock_part(part_id, values["quantity"]),
                   f"Added {values['quantity']} to {part['part_name']}.")
    return redirect(back_url(url_for(".index")))


@bp.route("/<int:part_id>/delete", methods=["POST"])
def delete(part_id):
    _get(part_id)
    try_action(lambda: models.delete_part(part_id), "Part deleted.")
    return redirect(url_for(".index"))
