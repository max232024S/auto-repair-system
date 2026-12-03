"""Sign-in, CSRF, API authentication, safe errors and production config."""
import pytest
from flask import Flask

import auth
from tests.conftest import API_TOKEN, STAFF_PASSWORD

NEW_CUSTOMER = {"first_name": "Eve", "last_name": "Intruder", "email": "eve@example.com"}


def customer_count(sql):
    return sql("SELECT COUNT(*) AS n FROM customer")[0]["n"]


# ------------------------------------------------------------- anonymous

def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok", "database": "connected"}


@pytest.mark.parametrize("path", ["/", "/customers/", "/invoices/1", "/reports/"])
def test_pages_require_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_anonymous_form_post_is_blocked(client, sql):
    response = client.post("/customers/new", data=NEW_CUSTOMER)
    assert response.status_code == 302 and "/login" in response.headers["Location"]
    assert customer_count(sql) == 5


@pytest.mark.parametrize("method, path", [
    ("get", "/api/customers"), ("post", "/api/customers"), ("put", "/api/customers/1"),
    ("delete", "/api/customers/5"), ("put", "/api/invoices/4/payment"), ("post", "/api/parts/1/restock"),
])
def test_anonymous_api_is_rejected(client, method, path):
    response = getattr(client, method)(path, json={})
    assert response.status_code == 401
    assert response.get_json() == {"error": "Sign-in required."}


def test_public_read_only_mode(client, flask_app, monkeypatch, sql):
    monkeypatch.setitem(flask_app.config, "PUBLIC_READ_ONLY", True)
    assert client.get("/customers/").status_code == 200
    assert client.get("/api/customers").status_code == 200
    assert client.post("/customers/new", data=NEW_CUSTOMER).status_code == 302
    assert client.post("/api/customers", json=NEW_CUSTOMER).status_code == 401
    assert customer_count(sql) == 5


# ---------------------------------------------------------------- sign-in

def test_wrong_password(client):
    client.get("/login")
    with client.session_transaction() as s:
        token = s["_csrf"]
    response = client.post("/login", data={"password": "nope", "csrf_token": token})
    assert response.status_code == 401
    assert client.get("/customers/").status_code == 302


def test_login_requires_csrf(client):
    response = client.post("/login", data={"password": STAFF_PASSWORD})
    assert response.status_code == 400
    assert client.get("/customers/").status_code == 302


def test_login_is_throttled(client):
    client.get("/login")
    with client.session_transaction() as s:
        token = s["_csrf"]
    for _ in range(auth.MAX_FAILED_LOGINS):
        client.post("/login", data={"password": "wrong", "csrf_token": token})
    response = client.post("/login", data={"password": STAFF_PASSWORD, "csrf_token": token})
    assert response.status_code == 429


def test_login_redirect_stays_on_site(client):
    client.get("/login")
    with client.session_transaction() as s:
        token = s["_csrf"]
    response = client.post("/login", data={"password": STAFF_PASSWORD, "csrf_token": token,
                                           "next": "//evil.example.com/phish"})
    assert response.status_code == 302
    assert response.headers["Location"] == "/"


def test_login_redirects_to_requested_page(client):
    first = client.get("/invoices/?status=Unpaid")
    assert "next=" in first.headers["Location"]
    client.get("/login")
    with client.session_transaction() as s:
        token = s["_csrf"]
    response = client.post("/login", data={"password": STAFF_PASSWORD, "csrf_token": token,
                                           "next": "/invoices/?status=Unpaid"})
    assert response.headers["Location"] == "/invoices/?status=Unpaid"


def test_session_cookie_is_hardened(client):
    client.get("/login")
    with client.session_transaction() as s:
        token = s["_csrf"]
    response = client.post("/login", data={"password": STAFF_PASSWORD, "csrf_token": token})
    cookie = response.headers["Set-Cookie"]
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_logout(staff):
    response = staff.post("/logout", data={"csrf_token": staff.csrf})
    assert response.status_code == 302
    assert staff.get("/customers/").status_code == 302


def test_logout_requires_post(staff):
    assert staff.get("/logout").status_code == 405


# ------------------------------------------------------------------- CSRF

def test_signed_in_form_without_csrf_is_rejected(staff, sql):
    response = staff.post("/customers/new", data=NEW_CUSTOMER)
    assert response.status_code == 400
    assert customer_count(sql) == 5


def test_signed_in_form_with_wrong_csrf_is_rejected(staff, sql):
    response = staff.post("/customers/new", data={**NEW_CUSTOMER, "csrf_token": "forged"})
    assert response.status_code == 400
    assert customer_count(sql) == 5


def test_signed_in_form_with_csrf_works(staff, sql):
    response = staff.post("/customers/new", data={**NEW_CUSTOMER, "csrf_token": staff.csrf})
    assert response.status_code == 302
    assert customer_count(sql) == 6


def test_forms_include_csrf_token(staff):
    for path in ["/customers/new", "/vehicles/new", "/appointments/new", "/repairs/new",
                 "/parts/new", "/mechanics/new", "/repairs/9", "/parts/", "/invoices/4", "/customers/5"]:
        html = staff.get(path).get_data(as_text=True)
        assert html.count("<form") == html.count('name="csrf_token"'), path


def test_api_with_session_needs_csrf_header(staff, sql):
    assert staff.post("/api/customers", json=NEW_CUSTOMER).status_code == 403
    response = staff.post("/api/customers", json=NEW_CUSTOMER, headers={"X-CSRFToken": staff.csrf})
    assert response.status_code == 201
    assert customer_count(sql) == 6


def test_api_reads_work_when_signed_in(staff):
    response = staff.get("/api/repairs/2")
    assert response.status_code == 200
    assert response.get_json()["total_cost"] == "358.00"


# ------------------------------------------------------------ API tokens

def test_api_bearer_token(client, sql):
    headers = {"Authorization": f"Bearer {API_TOKEN}"}
    response = client.post("/api/customers", json=NEW_CUSTOMER, headers=headers)
    assert response.status_code == 201
    assert client.put("/api/invoices/4/payment", json={"payment_status": "Paid"},
                      headers=headers).get_json()["payment_status"] == "Paid"


def test_api_wrong_bearer_token(client, sql):
    response = client.post("/api/customers", json=NEW_CUSTOMER, headers={"Authorization": "Bearer guess"})
    assert response.status_code == 401
    assert customer_count(sql) == 5


def test_bearer_token_does_not_unlock_html_pages(client):
    response = client.get("/customers/", headers={"Authorization": f"Bearer {API_TOKEN}"})
    assert response.status_code == 302


def test_empty_api_token_never_matches(client, flask_app, monkeypatch):
    monkeypatch.setitem(flask_app.config, "API_TOKEN", "")
    response = client.get("/api/customers", headers={"Authorization": "Bearer "})
    assert response.status_code == 401


# ----------------------------------------------------- errors and headers

def test_internal_errors_are_not_leaked(staff, monkeypatch):
    import models

    def boom(*args, **kwargs):
        raise RuntimeError("db password is hunter2")

    monkeypatch.setattr(models, "list_customers", boom)
    page = staff.get("/customers/")
    assert page.status_code == 500 and "hunter2" not in page.get_data(as_text=True)
    api = staff.get("/api/customers")
    assert api.status_code == 500 and api.get_json() == {"error": "Internal server error"}


def test_security_headers(client):
    headers = client.get("/login").headers
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert "Strict-Transport-Security" in headers


def test_debug_mode_is_off(flask_app):
    assert flask_app.debug is False


# ---------------------------------------------------- production config

STRONG_KEY = "x" * 64


@pytest.mark.parametrize("env", [
    {"SECRET_KEY": "", "STAFF_PASSWORD": "longenough"},
    {"SECRET_KEY": "change-me", "STAFF_PASSWORD": "longenough"},
    {"SECRET_KEY": "short", "STAFF_PASSWORD": "longenough"},
    {"SECRET_KEY": STRONG_KEY, "STAFF_PASSWORD": ""},
])
def test_production_refuses_unsafe_config(env):
    with pytest.raises(RuntimeError):
        auth.configure(Flask("t"), env)


def test_production_accepts_safe_config():
    app = Flask("t")
    auth.configure(app, {"SECRET_KEY": STRONG_KEY, "STAFF_PASSWORD": "longenough"})
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["AUTH_DISABLED"] is False


def test_development_without_password_disables_sign_in():
    app = Flask("t")
    auth.configure(app, {"FLASK_DEBUG": "1"})
    assert app.config["AUTH_DISABLED"] is True
    assert app.config["SESSION_COOKIE_SECURE"] is False


def test_safe_next():
    assert auth.safe_next("/repairs/3") == "/repairs/3"
    for bad in ["https://evil.com", "//evil.com", "evil.com", "/\\evil.com", "javascript:alert(1)", "/\tx"]:
        assert auth.safe_next(bad) is None
