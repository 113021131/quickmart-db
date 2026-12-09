"""The staff side of the customer app: Online orders and Customer service.

Page               Address                                 What it runs
Online orders      /online-orders?store_id=                order_board, order_board_items, store_employees
  Mark ready       POST /online-orders/<id>/ready          customer_actions.mark_ready
  Hand over        POST /online-orders/<id>/hand-over      customer_actions.complete_order (saves a Sale)
  Cancel           POST /online-orders/<id>/cancel         customer_actions.cancel_order (stock goes back)
Customer service   /customer-service?customer_id=&as=      conversations, customer_for_staff, messages
  Reply            POST /customer-service/<customer_id>    customer_actions.send_message

Both pages update themselves every few seconds (static/live.js), so a laptop showing them
sees a phone's new order or message without anyone pressing reload.
"""
from itertools import groupby

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import customer_actions as actions
import customer_queries as cq
from customer import keep_sql, kept_sql
from db import app_now, app_today, get_db
from pages import store_filter
from params import arg_int

bp = Blueprint("service", __name__)


# ---------------------------------------------------------------- online orders

@bp.get("/online-orders")
def online_orders():
    conn = get_db()
    stores, store = store_filter(conn)
    board = cq.order_board(conn, store["store_id"] if store else None, app_today())
    items = cq.order_board_items(conn, [o["order_id"] for o in board["rows"]])
    staff = cq.store_employees(conn)
    lines = {order_id: list(rows) for order_id, rows in groupby(items["rows"], key=lambda r: r["order_id"])}
    by_store = {store_id: list(rows) for store_id, rows in groupby(staff["rows"], key=lambda r: r["store_id"])}
    orders = [{**o, "lines": lines.get(o["order_id"], []), "staff": by_store.get(o["store_id"], [])}
              for o in board["rows"]]
    columns = [
        ("new", "New", "Pack these, then mark them ready.", [o for o in orders if o["status"] == "Placed"]),
        ("ready", "Ready", "Waiting for the customer, or out for delivery.",
         [o for o in orders if o["status"] == "Ready"]),
        ("done", "Done today", "Handed over or cancelled today.",
         sorted((o for o in orders if o["status"] in ("Completed", "Cancelled")),
                key=lambda o: o["completed_at"] or o["cancelled_at"], reverse=True)),
    ]
    return render_template("online_orders.html", stores=stores, store=store, columns=columns,
                           done_sql=kept_sql("staff"), board=board, items=items, staff=staff)


def _back_to_board(order_id):
    store_id = request.form.get("store_id", "")
    return redirect(url_for("service.online_orders", store_id=store_id or None) + f"#order-{order_id}")


@bp.post("/online-orders/<int:order_id>/ready")
def mark_ready(order_id):
    return _order_action(order_id, lambda conn: actions.mark_ready(conn, order_id, app_now()),
                         "Marking the order ready", f"Order {order_id} is ready.")


@bp.post("/online-orders/<int:order_id>/hand-over")
def hand_over(order_id):
    employee_id = request.form.get("employee_id", "")
    if not employee_id.isdigit():
        flash("Choose who is handing the order over.", "error")
        return _back_to_board(order_id)

    def run(conn):
        return actions.complete_order(conn, order_id, int(employee_id), app_now())
    return _order_action(order_id, run, "Handing the order over: it becomes a sale", None)


@bp.post("/online-orders/<int:order_id>/cancel")
def cancel(order_id):
    return _order_action(order_id, lambda conn: actions.cancel_order(conn, order_id, app_now()),
                         "Cancelling the order", f"Order {order_id} is cancelled. Its items are back in stock.")


def _order_action(order_id, run, title, message):
    try:
        done = run(get_db())
    except actions.ActionError as e:
        if e.status == 404:
            abort(404, e.message)
        flash(e.message, "error")
    else:
        keep_sql(title, done["sql"], side="staff")
        if message is None:  # handed over
            points = ""
            if done["member_id"]:
                points = " It earns points on the customer's member card."
            message = (f"Order {order_id} is handed over by {done['employee']}. It is now sale "
                       f"{done['sale_id']}, in today's dashboard and reports.{points}")
        flash(message)
    return _back_to_board(order_id)


# ---------------------------------------------------------------- customer service

@bp.get("/customer-service")
def customer_service():
    conn = get_db()
    inbox = cq.conversations(conn)
    staff = cq.store_employees(conn)
    customer_id = arg_int("customer_id")
    replying_as = arg_int("as")
    if replying_as not in {e["employee_id"] for e in staff["rows"]}:
        replying_as = staff["rows"][0]["employee_id"] if staff["rows"] else None
    customer = orders = thread = marked = None
    if customer_id is not None:
        head, orders = cq.customer_for_staff(conn, customer_id)
        if not head["rows"]:
            abort(404, f"There's no customer {customer_id}.")
        customer = head["rows"][0]
        marked = actions.mark_read(conn, customer_id, app_now(), by_staff=True)
        thread = cq.messages(conn, customer_id)
        if marked:  # the inbox was read before marking: read it again for the right counts
            inbox = cq.conversations(conn)
    return render_template("customer_service.html", inbox=inbox, customer=customer,
                           customer_head=head if customer_id is not None else None,
                           orders=orders, thread=thread, marked=marked, staff=staff,
                           staff_by_store=[(name, list(rows)) for name, rows in
                                           groupby(staff["rows"], key=lambda e: e["store_name"])],
                           replying_as=replying_as, done_sql=kept_sql("staff"),
                           draft=request.args.get("draft", ""))


@bp.post("/customer-service/<int:customer_id>")
def reply(customer_id):
    employee_id = request.form.get("employee_id", "")
    try:
        sent = actions.send_message(get_db(), customer_id, request.form.get("body", ""), app_now(),
                                    employee_id=int(employee_id) if employee_id.isdigit() else -1)
    except actions.ActionError as e:
        if e.status == 404:
            abort(404, e.message)
        flash(e.message, "error")
        return redirect(url_for("service.customer_service", customer_id=customer_id,
                                draft=request.form.get("body", "")[:actions.MAX_MESSAGE],
                                **{"as": employee_id if employee_id.isdigit() else None}) + "#reply")
    keep_sql("Sending your reply", sent["sql"], side="staff")
    return redirect(url_for("service.customer_service", customer_id=customer_id,
                            **{"as": employee_id}) + "#reply")
