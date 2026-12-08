"""QuickMart back end: a Flask JSON API on top of the quickmart MySQL database.

Run it:          python app.py              -> http://127.0.0.1:5000/api
Reset the data:  flask --app app reset-db   (reloads schema.sql + seed.sql)

Every report answer includes "sql": the exact query MySQL ran, for the "Show SQL" button.
Dates are written 2026-11-30. "Today" is 2026-11-30 unless APP_TODAY in .env says otherwise.
"""
from datetime import date, datetime
from decimal import Decimal

import click
import pymysql
from flask import Flask, abort, jsonify, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException

import reports
from checkout import PAYMENT_METHODS, CheckoutError, checkout
from db import app_today, close_db, get_db, reset_database, settings


class JSONProvider(DefaultJSONProvider):
    """MySQL returns money as Decimal and times as datetime; turn them into plain JSON values."""
    sort_keys = False  # keep columns in SELECT order

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        if isinstance(o, datetime):
            return o.isoformat(sep=" ")
        if isinstance(o, date):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


app = Flask(__name__)
app.json = JSONProvider(app)
app.teardown_appcontext(close_db)


# ---------------------------------------------------------------- reading parameters

def arg_int(name, default=None, low=1, high=None):
    raw = request.args.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        abort(400, f'"{name}" must be a whole number.')
    if value < low or (high is not None and value > high):
        abort(400, f'"{name}" must be between {low} and {high}.' if high else f'"{name}" must be at least {low}.')
    return value


def arg_date(name, default):
    raw = request.args.get(name, "").strip()
    if not raw:
        return default
    try:
        return date.fromisoformat(raw)
    except ValueError:
        abort(400, f'"{name}" must be a date like 2026-11-30.')


def date_range(default_period):
    """?start=...&end=... (both included). Without them, default_period(end) decides."""
    end = arg_date("end", app_today())
    start = arg_date("start", default_period(end)[0])
    if start > end:
        abort(400, '"start" must be on or before "end".')
    return start, end


def json_int(data, name, required=True):
    value = data.get(name)
    if value is None or value == "":
        if required:
            abort(400, f'"{name}" is required.')
        return None
    if isinstance(value, bool):
        abort(400, f'"{name}" must be a whole number.')
    try:
        return int(value)
    except (TypeError, ValueError):
        abort(400, f'"{name}" must be a whole number.')


# ---------------------------------------------------------------- errors -> JSON

@app.errorhandler(CheckoutError)
def checkout_error(e):
    return jsonify(error=e.message, details=e.details), e.status


@app.errorhandler(HTTPException)
def http_error(e):
    return jsonify(error=e.description), e.code


@app.errorhandler(pymysql.MySQLError)
def database_error(e):
    code = e.args[0] if e.args else None
    if code in (1044, 1045, 1049, 2003):  # access denied, wrong password, no such database, server not running
        s = settings()
        return jsonify(error=f"Can't use database '{s['database']}' on {s['host']}:{s['port']} "
                             f"as {s['user']}: {e.args[1]}. Check webapp/.env and that MySQL is running."), 503
    return jsonify(error=f"Database error: {e}"), 500


# ---------------------------------------------------------------- general

@app.get("/")
@app.get("/api")
def index():
    return {
        "app": "QuickMart API",
        "today": app_today(),
        "endpoints": [
            "GET  /api/health",
            "GET  /api/stores",
            "GET  /api/stores/<store_id>/employees",
            "GET  /api/stores/<store_id>/products",
            "GET  /api/members?q=",
            "GET  /api/payment-methods",
            "POST /api/checkout",
            "GET  /api/dashboard?day=&store_id=",
            "GET  /api/reports/restock-alerts?store_id=&as_of=                       (Q1)",
            "GET  /api/reports/best-category-by-time?start=&end=&store_id=           (Q2)",
            "GET  /api/reports/profit-by-category?start=&end=&store_id=              (Q3)",
            "GET  /api/reports/bought-together?start=&end=&min_times=&limit=         (Q4)",
            "GET  /api/reports/supplier-performance                                  (Q5)",
            "GET  /api/reports/top-members?start=&end=&limit=                        (Q6)",
            "GET  /api/reports/employee-ranking?start=&end=&store_id=                (Q7)",
            "GET  /api/reports/slow-moving-stock?as_of=&store_id=&max_units=&limit=  (Q8)",
        ],
    }


@app.get("/api/health")
def health():
    with get_db().cursor() as cur:
        cur.execute("SELECT VERSION() AS version, DATABASE() AS db, (SELECT COUNT(*) FROM Sale) AS sales")
        row = cur.fetchone()
    return {"ok": True, "mysql_version": row["version"], "database": row["db"],
            "sales": row["sales"], "today": app_today()}


# ---------------------------------------------------------------- checkout page

@app.get("/api/stores")
def list_stores():
    return reports.stores(get_db())


@app.get("/api/stores/<int:store_id>/employees")
def list_employees(store_id):
    return reports.employees(get_db(), store_id)


@app.get("/api/stores/<int:store_id>/products")
def list_store_products(store_id):
    return reports.store_products(get_db(), store_id)


@app.get("/api/members")
def list_members():
    return reports.members(get_db(), request.args.get("q", "").strip() or None)


@app.get("/api/payment-methods")
def list_payment_methods():
    return {"payment_methods": list(PAYMENT_METHODS)}


@app.post("/api/checkout")
def api_checkout():
    """Body (JSON):
    {"store_id": 1, "employee_id": 3, "member_id": null, "payment_method": "Cash",
     "items": [{"product_id": 1, "quantity": 10}]}
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Send the checkout as JSON.")
    # The sale gets the app's "today" with the current clock time, so it shows up in the
    # dashboard and in Q1's "sold in the last 7 days" straight away.
    sale_time = datetime.combine(app_today(), datetime.now().time().replace(microsecond=0))
    result = checkout(
        get_db(),
        store_id=json_int(data, "store_id"),
        employee_id=json_int(data, "employee_id"),
        member_id=json_int(data, "member_id", required=False),
        payment_method=data.get("payment_method"),
        items=data.get("items"),
        sale_time=sale_time,
    )
    return result, 201


# ---------------------------------------------------------------- dashboard and reports

@app.get("/api/dashboard")
def api_dashboard():
    return reports.dashboard(get_db(), day=arg_date("day", app_today()), store_id=arg_int("store_id"))


@app.get("/api/reports/restock-alerts")
def report_restock_alerts():
    return reports.restock_alerts(get_db(), as_of=arg_date("as_of", app_today()),
                                  store_id=arg_int("store_id"))


@app.get("/api/reports/best-category-by-time")
def report_best_category_by_time():
    start, end = date_range(reports.this_month)
    return reports.best_category_by_time(get_db(), start, end, store_id=arg_int("store_id"))


@app.get("/api/reports/profit-by-category")
def report_profit_by_category():
    start, end = date_range(reports.this_month)
    return reports.profit_by_category(get_db(), start, end, store_id=arg_int("store_id"))


@app.get("/api/reports/bought-together")
def report_bought_together():
    start, end = date_range(reports.this_and_last_month)
    return reports.bought_together(get_db(), start, end,
                                   min_times=arg_int("min_times", 20),
                                   limit=arg_int("limit", 10, high=100))


@app.get("/api/reports/supplier-performance")
def report_supplier_performance():
    return reports.supplier_performance(get_db())


@app.get("/api/reports/top-members")
def report_top_members():
    start, end = date_range(reports.this_month)
    return reports.top_members(get_db(), start, end, limit=arg_int("limit", 10, high=100))


@app.get("/api/reports/employee-ranking")
def report_employee_ranking():
    start, end = date_range(reports.this_month)
    return reports.employee_ranking(get_db(), start, end, store_id=arg_int("store_id"))


@app.get("/api/reports/slow-moving-stock")
def report_slow_moving_stock():
    return reports.slow_moving_stock(get_db(), as_of=arg_date("as_of", app_today()),
                                     store_id=arg_int("store_id"),
                                     max_units=arg_int("max_units", 2, low=0),
                                     limit=arg_int("limit", 15, high=100))


# ---------------------------------------------------------------- command line

@app.cli.command("reset-db")
@click.confirmation_option(prompt="This reloads schema.sql and seed.sql and deletes every sale "
                                  "made through the webpage. Continue?")
def reset_db_command():
    """Reload the original sample data (run this before the demo)."""
    reset_database()
    click.echo(f"Database '{settings()['database']}' reloaded from schema.sql and seed.sql.")


if __name__ == "__main__":
    app.run(debug=True)
