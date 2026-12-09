"""The member app: QuickMart's customer side, at /app.

A member signs in with their phone number and sees their own card, points, receipts and
stores, the way a convenience-store app works on a phone. Every screen ends with a
"Show SQL" box holding the queries it ran (they are in member_queries.py).

Screen        Address                Queries
Sign in       /app/sign-in           sample_members, member_by_phone
Home          /app/                  member_card, months, my_stores, usual_products, picks_for_you, receipts
Card          /app/card              member_card, months, receipts (latest 5)
Receipts      /app/receipts          member_card, receipts
One receipt   /app/receipts/<id>     member_card, receipt
Stores        /app/stores?q=         member_card, stock_search, my_stores
Me            /app/me                member_card, spending_by_category, shopping_times

Signing in only asks for the phone number on the card. The schema has no passwords, so
this is a demo sign-in: a real app would first text the member a code.
"""
import re
from datetime import date, timedelta
from decimal import Decimal
from functools import wraps
from itertools import groupby
from urllib.parse import urlsplit

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session,
                   url_for)

import member_queries as mq
from barcode import code128, member_number
from db import app_today, get_db

bp = Blueprint("member", __name__, url_prefix="/app")
bp.add_app_template_global(member_number)  # the staff checkout uses it too

SEARCH_MAX = 100  # characters kept from the stock search box


# ---------------------------------------------------------------- signing in

def normalize_phone(text):
    """'0999-924-800', '0999 924 800', '+886 999 924 800' and '999924800' all become
    '0999924800', the way phone numbers are stored in Member."""
    digits = "".join(ch for ch in text if ch in "0123456789")
    if digits.startswith("886") and len(digits) in (12, 13):  # +886 999..., +886 0999...
        digits = digits[3:]
    if len(digits) == 9 and digits.startswith("9"):            # the leading 0 left out
        digits = "0" + digits
    return digits


def safe_next(target):
    """Where to go after signing in: a page of this app, never another site."""
    if (target and (target == "/app" or target.startswith(("/app/", "/app?")))
            and "\\" not in target and target.isprintable()):
        parts = urlsplit(target)
        if not parts.scheme and not parts.netloc:
            return target
    return url_for("member.home")


def signed_in(view):
    """For screens that need a signed-in member. Puts the member's card in g.member (and
    its query in g.card, for the SQL box); anyone else is sent to sign in first."""
    @wraps(view)
    def wrapper(**kwargs):
        member_id = session.get("member_id")
        card = mq.member_card(get_db(), member_id) if type(member_id) is int else None
        if not card or not card["rows"]:
            session.pop("member_id", None)
            target = request.full_path.rstrip("?")
            return redirect(url_for("member.sign_in",
                                    next=None if target == url_for("member.home") else target))
        g.card = card
        g.member = card["rows"][0]
        return view(**kwargs)
    return wrapper


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    conn = get_db()
    next_page = safe_next(request.values.get("next"))
    phone, error, lookup = "", None, None
    if request.method == "POST":
        phone = request.form.get("phone", "").strip()
        if not phone:
            error = "Enter the phone number on your member card."
        else:
            lookup = mq.member_by_phone(conn, normalize_phone(phone))
            if lookup["rows"]:
                session.clear()
                session["member_id"] = lookup["rows"][0]["member_id"]
                session.permanent = True  # stay signed in, like an app on a phone
                return redirect(next_page)
            error = (f"No member has the phone number {phone}. Check the number, "
                     "or choose one of the sample members below.")
    elif type(session.get("member_id")) is int:
        return redirect(next_page)
    samples = mq.sample_members(conn)
    return render_template("member/sign_in.html", phone=phone, error=error,
                           next_page=request.values.get("next") and next_page,
                           samples=samples, queries=[q for q in (lookup, samples) if q])


@bp.post("/sign-out")
def sign_out():
    session.clear()
    flash("You're signed out.")
    return redirect(url_for("member.sign_in"))


@bp.after_request
def no_store(response):
    """Signed-in screens show someone's purchases: don't keep them in the browser's cache,
    so pressing Back after signing out can't bring them back."""
    response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------- screens

@bp.get("/")
@signed_in
def home():
    conn, member_id, today = get_db(), g.member["member_id"], app_today()
    month_query = mq.months(conn, member_id, today)
    this_month, last_month = month_totals(month_query["rows"], today)
    stores = mq.my_stores(conn, member_id)
    favourite = stores["rows"][0] if stores["rows"] and stores["rows"][0]["visits"] else None
    usual = mq.usual_products(conn, member_id, favourite["store_id"]) if favourite else None
    picks = mq.picks_for_you(conn, member_id)
    latest = mq.receipts(conn, member_id, limit=1)
    return render_template("member/home.html", this_month=this_month, last_month=last_month,
                           favourite=favourite, usual=usual, picks=picks, latest=latest,
                           queries=[q for q in (g.card, month_query, stores, usual, picks, latest) if q])


@bp.get("/card")
@signed_in
def card():
    conn, member_id, today = get_db(), g.member["member_id"], app_today()
    month_query = mq.months(conn, member_id, today)
    this_month, last_month = month_totals(month_query["rows"], today)
    recent = mq.receipts(conn, member_id, limit=5)
    number = member_number(member_id)
    return render_template("member/card.html", number=number, barcode=code128(number),
                           this_month=this_month, last_month=last_month, recent=recent,
                           queries=[g.card, month_query, recent])


@bp.get("/receipts")
@signed_in
def receipts():
    report = mq.receipts(get_db(), g.member["member_id"])
    by_month = []
    for (year, month), rows in groupby(report["rows"], key=lambda r: (r["sale_time"].year, r["sale_time"].month)):
        rows = list(rows)
        by_month.append({"month": date(year, month, 1), "rows": rows,
                         "spent": sum((r["total"] for r in rows), Decimal(0)),
                         "points": sum(int(r["points"]) for r in rows)})
    return render_template("member/receipts.html", by_month=by_month, count=len(report["rows"]),
                           queries=[g.card, report])


@bp.get("/receipts/<int:sale_id>")
@signed_in
def receipt(sale_id):
    head, items = mq.receipt(get_db(), g.member["member_id"], sale_id)
    if not head["rows"]:
        # The same answer whether the sale doesn't exist or is someone else's.
        abort(404, f"There's no receipt {sale_id} on your card.")
    total = sum((r["amount"] for r in items["rows"]), Decimal(0))
    return render_template("member/receipt.html", sale=head["rows"][0], items=items["rows"],
                           units=sum(int(r["quantity"]) for r in items["rows"]),
                           total=total, points=mq.points_for(total),
                           queries=[g.card, head, items])


@bp.get("/stores")
@signed_in
def stores():
    conn, member_id = get_db(), g.member["member_id"]
    q = request.args.get("q", "").strip()[:SEARCH_MAX]
    found = mq.stock_search(conn, q) if q else None
    products = []
    if found:
        for _, rows in groupby(found["rows"], key=lambda r: r["product_id"]):
            rows = list(rows)
            products.append({"name": rows[0]["product_name"], "price": rows[0]["unit_price"],
                             "stores": rows})
    stores_query = mq.my_stores(conn, member_id)
    return render_template("member/stores.html", q=q, products=products,
                           stores=stores_query["rows"],
                           queries=[x for x in (g.card, found, stores_query) if x])


@bp.get("/me")
@signed_in
def me():
    conn, member_id, today = get_db(), g.member["member_id"], app_today()
    start = today.replace(day=1)
    spending = mq.spending_by_category(conn, member_id, start, today)
    times = mq.shopping_times(conn, member_id)
    visits = {r["time_band"]: r["visits"] for r in times["rows"]}
    bands = [{"name": name, "hours": hours, "visits": visits.get(band, 0)}
             for band, (name, hours) in TIME_BANDS.items()]
    period = f"1–{today.day} {today:%B}" if today.day > 1 else f"1 {today:%B}"  # 1–30 November
    return render_template("member/me.html", period=period,
                           spending=spending["rows"], bands=bands,
                           queries=[g.card, spending, times])


# ---------------------------------------------------------------- helpers

def month_totals(rows, today):
    """This month and last month from mq.months(). A month with no purchases shows zeros."""
    first = today.replace(day=1)
    previous = (first - timedelta(days=1)).replace(day=1)
    found = {(r["year"], r["month"]): r for r in rows}

    def one(day):
        row = found.get((day.year, day.month), {})
        return {"name": day.strftime("%B"), "visits": row.get("visits", 0),
                "spent": row.get("spent", 0), "points": int(row.get("points", 0))}
    return one(first), one(previous)


# The time-of-day bands in the SQL, in order: '1 Morning (06-10)' -> ('Morning', '06:00–10:00').
TIME_BANDS = {band: (name, f"{start}:00–{end}:00")
              for band, name, start, end in re.findall(r"'(\d (\w+) \((\d\d)-(\d\d)\))'", mq.TIME_BANDS)}


@bp.app_template_global()
def stock_status(in_stock, reorder_level):
    """How a product stands at one store, for a shopper: (status, words)."""
    if in_stock is None:
        return "none", "Not sold here"
    if in_stock <= 0:
        return "out", "Out of stock"
    if reorder_level is not None and in_stock <= reorder_level:
        return "low", f"Only {in_stock} left"
    return "in", f"{in_stock} in stock"


@bp.app_template_filter("phone")
def format_phone(phone):
    """0999924800 -> 0999-924-800"""
    if phone and len(phone) == 10 and phone.isdigit():
        return f"{phone[:4]}-{phone[4:7]}-{phone[7:]}"
    return phone


@bp.app_template_filter("when")
def format_when(moment, inline=False):
    """A purchase time, as an app shows it: Today, 20:33 · Yesterday, 08:12 · 28 Nov, 08:12.
    inline=True is for the middle of a sentence: today, 20:33."""
    today, day, clock = app_today(), moment.date(), moment.strftime("%H:%M")
    if day == today:
        return f"{'today' if inline else 'Today'}, {clock}"
    if day == today - timedelta(days=1):
        return f"{'yesterday' if inline else 'Yesterday'}, {clock}"
    label = f"{day.day} {day.strftime('%b')}" + ("" if day.year == today.year else f" {day.year}")
    return f"{label}, {clock}"


@bp.app_template_filter("month_name")
def format_month(day):
    """2026-11-01 -> November 2026"""
    return day.strftime("%B %Y")


@bp.app_template_filter("store_short")
def store_short(name):
    """QuickMart Taichung Station -> Taichung Station (inside the app, the brand is a given)."""
    return name.removeprefix("QuickMart ") or name
