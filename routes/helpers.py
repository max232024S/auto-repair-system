"""Shared error handling for the HTML routes."""
from urllib.parse import urlsplit

import mysql.connector
from flask import flash, request

import db
import models


def try_save(values, errors, action):
    """Run action(values) if there are no validation errors.

    Returns (errors, result). Constraint failures and business-rule errors are
    turned into {field_or_"_form": message} so the form can be re-shown.
    """
    if errors:
        return errors, None
    try:
        return {}, action(values)
    except mysql.connector.Error as err:
        field, msg = db.describe_error(err)
        return {field or "_form": msg}, None
    except models.RuleError as err:
        return {err.field or "_form": err.message}, None


def try_action(action, success_message):
    """For buttons (delete, cancel, mark paid...): run it and flash the outcome.
    Returns True on success."""
    try:
        action()
    except mysql.connector.Error as err:
        _, msg = db.describe_error(err)
        flash(msg, "error")
        return False
    except models.RuleError as err:
        flash(err.message, "error")
        return False
    flash(success_message, "success")
    return True


def back_url(default):
    """Where to send the user after a button POST: the page they came from if
    it's on this site, otherwise `default`. Never redirects off-site."""
    ref = urlsplit(request.referrer or "")
    if ref.netloc and ref.netloc == request.host and ref.path.startswith("/"):
        return ref.path + (f"?{ref.query}" if ref.query else "")
    return default
