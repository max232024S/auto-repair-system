"""Minimal staff access control for a public classroom deployment.

One shared staff password (STAFF_PASSWORD) signs a browser in; the signed-in
flag lives in Flask's signed session cookie. That is deliberately the smallest
thing that keeps strangers on the public URL from editing data: there are no
user accounts or roles, and no extra dependencies or tables.

What this module does:
- Every page and API route requires sign-in, except /login, /health and
  /static. Set PUBLIC_READ_ONLY=1 to let anonymous visitors *view* pages
  (GET only); every change still requires sign-in.
- CSRF: each session gets a random token. Every POST/PUT/PATCH/DELETE must
  send it back, as the `csrf_token` form field (templates use csrf_field())
  or an `X-CSRFToken` header.
- JSON API clients without a browser session (curl, scripts) can instead send
  `Authorization: Bearer <API_TOKEN>` if API_TOKEN is set. No cookie is
  involved, so no CSRF token is needed for those requests.
- Repeated wrong passwords from one IP are slowed down (5 tries / 15 min).
- Secure cookie settings and a few standard security headers.

Local development: if FLASK_DEBUG=1 and STAFF_PASSWORD is empty, sign-in is
switched off so the team's existing workflow keeps working. In production
(FLASK_DEBUG not 1) the app refuses to start without STAFF_PASSWORD and a
real SECRET_KEY.
"""
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta
from urllib.parse import urlsplit

from flask import (
    Blueprint, current_app, flash, jsonify, redirect, render_template,
    request, session, url_for,
)
from markupsafe import Markup, escape

bp = Blueprint("auth", __name__)

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Endpoints anyone can reach. auth.login handles its own CSRF check.
OPEN_ENDPOINTS = {"auth.login", "static", "health"}
WEAK_SECRET_KEYS = {"", "dev-only-change-me", "change-me", "changeme", "secret"}

MAX_FAILED_LOGINS = 5
FAILED_LOGIN_WINDOW = 15 * 60  # seconds
_failed_logins = defaultdict(deque)  # ip -> timestamps (per worker process; fine for a demo)


# ------------------------------------------------------------------ setup

def configure(app, env):
    """Read security settings from env (a mapping like os.environ) into app.config
    and register the hooks. Raises RuntimeError on an unsafe production config."""
    debug = env.get("FLASK_DEBUG") == "1"
    secret = env.get("SECRET_KEY", "")
    staff_password = env.get("STAFF_PASSWORD", "")

    if not debug:
        problems = []
        if secret.strip().lower() in WEAK_SECRET_KEYS or len(secret) < 32:
            problems.append("SECRET_KEY must be set to a random value of at least 32 characters "
                            "(python -c \"import secrets; print(secrets.token_hex(32))\")")
        if len(staff_password) < 8:
            problems.append("STAFF_PASSWORD must be set (at least 8 characters)")
        if problems:
            raise RuntimeError("Unsafe production configuration: " + "; ".join(problems)
                               + ". For local development set FLASK_DEBUG=1 in .env.")

    app.config.update(
        SECRET_KEY=secret or "dev-only-change-me",
        STAFF_PASSWORD=staff_password,
        API_TOKEN=env.get("API_TOKEN", ""),
        PUBLIC_READ_ONLY=env.get("PUBLIC_READ_ONLY") == "1",
        AUTH_DISABLED=debug and not staff_password,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=not debug,  # HTTPS-only cookie in production
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        MAX_CONTENT_LENGTH=1024 * 1024,  # no legitimate form here is anywhere near 1 MB
    )
    if app.config["AUTH_DISABLED"]:
        app.logger.warning("STAFF_PASSWORD is not set: sign-in is disabled (development mode only).")

    app.register_blueprint(bp)
    app.before_request(_protect)
    app.after_request(_security_headers)
    app.jinja_env.globals.update(csrf_token=csrf_token, csrf_field=csrf_field, is_signed_in=is_signed_in)


# ------------------------------------------------------------------ helpers

def _digest(value):
    return hashlib.sha256(value.encode("utf-8")).digest()


def _matches(supplied, expected):
    """Constant-time comparison; an empty expected value never matches."""
    return bool(expected) and hmac.compare_digest(_digest(supplied or ""), _digest(expected))


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def csrf_field():
    return Markup('<input type="hidden" name="csrf_token" value="%s">') % escape(csrf_token())


def is_signed_in():
    return current_app.config["AUTH_DISABLED"] or session.get("staff") is True


def _bearer_ok():
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return False
    return _matches(header[len("Bearer "):].strip(), current_app.config["API_TOKEN"])


def _csrf_ok():
    supplied = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
    expected = session.get("_csrf")
    return bool(supplied and expected) and hmac.compare_digest(supplied, expected)


def _is_api():
    return request.path.startswith("/api/")


def safe_next(target):
    """Only allow redirects to a path on this site (no open redirects)."""
    if not target:
        return None
    parts = urlsplit(target)
    # Browsers treat "/\\evil.com" like "//evil.com", so reject backslashes too.
    if (parts.scheme or parts.netloc or not target.startswith("/") or target.startswith("//")
            or "\\" in target or any(ord(ch) < 32 for ch in target)):
        return None
    return target


# ------------------------------------------------------------------- hooks

def _protect():
    if request.endpoint in OPEN_ENDPOINTS:
        return None

    # API clients may authenticate with a bearer token instead of a cookie.
    if _is_api() and _bearer_ok():
        return None

    unsafe = request.method in UNSAFE_METHODS
    if not is_signed_in() and (unsafe or not current_app.config["PUBLIC_READ_ONLY"]):
        if _is_api():
            return jsonify(error="Sign-in required."), 401
        if unsafe:
            flash("Please sign in to make changes.", "error")
            return redirect(url_for("auth.login"))
        return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))

    if unsafe and not _csrf_ok():
        return _csrf_failure()
    return None


def _csrf_failure():
    if _is_api():
        return jsonify(error="Missing or invalid CSRF token (send it in the X-CSRFToken header)."), 403
    return render_template("errors/csrf.html"), 400


def _security_headers(response):
    h = response.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
        "img-src 'self' data:; font-src 'self' https://cdn.jsdelivr.net; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
    )
    if current_app.config["SESSION_COOKIE_SECURE"]:
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    # Signed-in pages show customer data; don't let shared caches keep them.
    if session.get("staff"):
        h.setdefault("Cache-Control", "no-store")
    return response


# ---------------------------------------------------------------- throttle

def _client_ip():
    return request.remote_addr or "unknown"  # real client IP behind Railway via ProxyFix


def _too_many_failures(ip):
    attempts = _failed_logins[ip]
    cutoff = time.monotonic() - FAILED_LOGIN_WINDOW
    while attempts and attempts[0] < cutoff:
        attempts.popleft()
    return len(attempts) >= MAX_FAILED_LOGINS


# ------------------------------------------------------------------ routes

@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_app.config["AUTH_DISABLED"]:
        return redirect(url_for("index"))
    next_url = safe_next(request.values.get("next")) or url_for("index")
    error = None
    status = 200
    if request.method == "POST":
        ip = _client_ip()
        if not _csrf_ok():
            error, status = "Your session expired. Please try again.", 400
        elif _too_many_failures(ip):
            error, status = "Too many failed attempts. Wait a few minutes and try again.", 429
        elif _matches(request.form.get("password", ""), current_app.config["STAFF_PASSWORD"]):
            _failed_logins.pop(ip, None)
            session.clear()  # new session on sign-in (prevents session fixation)
            session.permanent = True
            session["staff"] = True
            csrf_token()
            flash("Signed in.", "success")
            return redirect(next_url)
        else:
            _failed_logins[ip].append(time.monotonic())
            error, status = "Incorrect password.", 401
    return render_template("login.html", error=error, next_url=next_url), status


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("Signed out.", "success")
    return redirect(url_for("auth.login"))
