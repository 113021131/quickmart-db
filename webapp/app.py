"""QuickMart webpage: Flask + MySQL on localhost.

Run it:          python app.py              -> http://127.0.0.1:5000
Reset the data:  flask --app app reset-db   (reloads schema.sql + seed.sql)

pages.py holds the staff pages and member.py the member app at /app (templates/ and
static/). This file holds the JSON API under /api: every report answer includes "sql",
the exact query MySQL ran.
Dates are written 2026-11-30. "Today" is 2026-11-30 unless APP_TODAY in .env says otherwise.
"""
import os
import secrets
from datetime import date, datetime
from decimal import Decimal

import click
import pymysql
from flask import Flask, abort, jsonify, render_template, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException, NotFound

import reports
from checkout import PAYMENT_METHODS, CheckoutError, checkout
from db import app_today, close_db, get_db, reset_database, settings
from member import bp as member_blueprint
from pages import bp as pages_blueprint
from params import arg_date, arg_int, date_range, json_int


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
# The member app keeps who is signed in in a signed cookie. Set SECRET_KEY in .env to stay
# signed in when the server restarts; without it, every start makes a new random key.
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")
app.register_blueprint(pages_blueprint)
app.register_blueprint(member_blueprint)
app_today()  # stop right away, with a clear message, if APP_TODAY in .env is not a date


# ---------------------------------------------------------------- errors: JSON for /api, a page otherwise

ERROR_TITLES = {
    400: "That didn't work",
    404: "Not found",
    405: "Not allowed",
    500: "Something went wrong",
    503: "Can't reach the database",
}


def error_answer(status, message):
    if request.path.startswith("/api"):
        return jsonify(error=message), status
    if request.path == "/app" or request.path.startswith("/app/"):
        # The member app's screens get its own error page, with its look and links.
        if status == 404 and message == NotFound.description:
            message = "There's no screen at this address in the member app."
        return render_template("member/error.html", status=status,
                               title=ERROR_TITLES.get(status, "Error"), message=message), status
    return render_template("error.html", status=status, title=ERROR_TITLES.get(status, "Error"),
                           message=message), status


@app.errorhandler(CheckoutError)
def checkout_error(e):
    return jsonify(error=e.message, details=e.details), e.status


@app.errorhandler(HTTPException)
def http_error(e):
    return error_answer(e.code, e.description)


@app.errorhandler(pymysql.MySQLError)
def database_error(e):
    code = e.args[0] if e.args else None
    if code in (1044, 1045, 1049, 2003):  # access denied, wrong password, no such database, server not running
        s = settings()
        return error_answer(503, f"Can't use database '{s['database']}' on {s['host']}:{s['port']} "
                                 f"as {s['user']}: {e.args[1]}. Check webapp/.env and that MySQL is running.")
    return error_answer(500, f"Database error: {e}")


# ---------------------------------------------------------------- general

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


# ---------------------------------------------------------------- checkout

@app.get("/api/stores")
def list_stores():
    return reports.stores(get_db())


def require_store(conn, store_id):
    """404 for a store that doesn't exist, so a wrong id isn't mistaken for an empty store."""
    if not any(s["store_id"] == store_id for s in reports.stores(conn)["rows"]):
        abort(404, f"There is no store {store_id}.")


@app.get("/api/stores/<int:store_id>/employees")
def list_employees(store_id):
    conn = get_db()
    require_store(conn, store_id)
    return reports.employees(conn, store_id)


@app.get("/api/stores/<int:store_id>/products")
def list_store_products(store_id):
    conn = get_db()
    require_store(conn, store_id)
    return reports.store_products(conn, store_id)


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
    app.run(debug=True, port=int(os.getenv("PORT", "5000")))
