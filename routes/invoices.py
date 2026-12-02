from flask import Blueprint, abort, redirect, render_template, request, url_for

import models
from routes.helpers import try_action
from validation import PAYMENT_STATUSES, validate_payment

bp = Blueprint("invoices", __name__, url_prefix="/invoices")


def _get(invoice_id):
    invoice = models.get_invoice(invoice_id)
    if invoice is None:
        abort(404)
    return invoice


@bp.route("/")
def index():
    status = request.args.get("status")
    if status not in PAYMENT_STATUSES:
        status = None
    invoices = models.list_invoices(payment_status=status)
    outstanding = sum(i["total_cost"] for i in invoices if i["payment_status"] == "Unpaid")
    return render_template(
        "invoices/index.html", invoices=invoices, statuses=PAYMENT_STATUSES,
        current_status=status, outstanding=outstanding,
    )


@bp.route("/<int:invoice_id>")
def detail(invoice_id):
    invoice = _get(invoice_id)
    return render_template(
        "invoices/detail.html", invoice=invoice,
        repair=models.get_repair(invoice["repair_id"]),
        parts=models.repair_parts(invoice["repair_id"]),
    )


@bp.route("/<int:invoice_id>/payment", methods=["POST"])
def payment(invoice_id):
    _get(invoice_id)
    values, errors = validate_payment(request.form)
    if not errors:
        try_action(lambda: models.set_invoice_payment(invoice_id, values["payment_status"]),
                   f"Invoice marked {values['payment_status'].lower()}.")
    return redirect(url_for(".detail", invoice_id=invoice_id))


@bp.route("/<int:invoice_id>/void", methods=["POST"])
def void(invoice_id):
    invoice = _get(invoice_id)
    if try_action(lambda: models.void_invoice(invoice_id), "Invoice voided. The repair order can be edited again."):
        return redirect(url_for("repairs.detail", repair_id=invoice["repair_id"]))
    return redirect(url_for(".detail", invoice_id=invoice_id))
