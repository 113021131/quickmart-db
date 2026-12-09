"""Membership in the customer app: joining, and the member's own screens.

Membership is optional. Any account can join with a mobile number: that makes a Member row
(a member card) and links it to the account. Members get:
  - 10% off every item in an app order (prices rounded down to a whole dollar)
  - free delivery
  - 1 point for every full NT$50 in one purchase, in the store or in the app
  - the member card barcode, to collect points at the counter

Screen          Address                 Queries (member_queries.py)
Membership      /app/membership         member_card (members); joining: customer_actions.join_membership
Card            /app/card               member_card, months, receipts (latest 5)
Receipts        /app/receipts           member_card, receipts
One receipt     /app/receipts/<id>      member_card, receipt
Your shopping   /app/insights           member_card, months, spending_by_category, shopping_times

Points are counted from the receipts, never stored (see member_queries.py).
"""
import re
from datetime import date, timedelta
from decimal import Decimal
from functools import wraps
from itertools import groupby

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

import customer_actions as actions
import member_queries as mq
from barcode import code128, member_number
from customer import keep_sql, load_customer, load_header, login_required, screen_queries
from db import app_now, app_today, get_db

bp = Blueprint("member", __name__, url_prefix="/app")
bp.before_request(load_customer)
bp.before_request(load_header)
bp.add_app_template_global(member_number)  # the staff checkout uses it too


def member_only(view):
    """For the card, receipts and insights: a logged-in member. Their card (with points) is
    put in g.member and its query in g.card. Anyone else is shown how to join."""
    @wraps(view)
    @login_required("Log in to see your member card.")
    def wrapper(**kwargs):
        if not g.customer["member_id"]:
            flash("The card, receipts and points are for members. Join for free below.")
            return redirect(url_for("member.membership"))
        g.card = mq.member_card(get_db(), g.customer["member_id"])
        g.member = g.card["rows"][0]
        return view(**kwargs)
    return wrapper


@bp.route("/membership", methods=["GET", "POST"])
def membership():
    conn, phone, error = get_db(), "", None
    if request.method == "POST":
        if g.customer is None:
            flash("Log in or create an account first, then join.")
            return redirect(url_for("customer.sign_in", next=url_for("member.membership")))
        phone = request.form.get("phone", "")
        try:
            joined = actions.join_membership(conn, g.customer["customer_id"], phone, app_now())
        except actions.ActionError as e:
            error = e
        else:
            keep_sql("Joining: a new member card for your account", joined["sql"])
            flash("Welcome! You're a QuickMart member now. Member prices are on, and here's your card.")
            return redirect(url_for("member.card"))
    card = mq.member_card(conn, g.customer["member_id"]) if g.customer and g.customer["member_id"] else None
    return render_template("app/membership.html", phone=phone, error=error,
                           card=card["rows"][0] if card else None,
                           queries=screen_queries(card)), (error.status if error else 200)


@bp.get("/card")
@member_only
def card():
    conn, member_id, today = get_db(), g.member["member_id"], app_today()
    month_query = mq.months(conn, member_id, today)
    this_month, last_month = month_totals(month_query["rows"], today)
    recent = mq.receipts(conn, member_id, limit=5)
    number = member_number(member_id)
    return render_template("app/card.html", number=number, barcode=code128(number),
                           this_month=this_month, last_month=last_month, recent=recent,
                           queries=screen_queries(g.card, month_query, recent))


@bp.get("/receipts")
@member_only
def receipts():
    report = mq.receipts(get_db(), g.member["member_id"])
    by_month = []
    for (year, month), rows in groupby(report["rows"], key=lambda r: (r["sale_time"].year, r["sale_time"].month)):
        rows = list(rows)
        by_month.append({"month": date(year, month, 1), "rows": rows,
                         "spent": sum((r["total"] for r in rows), Decimal(0)),
                         "points": sum(int(r["points"]) for r in rows)})
    return render_template("app/receipts.html", by_month=by_month, count=len(report["rows"]),
                           queries=screen_queries(g.card, report))


@bp.get("/receipts/<int:sale_id>")
@member_only
def receipt(sale_id):
    head, items = mq.receipt(get_db(), g.member["member_id"], sale_id)
    if not head["rows"]:
        # The same answer whether the sale doesn't exist or is someone else's.
        abort(404, f"There's no receipt {sale_id} on your card.")
    total = sum((r["amount"] for r in items["rows"]), Decimal(0))
    return render_template("app/receipt.html", sale=head["rows"][0], items=items["rows"],
                           units=sum(int(r["quantity"]) for r in items["rows"]),
                           total=total, points=mq.points_for(total),
                           queries=screen_queries(g.card, head, items))


@bp.get("/insights")
@member_only
def insights():
    conn, member_id, today = get_db(), g.member["member_id"], app_today()
    month_query = mq.months(conn, member_id, today)
    this_month, last_month = month_totals(month_query["rows"], today)
    spending = mq.spending_by_category(conn, member_id, today.replace(day=1), today)
    times = mq.shopping_times(conn, member_id)
    visits = {r["time_band"]: r["visits"] for r in times["rows"]}
    bands = [{"name": name, "hours": hours, "visits": visits.get(band, 0)}
             for band, (name, hours) in TIME_BANDS.items()]
    period = f"1–{today.day} {today:%B}" if today.day > 1 else f"1 {today:%B}"  # 1–30 November
    return render_template("app/insights.html", period=period, this_month=this_month,
                           last_month=last_month, spending=spending["rows"], bands=bands,
                           queries=screen_queries(g.card, month_query, spending, times))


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


@bp.app_template_filter("phone")
def format_phone(phone):
    """0999924800 -> 0999-924-800"""
    if phone and len(phone) == 10 and phone.isdigit():
        return f"{phone[:4]}-{phone[4:7]}-{phone[7:]}"
    return phone


@bp.app_template_filter("when")
def format_when(moment, inline=False):
    """A time, as an app shows it: Today, 20:33 · Yesterday, 08:12 · 28 Nov, 08:12.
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
