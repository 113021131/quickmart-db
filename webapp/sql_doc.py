"""Write docs/webapp-sql.md: the SQL behind every screen of the web app.

The pages don't show their SQL. This script opens every screen the way a visitor would
and presses every button that changes data. It uses Flask's test client and the
quickmart_test database (reloaded first), so your own quickmart database is never touched.
It records every statement MySQL runs, with the values filled in, so each one can be
pasted straight into MySQL Workbench.

Run it again after changing a query. From the webapp folder:   python sql_doc.py
"""
import os
import sys
from datetime import datetime

TEST_DB = "quickmart_test"
os.environ["DB_NAME"] = TEST_DB          # set before db.py reads .env, so .env can't override it
os.environ["APP_TODAY"] = "2026-11-30"

import db  # noqa: E402

OUT = db.REPO_DIR / "docs" / "webapp-sql.md"
TOKEN = "sql-doc-form-token"

# Queries that run without a title of their own.
PLAIN_TITLES = {
    "reports.stores": "The stores, for the store menu",
    "reports.categories": "The categories, for the chart colors",
    "reports.employees": "The staff of this store, for the cashier menu",
    "reports.store_products": "The products of this store, with stock and price",
    "reports.members": "The members, for the member menu",
}
# The changes, each one transaction (START TRANSACTION ... COMMIT).
ACTION_TITLES = {
    "create_account": "Creating an account",
    "join_membership": "Joining: a new member card",
    "place_order": "Placing an order",
    "cancel_order": "Cancelling an order",
    "mark_ready": "Marking an order ready",
    "complete_order": "Handing an order over: it becomes a sale",
    "send_message": "Sending a message",
    "mark_read": "Marking the new messages as read",
    "adjust_stock": "Changing the stock of one product",
}
# Asked on every customer screen (the header) or every staff page with a store menu:
# listed once, at the top of their part, instead of under every screen.
SHARED = {
    "app": {"customer_queries.account", "customer_queries.unread_replies",
            "customer_queries.stores", "customer_queries.categories"},
    "staff": {"reports.stores"},
}

recorded = []


def record_queries():
    """Wrap db.run_query wherever it was imported, and the helpers that add a title."""
    import checkout  # noqa: F401  (loads every module that runs queries)
    import customer_actions
    import customer_queries
    import member_queries
    import reports
    from app import app  # noqa: F401

    original = db.run_query

    def run_query(conn, sql, params=None):
        result = original(conn, sql, params)
        frame = sys._getframe(1)
        while frame.f_code.co_name in ("_report", "_query", "titled_helper"):
            frame = frame.f_back
        where = f"{frame.f_globals['__name__']}.{frame.f_code.co_name}"
        recorded.append({"where": where, "sql": result["sql"], "rows": result["row_count"], "named": None})
        return result

    for module in list(sys.modules.values()):
        if getattr(module, "run_query", None) is original:
            module.run_query = run_query

    def titled(module, name):
        helper = getattr(module, name)

        def titled_helper(*args, **kwargs):
            answer = helper(*args, **kwargs)
            recorded[-1]["named"] = answer        # the page may still change its title
            return answer
        setattr(module, name, titled_helper)

    titled(reports, "_report")
    titled(customer_queries, "_query")
    titled(member_queries, "_query")

    leave = customer_actions.Transaction.__exit__

    def exit_and_record(tx, kind, error, traceback):
        answer = leave(tx, kind, error, traceback)
        if kind is None:
            action = sys._getframe(1).f_code.co_name
            recorded.append({"where": f"customer_actions.{action}", "sql": tx.sql, "rows": None,
                             "title": ACTION_TITLES.get(action, action), "change": True})
        return answer
    customer_actions.Transaction.__exit__ = exit_and_record
    return app


def title_of(entry):
    if entry.get("title"):
        return entry["title"]
    named = entry.get("named") or {}
    title = named.get("title") or PLAIN_TITLES.get(entry["where"]) or entry["where"]
    number = named.get("query") or ""
    return f"{number}. {title}" if number.startswith("Q") and not title.startswith(number) else title


def visit(client, method, path, allow=(), **kwargs):
    """Open a screen or send a form; return what ran. A form isn't followed to the next screen."""
    recorded.clear()
    if method == "POST" and "json" not in kwargs:
        kwargs["data"] = {"csrf_token": TOKEN, **kwargs.get("data", {})}
    response = client.open(path, method=method, **kwargs)
    if response.status_code >= 400 and response.status_code not in allow:
        sys.exit(f"{method} {path} answered {response.status_code}")
    if path == "/api/checkout":  # the cash register's sale: its own transaction, in the answer
        recorded.append({"where": "checkout.checkout", "sql": response.get_json()["sql"],
                         "rows": None, "title": "Completing a sale", "change": True})
    return list(recorded)


def as_customer(client, customer_id, cart=None):
    with client.session_transaction() as session:
        session.clear()
        session.update({"csrf_token": TOKEN, "store_id": 1})
        if customer_id:
            session["customer_id"] = customer_id
        if cart:
            session["cart"] = cart


def one_value(sql, params):
    conn = db.connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return next(iter(cur.fetchone().values()))
    finally:
        conn.close()


def screens(client):
    """(part, screen, address, what ran) in the order the doc lists them."""
    staff, app = "staff", "app"
    cashier = one_value("SELECT MIN(employee_id) AS id FROM Employee WHERE store_id = %s", (1,))
    yield staff, "Dashboard", "/", visit(client, "GET", "/")
    yield staff, "Checkout", "/checkout", visit(client, "GET", "/checkout")
    yield staff, "Checkout: Complete sale", "POST /api/checkout", visit(client, "POST", "/api/checkout", json={
        "store_id": 1, "employee_id": cashier, "member_id": None, "payment_method": "Cash",
        "items": [{"product_id": 1, "quantity": 10}]})
    yield staff, "Restock alerts", "/restock", visit(client, "GET", "/restock")
    yield staff, "Inventory", "/inventory", visit(client, "GET", "/inventory")
    yield staff, "Inventory: a search", "/inventory?q=tea", visit(client, "GET", "/inventory?q=tea")
    yield staff, "Inventory: + (add 24 to the stock)", "POST /inventory/2", visit(client, "POST", "/inventory/2", data={
        "store_id": 1, "amount": 24, "change": "add"})
    yield staff, "Inventory: − (take 3 away)", "POST /inventory/2", visit(client, "POST", "/inventory/2", data={
        "store_id": 1, "amount": 3, "change": "remove"})
    yield staff, "Reports", "/reports", visit(client, "GET", "/reports")
    yield staff, "Bought together", "/bought-together", visit(client, "GET", "/bought-together")
    yield staff, "Suppliers & members", "/suppliers-members", visit(client, "GET", "/suppliers-members")

    # The customer side first places an order, so the staff have one to work on.
    as_customer(client, None)
    yield app, "Home (a guest)", "/app/", visit(client, "GET", "/app/")
    as_customer(client, 87)  # Liu Pei-Yu, a member
    yield app, "Home (a member who is logged in)", "/app/", visit(client, "GET", "/app/")
    yield app, "Shop", "/app/shop", visit(client, "GET", "/app/shop")
    yield app, "Shop: a search in one category", "/app/shop?q=tea&category=2",\
        visit(client, "GET", "/app/shop?q=tea&category=2")
    yield app, "Shop: nothing in the category, so every category", "/app/shop?q=water&category=3",\
        visit(client, "GET", "/app/shop?q=water&category=3")
    yield app, "Shop: in stock, NT$31 to 50", "/app/shop?in_stock=1&price=30-to-50",\
        visit(client, "GET", "/app/shop?in_stock=1&price=30-to-50")
    yield app, "Shop: a price typed in, NT$20 to 40", "/app/shop?min=20&max=40",\
        visit(client, "GET", "/app/shop?min=20&max=40")
    yield app, "Product", "/app/shop/1", visit(client, "GET", "/app/shop/1")
    yield app, "Stores", "/app/stores", visit(client, "GET", "/app/stores")
    as_customer(client, 87, cart={"1": 2, "13": 1})
    yield app, "Cart", "/app/cart", visit(client, "GET", "/app/cart")
    yield app, "Checkout", "/app/checkout", visit(client, "GET", "/app/checkout")
    yield app, "Checkout: Place order", "POST /app/checkout", visit(client, "POST", "/app/checkout", data={
        "fulfilment": "Pickup", "address": "", "payment": "LINE Pay"})
    new_order = one_value("SELECT MAX(order_id) AS id FROM Online_Order", ())
    yield app, "Orders", "/app/orders", visit(client, "GET", "/app/orders")
    yield app, "Order", f"/app/orders/{new_order}", visit(client, "GET", f"/app/orders/{new_order}")
    # A second order, placed quietly, for the customer to cancel (the staff cancel sample order 3 below).
    as_customer(client, 87, cart={"13": 1})
    visit(client, "POST", "/app/checkout", data={"fulfilment": "Pickup", "address": "", "payment": "Cash"})
    to_cancel = one_value("SELECT MAX(order_id) AS id FROM Online_Order", ())
    yield app, "Order: Cancel order", f"POST /app/orders/{to_cancel}/cancel",\
        visit(client, "POST", f"/app/orders/{to_cancel}/cancel")
    as_customer(client, 101)  # Kao Ting-Yu: no member card yet
    yield app, "Chat", "/app/chat", visit(client, "GET", "/app/chat")
    yield app, "Chat: Send", "POST /app/chat", visit(client, "POST", "/app/chat", data={
        "body": "Hi, is the Melon Bun in stock at Dali this afternoon?"})
    yield app, "Account", "/app/account", visit(client, "GET", "/app/account")
    yield app, "Membership", "/app/membership", visit(client, "GET", "/app/membership")
    yield app, "Membership: Join", "POST /app/membership", visit(client, "POST", "/app/membership", data={
        "phone": "0912-345-678"})
    as_customer(client, 87)
    yield app, "Member card", "/app/card", visit(client, "GET", "/app/card")
    yield app, "Receipts", "/app/receipts", visit(client, "GET", "/app/receipts")
    yield app, "Receipt", "/app/receipts/3289", visit(client, "GET", "/app/receipts/3289")
    yield app, "Insights", "/app/insights", visit(client, "GET", "/app/insights")
    as_customer(client, None)
    yield app, "Log in", "/app/sign-in", visit(client, "GET", "/app/sign-in")
    yield app, "Log in: Log in", "POST /app/sign-in", visit(client, "POST", "/app/sign-in", allow=(400,), data={
        "email": "liu.peiyu@example.com", "password": "not the password"})
    yield app, "Sign up", "/app/sign-up", visit(client, "GET", "/app/sign-up")
    yield app, "Sign up: Create account", "POST /app/sign-up", visit(client, "POST", "/app/sign-up", data={
        "name": "Lin Mei-Hua", "email": "lin.meihua@example.com", "password": "an example password"})

    as_customer(client, None)
    yield staff, "Online orders", "/online-orders", visit(client, "GET", "/online-orders")
    yield staff, "Online orders: Mark ready", f"POST /online-orders/{new_order}/ready",\
        visit(client, "POST", f"/online-orders/{new_order}/ready")
    yield staff, "Online orders: Hand over", f"POST /online-orders/{new_order}/hand-over",\
        visit(client, "POST", f"/online-orders/{new_order}/hand-over", data={"employee_id": cashier})
    yield staff, "Online orders: Cancel", "POST /online-orders/3/cancel", visit(client, "POST", "/online-orders/3/cancel")
    yield staff, "Customer service", "/customer-service", visit(client, "GET", "/customer-service")
    yield staff, "Customer service: a conversation", "/customer-service?customer_id=101",\
        visit(client, "GET", "/customer-service?customer_id=101")
    yield staff, "Customer service: Send reply", "POST /customer-service/101",\
        visit(client, "POST", "/customer-service/101", data={
            "employee_id": cashier, "body": "Yes, Dali has 5 left. We can keep one for you."})


def sql_block(entry):
    rows = entry["rows"]
    note = "" if rows is None else f" · {rows} row{'' if rows == 1 else 's'}"
    kind = "one transaction" if entry.get("change") else "query"
    return f"**{title_of(entry)}** ({kind}{note})\n\n```sql\n{entry['sql'].strip()}\n```\n"


def write(found):
    parts = {"staff": ("Staff pages", "http://127.0.0.1:5000/"),
             "app": ("Customer app", "http://127.0.0.1:5000/app")}
    lines = [
        "# The SQL behind the web app",
        "",
        "The web pages don't show their SQL. This file lists every statement each screen sends",
        "to MySQL, as MySQL received it: the values are filled in, so you can paste any of them",
        "into MySQL Workbench. It was made with the sample data, on \"today\" = 30 Nov 2026,",
        "store 1 (QuickMart Asia University) and the demo accounts.",
        "",
        "- Q1 to Q8 are the queries of [queries/queries.sql](../queries/queries.sql), with their",
        "  dates, store and limits filled in by the page.",
        "- A button that changes data runs **one transaction**: everything between",
        "  `START TRANSACTION` and `COMMIT` happens together, or not at all.",
        "",
        f"Made by `webapp/sql_doc.py` on {datetime.now():%d %b %Y}. To update it after changing a query,",
        "run `python sql_doc.py` in the webapp folder.",
        "",
        "## Contents",
        "",
    ]
    for part, (heading, _) in parts.items():
        lines.append(f"- [{heading}](#{heading.lower().replace(' ', '-')})")
        seen = []
        for p, screen, _, _ in found:
            name = screen.split(":")[0]
            if p == part and name not in seen:
                seen.append(name)
        lines += [f"  - {name}" for name in seen]
    for part, (heading, address) in parts.items():
        lines += ["", f"## {heading}", "", f"Open at <{address}>.", ""]
        shared, done = [], set()
        for p, _, _, entries in found:
            for e in entries:
                if p == part and e["where"] in SHARED[part] and e["where"] not in done:
                    done.add(e["where"])
                    shared.append(e)
        if shared:
            where = "on every screen, for the header" if part == "app" else "on every page with a store menu"
            lines += [f"### Asked {where}", ""]
            lines += [sql_block(e) for e in shared]
        for p, screen, path, entries in found:
            if p != part:
                continue
            own = [e for e in entries if e["where"] not in SHARED[part]]
            lines += [f"### {screen}", "", f"`{path}`", ""]
            lines += [sql_block(e) for e in own] or ["Nothing more than the queries above.\n"]
    OUT.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def main():
    try:
        db.connect(database="").close()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"Can't connect to MySQL with the settings in webapp/.env: {e}")
    db.reset_database(TEST_DB)
    app = record_queries()
    app.config["TESTING"] = True
    found = list(screens(app.test_client()))
    db.reset_database(TEST_DB)   # leave the test database as the tests expect it
    write(found)
    count = sum(len(entries) for *_, entries in found)
    print(f"Wrote {OUT} ({len(found)} screens and buttons, {count} statements).")


if __name__ == "__main__":
    main()
