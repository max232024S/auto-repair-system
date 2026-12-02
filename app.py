import logging
import os
from datetime import date, datetime
from decimal import Decimal

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request
from flask.json.provider import DefaultJSONProvider

# override=True so .env wins over stale vars already in the terminal
# (VS Code's python.terminal.useEnvFile injects .env when a terminal opens).
# No-op on Railway since there's no .env file there.
load_dotenv(override=True)

import db  # noqa: E402  (import after env is loaded)
import models  # noqa: E402
from routes import (  # noqa: E402
    api, appointments, customers, invoices, mechanics, parts, repairs, reports, vehicles,
)


class JSONProvider(DefaultJSONProvider):
    """ISO dates ("2026-10-15") and exact money strings ("45.00") in API responses,
    instead of Flask's default HTTP-date format and float rounding."""

    @staticmethod
    def default(o):
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return str(o)
        return DefaultJSONProvider.default(o)


app = Flask(__name__)
app.json = JSONProvider(app)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-only-change-me")
logging.basicConfig(level=logging.INFO)

for blueprint in (customers, vehicles, appointments, repairs, invoices, parts, mechanics, reports, api):
    app.register_blueprint(blueprint.bp)


@app.template_filter("money")
def money(value):
    return f"${value:,.2f}" if value is not None else ""


@app.template_filter("when")
def when(value):
    """2026-12-03 11:00 -> 'Thu, Dec 3 2026, 11:00 AM'"""
    if value is None:
        return ""
    return f"{value:%a, %b} {value.day} {value:%Y, %I:%M %p}".replace(" 0", " ")


@app.route("/")
def index():
    return render_template(
        "index.html", counts=models.dashboard_counts(),
        upcoming=models.list_appointments(upcoming=True, limit=5),
        low_stock=models.list_parts(low_stock=True),
        threshold=models.LOW_STOCK_THRESHOLD,
    )


@app.route("/health")
def health():
    """Quick check that the app is up and can reach MySQL. Handy right after a deploy."""
    try:
        db.query("SELECT 1 AS ok", one=True)
        return jsonify(status="ok", database="connected")
    except Exception:
        # Details go to the server log only; don't expose them to whoever is calling.
        app.logger.exception("Health check DB failure")
        return jsonify(status="error", database="unavailable"), 500


def _wants_json():
    return request.path.startswith("/api/")


@app.errorhandler(404)
def not_found(e):
    if _wants_json():
        return jsonify(error="Not found"), 404
    return render_template("errors/404.html"), 404


@app.errorhandler(405)
def method_not_allowed(e):
    if _wants_json():
        return jsonify(error="Method not allowed"), 405
    return e


@app.errorhandler(500)
def server_error(e):
    if _wants_json():
        return jsonify(error="Internal server error"), 500
    return render_template("errors/500.html"), 500


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", port=int(os.getenv("PORT", "5000")))
