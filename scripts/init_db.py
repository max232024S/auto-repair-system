"""Create the eight tables (and optionally the sample data) in whatever database
the app is configured to use.

Why this exists: sql/schema.sql and sql/seed.sql start with
`CREATE DATABASE auto_repair_db` / `USE auto_repair_db`. That's right for local
development, but Railway's MySQL service gives you a database named `railway`.
This script runs the same SQL files while skipping those two statements, so the
tables land in the database named by DB_NAME (or Railway's MYSQLDATABASE).

It refuses to touch a database that already has any of the eight tables, so it
can't overwrite a populated database.

Usage (from the repository root):
    python scripts/init_db.py              # schema + seed data
    python scripts/init_db.py --no-seed    # schema only
    python scripts/init_db.py --if-empty   # initialize only if no tables exist yet; safe to run
                                           # on every deploy (used as Railway's pre-deploy command)
    python scripts/init_db.py --check      # just report which tables exist and row counts
    python scripts/init_db.py --url "mysql://user:pass@host:port/dbname"   # explicit connection,
                                           # e.g. Railway's MYSQL_PUBLIC_URL from your own computer

Connection settings come from the same env vars as the app (DB_HOST, DB_PORT,
DB_USER, DB_PASSWORD, DB_NAME, or Railway's MYSQL* names). A .env file in the
repository root is loaded if present.
"""
import argparse
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import mysql.connector

ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = ROOT / "sql"
TABLES = ("customer", "vehicle", "appointment", "mechanic",
          "repair_order", "part", "repair_part", "invoice")

# Statements that pick a hard-coded database; skipped so DB_NAME is used instead.
_SKIP = re.compile(r"^\s*(CREATE\s+DATABASE|USE)\b", re.IGNORECASE)


def split_statements(sql_text):
    """Split a .sql file into statements. Our files have no ';' inside string
    literals and no stored procedures, so splitting on ';' is safe for them."""
    lines = [line for line in sql_text.splitlines() if not line.strip().startswith("--")]
    statements = []
    for chunk in "\n".join(lines).split(";"):
        stmt = chunk.strip()
        if stmt and not _SKIP.match(stmt):
            statements.append(stmt)
    return statements


def connection_settings(database=None):
    def env(primary, fallback, default=None):
        return os.getenv(primary) or os.getenv(fallback) or default

    return {
        "host": env("DB_HOST", "MYSQLHOST", "localhost"),
        "port": int(env("DB_PORT", "MYSQLPORT", "3306")),
        "user": env("DB_USER", "MYSQLUSER", "root"),
        "password": env("DB_PASSWORD", "MYSQLPASSWORD", ""),
        "database": database or env("DB_NAME", "MYSQLDATABASE", "auto_repair_db"),
    }


def settings_from_url(url):
    parts = urlsplit(url)
    if parts.scheme not in ("mysql", "mysql+mysqlconnector") or not parts.hostname:
        raise ValueError("Expected a URL like mysql://user:password@host:port/database")
    return {
        "host": parts.hostname,
        "port": parts.port or 3306,
        "user": unquote(parts.username or ""),
        "password": unquote(parts.password or ""),
        "database": parts.path.lstrip("/") or "railway",
    }


def existing_tables(cur):
    cur.execute("SHOW TABLES")
    return {row[0].lower() for row in cur.fetchall()} & set(TABLES)


def run_file(cur, path):
    for stmt in split_statements(path.read_text(encoding="utf-8")):
        cur.execute(stmt)


def init_database(conn, seed=True):
    """Create the tables (and seed rows) on an open connection. Raises
    RuntimeError if any of the tables already exist."""
    cur = conn.cursor()
    try:
        found = existing_tables(cur)
        if found:
            raise RuntimeError(
                "Refusing to initialize: these tables already exist: " + ", ".join(sorted(found))
            )
        run_file(cur, SQL_DIR / "schema.sql")
        if seed:
            run_file(cur, SQL_DIR / "seed.sql")
        conn.commit()
    finally:
        cur.close()


def report(conn):
    cur = conn.cursor()
    found = existing_tables(cur)
    for table in TABLES:
        if table in found:
            cur.execute(f"SELECT COUNT(*) FROM `{table}`")  # table names come from TABLES, not input
            print(f"  {table:<14} {cur.fetchone()[0]:>6} rows")
        else:
            print(f"  {table:<14}  (missing)")
    cur.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--no-seed", action="store_true", help="create the tables but load no sample data")
    parser.add_argument("--check", action="store_true", help="only report which tables exist")
    parser.add_argument("--if-empty", action="store_true",
                        help="do nothing (exit 0) if all eight tables already exist")
    parser.add_argument("--url", help="mysql://user:password@host:port/database (overrides env vars)")
    args = parser.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass

    try:
        settings = settings_from_url(args.url) if args.url else connection_settings()
    except ValueError as err:
        print(err, file=sys.stderr)
        return 2
    print(f"Database: {settings['database']} on {settings['host']}:{settings['port']} as {settings['user']}")
    try:
        conn = mysql.connector.connect(**settings)
    except mysql.connector.Error as err:
        print(f"Could not connect: {err.msg}", file=sys.stderr)
        return 1

    try:
        if args.check:
            report(conn)
            return 0
        if args.if_empty:
            cur = conn.cursor()
            found = existing_tables(cur)
            cur.close()
            if len(found) == len(TABLES):
                print("All eight tables already exist; nothing to do.")
                return 0
        init_database(conn, seed=not args.no_seed)
        print("Tables created" + ("" if args.no_seed else " and sample data loaded") + ":")
        report(conn)
        return 0
    except RuntimeError as err:
        print(err, file=sys.stderr)
        report(conn)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
