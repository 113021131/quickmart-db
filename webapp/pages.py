"""The HTML pages.

Each page runs the same query functions as the JSON API (reports.py) and passes the
results to a template in templates/. The filters are plain HTML forms: choosing a store
or a date reloads the page with ?store_id=...&start=... in the address.

Page              Address              Queries
Dashboard         /                    dashboard (per store + by hour)
Checkout          /checkout            stores, employees, members, products; the sale goes to POST /api/checkout
Restock alerts    /restock             Q1, Q8
Inventory         /inventory           inventory (cost, price, stock); + and − go to POST /inventory/<product_id>
Reports           /reports             Q3, Q2, Q7
Bought together   /bought-together     Q4
Suppliers & members /suppliers-members Q5, Q6

Online orders and Customer service (the customer app's staff side) are in service.py.
"""
from collections import Counter
from decimal import Decimal
from types import SimpleNamespace

from datetime import timedelta

from flask import Blueprint, abort, flash, get_flashed_messages, redirect, render_template, request, url_for

import reports
import stock
from charts import hour_chart
from checkout import PAYMENT_METHODS
from customer_actions import ActionError
from db import app_today, get_db, today_is_fixed
from params import arg_date, arg_int, date_range

bp = Blueprint("pages", __name__)

# The pages in the sidebar, in two groups: the work of the day, then the numbers.
# Each link: (endpoint, label, icon). The icons are drawn in style.css (.nav-<icon>).
NAV = [
    ("Daily work", [
        ("pages.checkout", "Checkout", "checkout"),
        ("service.online_orders", "Online orders", "orders"),
        ("service.customer_service", "Customer service", "chat"),
        ("pages.restock", "Restock alerts", "restock"),
        ("pages.inventory", "Inventory", "inventory"),
    ]),
    ("Analysis", [
        ("pages.dashboard", "Dashboard", "dashboard"),
        ("pages.reports_page", "Reports", "reports"),
        ("pages.bought_together", "Bought together", "pairs"),
        ("pages.suppliers_members", "Suppliers & members", "suppliers"),
    ]),
]


# ---------------------------------------------------------------- shown on every page

# The date fields use it for their latest day (max): see date_field in _macros.html.
bp.add_app_template_global(app_today, "app_today")


@bp.app_context_processor
def layout_values():
    today = app_today()
    return {"nav": NAV, "today": today, "today_label": long_date(today), "today_fixed": today_is_fixed()}


@bp.app_template_global()
def this_page_with(_anchor=None, **changes):
    """This page's address with some values changed: this_page_with(day="2026-11-29") keeps
    the store and shows the day before. None drops a value."""
    args = request.args.to_dict()
    args.update(changes)
    kept = {key: value for key, value in args.items() if value not in (None, "")}
    return url_for(request.endpoint, **kept, **({"_anchor": _anchor} if _anchor else {}))


@bp.app_template_global()
def quick_dates():
    return reports.quick_dates(app_today())


@bp.app_template_filter("long_date")
def long_date(day):
    """2026-11-30 -> Mon 30 Nov 2026"""
    return day.strftime("%a %d %b %Y").replace(" 0", " ")


# ---------------------------------------------------------------- number formats

def _decimal(value):
    return value if isinstance(value, Decimal) else Decimal(str(value))


@bp.app_template_filter("num")
def format_number(value, decimals=None):
    """1234 -> 1,234 · 52.30 -> 52.3 · None -> –. With decimals=1: 88 -> 88.0"""
    if value is None:
        return "–"
    d = _decimal(value)
    if decimals is not None:
        return f"{d:,.{decimals}f}"
    d = d.quantize(Decimal("0.01"))  # round first: 99.996 -> 100.00 -> "100"
    if d == d.to_integral_value():
        return f"{int(d):,}"
    return f"{d.normalize():,}"


@bp.app_template_filter("money")
def format_money(value, decimals=None):
    """8435.00 -> NT$8,435"""
    if value is None:
        return "–"
    if _decimal(value) < 0:
        return "−NT$" + format_number(-_decimal(value), decimals)
    return "NT$" + format_number(value, decimals)


@bp.app_template_filter("pct")
def format_percent(value):
    """69.7 -> 69.7%"""
    if value is None:
        return "–"
    return f"{_decimal(value):.1f}%"


@bp.app_template_filter("axis")
def format_axis(value):
    """Axis labels: 1,000 in full; from 10,000 on, 10K."""
    d = _decimal(value)
    if d >= 10_000:
        return format_number(d / 1000) + "K"
    return format_number(d)


@bp.app_template_filter("fmt")
def format_value(value, kind="text", decimals=None):
    if kind == "num":
        return format_number(value, decimals)
    if kind == "money":
        return format_money(value, decimals)
    if kind == "pct":
        return format_percent(value)
    return "–" if value is None else value


# ---------------------------------------------------------------- table helpers for the templates

@bp.app_template_global()
def col(key, label, fmt="text", bar=None, strong=False, decimals=None):
    """One table column: col("revenue", "Revenue", "money", bar="bar").
    fmt: text, num, money, pct, or restock (how urgently the row's product needs restocking,
    from its in_stock and reorder_level: a symbol and a word).
    bar: "bar" (length compared with the column's largest value) or "meter" (a percentage,
    out of 100). decimals: always show this many decimals (for values SQL rounds)."""
    return SimpleNamespace(key=key, label=label, fmt=fmt, bar=bar, strong=strong, decimals=decimals)


@bp.app_template_global()
def stock_level(in_stock, reorder_level):
    """How urgently a product needs restocking at a store: "out" (nothing left), "urgent"
    (half its reorder level or less), "low" (at or below its reorder level), or None."""
    if in_stock <= 0:
        return "out"
    if in_stock * 2 <= reorder_level:
        return "urgent"
    if in_stock <= reorder_level:
        return "low"
    return None


@bp.app_template_global()
def bar_width(value, top):
    """The width of an in-table bar, in % of its space. A value above 0 always shows a sliver."""
    if not value or not top or value <= 0:
        return "0"
    return f"{max(2.0, min(100.0, 100 * float(value) / float(top))):.1f}"


@bp.app_template_global()
def bar_value_widths(rows, columns):
    """For each column with a bar: the length of its longest value, in characters (+1 to
    spare). Every value in the column gets a box this wide, so all its bars line up."""
    return {c.key: max((len(str(format_value(r[c.key], c.fmt, c.decimals))) for r in rows), default=0) + 1
            for c in columns if c.bar}


def store_filter(conn):
    """The stores for the Store dropdown, and the chosen one (None means all stores)."""
    stores = reports.stores(conn)["rows"]
    store_id = arg_int("store_id")
    store = next((s for s in stores if s["store_id"] == store_id), None)
    if store_id is not None and store is None:
        abort(404, f"There is no store {store_id}.")
    return stores, store


# ---------------------------------------------------------------- the pages

@bp.get("/")
def dashboard():
    conn = get_db()
    stores, store = store_filter(conn)
    today = app_today()
    day = arg_date("day", today)
    data = reports.dashboard(conn, day, store["store_id"] if store else None)
    rows = data["totals"]["rows"]
    revenue = sum((r["revenue"] for r in rows), Decimal(0))
    profit = sum((r["profit"] for r in rows), Decimal(0))
    totals = {
        "checkouts": sum(r["checkouts"] for r in rows),
        "units_sold": sum((r["units_sold"] for r in rows), Decimal(0)),
        "revenue": revenue,
        "profit": profit,
        "margin_pct": 100 * profit / revenue if revenue else None,
    }
    # No sales on that day (today, before the first sale)? Offer the last day that has some.
    latest = (reports.latest_sale_day(conn, day, store["store_id"] if store else None)
              if not totals["checkouts"] and day <= today else None)
    return render_template("dashboard.html", stores=stores, store=store, day=day, data=data,
                           totals=totals, chart=hour_chart(data["by_hour"]["rows"]), latest=latest,
                           day_before=day - timedelta(days=1),
                           day_after=day + timedelta(days=1) if day < today else None)


@bp.get("/checkout")
def checkout():
    conn = get_db()
    stores = reports.stores(conn)["rows"]
    if not stores:
        abort(404, "There are no stores in the database. Load seed.sql first.")
    store_id = arg_int("store_id", stores[0]["store_id"])
    store = next((s for s in stores if s["store_id"] == store_id), None)
    if store is None:
        abort(404, f"There is no store {store_id}.")
    return render_template("checkout.html", stores=stores, store=store,
                           employees=reports.employees(conn, store_id)["rows"],
                           members=reports.members(conn)["rows"],
                           payment_methods=PAYMENT_METHODS,
                           products=reports.store_products(conn, store_id))


@bp.get("/restock")
def restock():
    conn = get_db()
    stores, store = store_filter(conn)
    store_id = store["store_id"] if store else None
    as_of = arg_date("as_of", app_today())
    alerts = reports.restock_alerts(conn, as_of, store_id)
    levels = Counter(stock_level(r["in_stock"], r["reorder_level"]) for r in alerts["rows"])
    return render_template("restock.html", stores=stores, store=store, as_of=as_of,
                           alerts=alerts, levels=levels,
                           slow=reports.slow_moving_stock(conn, as_of, store_id))


@bp.get("/inventory")
def inventory():
    """Every product of one store: cost, price, margin and stock, with − and + to change the stock."""
    conn = get_db()
    stores = reports.stores(conn)["rows"]
    if not stores:
        abort(404, "There are no stores in the database. Load seed.sql first.")
    store_id = arg_int("store_id", stores[0]["store_id"])
    store = next((s for s in stores if s["store_id"] == store_id), None)
    if store is None:
        abort(404, f"There is no store {store_id}.")
    search = request.args.get("q", "").strip()[:80]
    report = reports.inventory(conn, store_id, search or None)
    rows = report["rows"]
    totals = {
        "products": len(rows),
        "units": sum(r["in_stock"] for r in rows),
        "at_cost": sum((r["value_at_cost"] for r in rows), Decimal(0)),
        "at_price": sum((r["value_at_price"] for r in rows), Decimal(0)),
        "to_restock": sum(1 for r in rows if stock_level(r["in_stock"], r["reorder_level"])),
    }
    # After + or −, the page opens at that product, and the message goes under its row.
    changed = arg_int("changed")
    if changed not in {r["product_id"] for r in rows}:
        changed = None
    return render_template("inventory.html", stores=stores, store=store, search=search, report=report,
                           totals=totals, changed=changed, max_change=stock.MAX_CHANGE,
                           messages=get_flashed_messages(with_categories=True))


@bp.post("/inventory/<int:product_id>")
def change_stock(product_id):
    """+ adds the amount to the stock, − takes it away. Then back to the same row of the page."""
    store_id = request.form.get("store_id", "")
    if not store_id.isdigit():
        abort(400, "Choose a store.")
    search = request.form.get("q", "").strip()[:80]
    back = url_for("pages.inventory", store_id=store_id, q=search or None,
                   changed=product_id, _anchor=f"product-{product_id}")
    amount = request.form.get("amount", "").strip()
    direction = request.form.get("change")
    if direction not in ("add", "remove"):
        flash("Press + to add to the stock, or − to take some away.", "error")
        return redirect(back)
    if not amount.isdigit() or not 1 <= int(amount) <= stock.MAX_CHANGE:
        flash(f"Type how many: a whole number from 1 to {stock.MAX_CHANGE:,}.", "error")
        return redirect(back)
    change = int(amount) if direction == "add" else -int(amount)
    try:
        done = stock.adjust_stock(get_db(), int(store_id), product_id, change)
    except ActionError as e:
        if e.status == 404:
            abort(404, e.message)
        flash(e.message, "error")
    else:
        flash(stock_change_message(done))
    return redirect(back)


def stock_change_message(done):
    """Added 10 Green Tea 600ml: 32 → 42 in stock. It's off Restock alerts."""
    before, after, level = done["stock_before"], done["stock_after"], done["reorder_level"]
    what = f"Added {done['change']:,}" if done["change"] > 0 else f"Took away {-done['change']:,}"
    message = f"{what} {done['product_name']}: {before:,} → {after:,} in stock."
    # The same test as Q1 (Restock alerts): at or below the reorder level.
    if after <= level < before:
        message += " It's now on Restock alerts."
    elif before <= level < after:
        message += " It's off Restock alerts."
    return message


@bp.get("/reports")
def reports_page():
    conn = get_db()
    stores, store = store_filter(conn)
    store_id = store["store_id"] if store else None
    start, end = date_range(reports.this_month)
    by_time = reports.best_category_by_time(conn, start, end, store_id)
    return render_template("reports.html", stores=stores, store=store, start=start, end=end,
                           profit=reports.profit_by_category(conn, start, end, store_id),
                           products=products_by_category(
                               reports.profit_by_product(conn, start, end, store_id)["rows"]),
                           by_time=by_time, grid=time_band_grid(by_time["rows"]),
                           colors=category_colors(conn),
                           ranking=reports.employee_ranking(conn, start, end, store_id))


@bp.get("/bought-together")
def bought_together():
    conn = get_db()
    start, end = date_range(reports.this_and_last_month)
    min_times = arg_int("min_times", 20)
    limit = arg_int("limit", 10, high=100)
    return render_template("bought_together.html", start=start, end=end, min_times=min_times,
                           limit=limit, pairs=reports.bought_together(conn, start, end, min_times, limit))


@bp.get("/suppliers-members")
def suppliers_members():
    conn = get_db()
    start, end = date_range(reports.this_month)
    limit = arg_int("limit", 10, high=100)
    return render_template("suppliers_members.html", start=start, end=end, limit=limit,
                           suppliers=reports.supplier_performance(conn),
                           members=reports.top_members(conn, start, end, limit))


# ---------------------------------------------------------------- Q2 as a grid

def time_band_grid(rows):
    """Q2 returns one row per store, time band and winning category. Turn that into a grid:
    one row per store, one column per time band. A tie keeps every winner in its cell."""
    bands = sorted({r["time_band"] for r in rows})       # '1 Morning (06-10)', '2 Lunch (10-14)', ...
    cells = {}
    for r in rows:
        cells.setdefault(r["store_name"], {}).setdefault(r["time_band"], []).append(r)
    return {
        # The SQL puts a number in front of each band only so they sort in time order.
        "bands": [band.split(" ", 1)[-1] for band in bands],
        "stores": [{"name": name, "cells": [by_band.get(band, []) for band in bands]}
                   for name, by_band in cells.items()],
    }


def products_by_category(rows):
    """The rows of profit_by_product, grouped under their (store, category), for the rows
    that open under each category on the Reports page."""
    groups = {}
    for row in rows:
        groups.setdefault((row["store_name"], row["category_name"]), []).append(row)
    return groups


def category_colors(conn):
    """Each category keeps the same color everywhere: the Nth category gets color N.
    Past 8 categories they share a gray (8 colors is the most people can tell apart)."""
    return {c["category_name"]: (c["category_id"] if 1 <= c["category_id"] <= 8 else "other")
            for c in reports.categories(conn)["rows"]}
