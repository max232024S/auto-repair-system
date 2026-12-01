from datetime import date

from flask import Blueprint, render_template

import models

bp = Blueprint("reports", __name__, url_prefix="/reports")


@bp.route("/")
def index():
    monthly = models.report_monthly_revenue()
    for row in monthly:
        row["label"] = date(row["yr"], row["mon"], 1).strftime("%b %Y")
    return render_template(
        "reports/index.html",
        monthly=monthly,
        mechanics=models.report_mechanic_workload(),
        top_parts=models.report_top_parts(),
        customers=models.report_customer_spend(),
        statuses=models.report_repair_status(),
    )
