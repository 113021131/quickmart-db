"""Database connection and helpers.

Settings come from webapp/.env (see .env.example). The password never goes in code.
"""
import os
import re
from datetime import date, datetime
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from flask import g

WEBAPP_DIR = Path(__file__).resolve().parent
REPO_DIR = WEBAPP_DIR.parent
load_dotenv(WEBAPP_DIR / ".env")

# The sample data ends on 2026-11-30, so by default the app pretends that day is "today".
# Set APP_TODAY= (empty) in .env to use the real date instead.
DEFAULT_TODAY = "2026-11-30"


def settings():
    return {
        "host": os.getenv("DB_HOST", "localhost"),
        "port": int(os.getenv("DB_PORT", "3306")),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "database": os.getenv("DB_NAME", "quickmart"),
    }


def app_today():
    value = os.getenv("APP_TODAY", DEFAULT_TODAY).strip()
    if not value:
        return date.today()
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"APP_TODAY in webapp/.env must be a date like 2026-11-30, not {value!r}.") from None


def app_now():
    """The app's "now": the app's today with the real clock time, so a sale or an order made
    in the demo lands on 2026-11-30 like the rest of "today's" data."""
    return datetime.combine(app_today(), datetime.now().time().replace(microsecond=0))


def connect(database=None, **overrides):
    """Open a new connection. Rows come back as dicts: {"store_name": ..., ...}."""
    cfg = settings() | overrides
    if database is not None:
        cfg["database"] = database
    return pymysql.connect(
        **cfg,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,  # reads need no transaction; checkout starts its own with begin()
    )


def get_db():
    """One connection per web request, closed by close_db() when the request ends."""
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def run_query(conn, sql, params=None):
    """Run a SELECT. Returns the SQL as MySQL received it, the column names and the rows.

    The SQL string is what the "Show SQL" button displays: the parameters are already
    filled in, so it can be pasted straight into MySQL Workbench. (Blank lines, left where
    an optional filter such as the store is not used, are dropped from the displayed copy.)
    """
    with conn.cursor() as cur:
        executed = cur.mogrify(sql, params)
        cur.execute(sql, params)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchall()
    shown = "\n".join(line for line in executed.splitlines() if line.strip())
    return {"sql": shown, "columns": columns, "rows": list(rows), "row_count": len(rows)}


# ---------------------------------------------------------------- loading schema.sql / seed.sql

def read_statements(path, database=None):
    """Split a .sql file into statements. With database=..., the quickmart database name
    in DROP/CREATE/USE lines is replaced, so tests can load into quickmart_test."""
    text = Path(path).read_text(encoding="utf-8")
    statements, current = [], []
    for line in text.splitlines():
        stripped = line.strip()
        if not current and (not stripped or stripped.startswith("--")):
            continue
        if database and re.match(r"(DROP|CREATE) DATABASE|USE ", stripped):
            line = re.sub(r"\bquickmart\b", database, line)
        current.append(line)
        if stripped.endswith(";"):
            statements.append("\n".join(current))
            current = []
    return statements


def reset_database(database=None):
    """Drop the database and load schema.sql + seed.sql again. Everything sold through
    the webpage is lost: use it before a demo to get back to the original sample data."""
    database = database or settings()["database"]
    conn = connect(database="")
    try:
        with conn.cursor() as cur:
            for name in ("schema.sql", "seed.sql"):
                for stmt in read_statements(REPO_DIR / "database" / name, database):
                    cur.execute(stmt)
    finally:
        conn.close()
