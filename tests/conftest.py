"""Test setup: a separate MySQL database, rebuilt from sql/schema.sql and
reloaded from sql/seed.sql before every test.

SAFETY: the tests never use your development database. They run against
TEST_DB_NAME (default `auto_repair_test`), and refuse to start if that name
doesn't contain "test" or is the same as DB_NAME in your .env.

Connection settings, in order of preference:
    TEST_DB_HOST / TEST_DB_PORT / TEST_DB_USER / TEST_DB_PASSWORD
    falling back to DB_HOST / DB_PORT / DB_USER / DB_PASSWORD from .env.
The account needs CREATE/DROP on the test database (or the database must
already exist with ALL privileges granted on it). See README "Running the tests".
"""
import os
import secrets
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import dotenv_values  # noqa: E402

_dotenv = dotenv_values(ROOT / ".env") if (ROOT / ".env").exists() else {}


def _setting(name, default=None):
    return (os.getenv(f"TEST_{name}") or _dotenv.get(f"TEST_{name}")
            or os.getenv(name) or _dotenv.get(name) or default)


TEST_DB = {
    "host": _setting("DB_HOST", "localhost"),
    "port": int(_setting("DB_PORT", "3306")),
    "user": _setting("DB_USER", "root"),
    "password": _setting("DB_PASSWORD", ""),
    "database": os.getenv("TEST_DB_NAME") or _dotenv.get("TEST_DB_NAME") or "auto_repair_test",
}
_dev_db = os.getenv("DB_NAME") or _dotenv.get("DB_NAME") or "auto_repair_db"
if "test" not in TEST_DB["database"].lower() or TEST_DB["database"] == _dev_db:
    raise RuntimeError(f"Refusing to run tests against database {TEST_DB['database']!r}: "
                       "TEST_DB_NAME must contain 'test' and differ from DB_NAME.")

# Configure the app as production would be (debug off, real secrets) but
# pointed at the test database. Must happen before `app` / `db` are imported.
STAFF_PASSWORD = "test-staff-password"
API_TOKEN = "test-api-token-" + secrets.token_hex(8)
os.environ.update({
    "AUTO_REPAIR_TESTING": "1",
    "FLASK_DEBUG": "0",
    "SECRET_KEY": secrets.token_hex(32),
    "STAFF_PASSWORD": STAFF_PASSWORD,
    "API_TOKEN": API_TOKEN,
    "PUBLIC_READ_ONLY": "0",
    "DB_HOST": TEST_DB["host"],
    "DB_PORT": str(TEST_DB["port"]),
    "DB_USER": TEST_DB["user"],
    "DB_PASSWORD": TEST_DB["password"],
    "DB_NAME": TEST_DB["database"],
    "DB_POOL_SIZE": "10",  # the concurrency test uses several connections at once
})

import mysql.connector  # noqa: E402

from scripts import init_db  # noqa: E402

TABLES = init_db.TABLES


def _admin_connection(database=None):
    settings = dict(TEST_DB)
    settings["database"] = database
    return mysql.connector.connect(**settings)


@pytest.fixture(scope="session")
def _test_database():
    """Create the test database once per run and build the schema in it."""
    try:
        conn = _admin_connection()
    except mysql.connector.Error as err:
        pytest.exit(f"Can't connect to MySQL for tests ({err.msg}). "
                    "Set TEST_DB_USER / TEST_DB_PASSWORD in .env; see README.", returncode=2)
    cur = conn.cursor()
    name = TEST_DB["database"]
    cur.execute(f"CREATE DATABASE IF NOT EXISTS `{name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    cur.execute(f"USE `{name}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for table in TABLES:  # leftovers from an earlier run (test database only)
        cur.execute(f"DROP TABLE IF EXISTS `{table}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    init_db.init_database(conn, seed=False)
    cur.close()
    conn.close()
    yield name


@pytest.fixture(autouse=True)
def fresh_data(_test_database):
    """Empty every table and reload sql/seed.sql so each test starts from the
    same known data."""
    conn = _admin_connection(_test_database)
    cur = conn.cursor()
    cur.execute("SELECT DATABASE()")
    assert cur.fetchone()[0] == TEST_DB["database"]  # belt and braces
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for table in TABLES:
        cur.execute(f"TRUNCATE TABLE `{table}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    init_db.run_file(cur, init_db.SQL_DIR / "seed.sql")
    conn.commit()
    cur.close()
    conn.close()
    yield


@pytest.fixture
def sql():
    """Run a direct SQL query against the test database (to check results
    independently of models.py). Returns a list of dict rows."""
    def run(statement, params=()):
        conn = _admin_connection(TEST_DB["database"])
        try:
            cur = conn.cursor(dictionary=True)
            cur.execute(statement, params)
            rows = cur.fetchall() if cur.with_rows else []
            conn.commit()
            cur.close()
            return rows
        finally:
            conn.close()
    return run


@pytest.fixture(scope="session")
def flask_app(_test_database):
    import app as app_module
    import db
    assert db.get_pool()  # pool is created lazily from the env set above
    conn = db.get_connection()
    cur = conn.cursor()
    cur.execute("SELECT DATABASE()")
    assert cur.fetchone()[0] == TEST_DB["database"]
    cur.close()
    conn.close()
    return app_module.app


@pytest.fixture
def client(flask_app):
    import auth
    auth._failed_logins.clear()
    # Test requests go over "https" so the Secure session cookie is sent back,
    # as it would be on Railway.
    flask_app.config["PREFERRED_URL_SCHEME"] = "https"
    return flask_app.test_client()


def _csrf_from_session(client):
    with client.session_transaction() as sess:
        return sess.get("_csrf")


@pytest.fixture
def staff(client):
    """A test client that is signed in. `staff.csrf` holds the CSRF token."""
    client.get("/login")
    token = _csrf_from_session(client)
    response = client.post("/login", data={"password": STAFF_PASSWORD, "csrf_token": token})
    assert response.status_code == 302
    client.csrf = _csrf_from_session(client)
    return client


@pytest.fixture
def models_module(flask_app):
    import models
    return models
