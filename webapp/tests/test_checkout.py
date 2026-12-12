"""Checkout: the sale and the stock change happen together, or not at all."""
import threading

import pytest

import db
from checkout import CheckoutError, checkout

pytestmark = pytest.mark.usefixtures("reset_db")

STORE = 1                # QuickMart Asia University
CASHIER = 3              # Huang Shu-Fen, works at store 1
OTHER_STORE_CASHIER = 7  # works at store 2


def scalar(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return next(iter(cur.fetchone().values()))


def stock(conn, product_id, store_id=STORE):
    return scalar(conn, "SELECT quantity FROM Store_Stock WHERE store_id=%s AND product_id=%s",
                  (store_id, product_id))


def sale_count(conn):
    return scalar(conn, "SELECT COUNT(*) FROM Sale")


def a_product_that_10_more_sales_push_below_reorder(conn):
    with conn.cursor() as cur:
        cur.execute("""
SELECT ss.product_id, p.product_name, ss.quantity, ss.reorder_level
FROM Store_Stock ss JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = %s AND ss.quantity > ss.reorder_level AND ss.quantity - 10 <= ss.reorder_level
ORDER BY ss.product_id LIMIT 1""", (STORE,))
        return cur.fetchone()


def restock_alert_names(client):
    rows = client.get(f"/api/reports/restock-alerts?store_id={STORE}").get_json()["rows"]
    return {r["product_name"]: r for r in rows}


def post(client, **body):
    body = {"store_id": STORE, "employee_id": CASHIER, "member_id": None,
            "payment_method": "Cash"} | body
    return client.post("/api/checkout", json=body)


def test_demo_story_sale_puts_product_on_restock_alerts(client, conn):
    """Sell 10 of a product: its stock drops below the reorder level and it shows up in Q1."""
    target = a_product_that_10_more_sales_push_below_reorder(conn)
    pid, name = target["product_id"], target["product_name"]
    revenue_before = client.get("/api/dashboard").get_json()["totals"]["rows"][0]["revenue"]
    assert name not in restock_alert_names(client)

    res = post(client, items=[{"product_id": pid, "quantity": 10}])
    assert res.status_code == 201, res.get_json()
    sale = res.get_json()

    assert stock(conn, pid) == target["quantity"] - 10
    line = sale["items"][0]
    assert line["stock_before"] == target["quantity"] and line["stock_after"] == target["quantity"] - 10
    assert line["needs_restock"] and sale["now_needs_restock"] == [name]
    assert sale["sale_time"].startswith("2026-11-30 ")

    # It is now on the Restock alerts report, and its 10 units count in "sold last 7 days".
    alert = restock_alert_names(client)[name]
    assert alert["in_stock"] == target["quantity"] - 10
    assert alert["sold_last_7_days"] >= 10

    # And the dashboard's revenue for today went up by the sale total.
    revenue_after = client.get("/api/dashboard").get_json()["totals"]["rows"][0]["revenue"]
    assert revenue_after == revenue_before + sale["total"]


def test_with_the_real_date_a_new_sale_lands_on_today_and_old_days_stay(client, monkeypatch):
    """APP_TODAY empty (the app's default): the sale is saved with the real date and time,
    today's dashboard shows it, and the sample days keep their own numbers."""
    from datetime import date, datetime, timedelta
    monkeypatch.setenv("APP_TODAY", "")
    today = date.today().isoformat()
    old_day = client.get("/api/dashboard?day=2026-11-30").get_json()["totals"]["rows"]
    before = client.get("/api/dashboard").get_json()["totals"]["rows"]

    res = post(client, items=[{"product_id": 10, "quantity": 2}])
    assert res.status_code == 201, res.get_json()
    sale = res.get_json()
    saved = datetime.fromisoformat(sale["sale_time"])
    assert saved.date().isoformat() == today and abs(datetime.now() - saved) < timedelta(minutes=1)

    after = client.get("/api/dashboard").get_json()["totals"]["rows"]
    assert sum(r["checkouts"] for r in after) == sum(r["checkouts"] for r in before) + 1
    assert sum(r["revenue"] for r in after) == sum(r["revenue"] for r in before) + sale["total"]
    assert client.get("/api/dashboard?day=2026-11-30").get_json()["totals"]["rows"] == old_day
    page = client.get("/").get_data(as_text=True)
    assert 'id="day-live" data-live' in page and "No sales on" not in page


def test_sale_rows_are_saved(client, conn):
    res = post(client, member_id=5, payment_method="LINE Pay",
               items=[{"product_id": 10, "quantity": 2}, {"product_id": 38, "quantity": 1}])
    assert res.status_code == 201
    sale = res.get_json()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM Sale WHERE sale_id = %s", (sale["sale_id"],))
        row = cur.fetchone()
        cur.execute("SELECT product_id, quantity, unit_price FROM Sale_Item WHERE sale_id = %s "
                    "ORDER BY product_id", (sale["sale_id"],))
        items = cur.fetchall()
    assert (row["store_id"], row["employee_id"], row["member_id"], row["payment_method"]) == \
        (STORE, CASHIER, 5, "LINE Pay")
    # Latte (M) is NT$55, Croissant NT$35
    assert [(i["product_id"], i["quantity"], int(i["unit_price"])) for i in items] == [(10, 2, 55), (38, 1, 35)]
    assert sale["total"] == 2 * 55 + 35


def test_show_sql_lists_the_whole_transaction(client, reset_db):     # it makes a real sale
    sql = post(client, items=[{"product_id": 1, "quantity": 1}]).get_json()["sql"]
    order = ["START TRANSACTION;", "FOR UPDATE OF ss", "INSERT INTO Sale ", "INSERT INTO Sale_Item",
             "UPDATE Store_Stock", "COMMIT;"]
    positions = [sql.index(part) for part in order]
    assert positions == sorted(positions)
    assert "%s" not in sql


def test_not_enough_stock_saves_nothing(client, conn):
    before = (sale_count(conn), stock(conn, 1), stock(conn, 2))
    res = post(client, items=[{"product_id": 1, "quantity": 1},
                              {"product_id": 2, "quantity": stock(conn, 2) + 1}])
    assert res.status_code == 409
    body = res.get_json()
    assert "Not enough stock" in body["error"]
    assert body["details"]["short"][0]["product_id"] == 2
    # Product 1 had enough, but it was not sold either: all or nothing.
    assert (sale_count(conn), stock(conn, 1), stock(conn, 2)) == before


def test_selling_the_last_unit_is_allowed(client, conn):
    left = stock(conn, 1)
    assert post(client, items=[{"product_id": 1, "quantity": left}]).status_code == 201
    assert stock(conn, 1) == 0
    assert post(client, items=[{"product_id": 1, "quantity": 1}]).status_code == 409


def test_same_product_twice_is_merged(client, conn):
    before = stock(conn, 1)
    sale = post(client, items=[{"product_id": 1, "quantity": 1},
                               {"product_id": 1, "quantity": 2}]).get_json()
    assert [(i["product_id"], i["quantity"]) for i in sale["items"]] == [(1, 3)]
    assert stock(conn, 1) == before - 3


def test_price_comes_from_the_database_not_the_browser(client):
    sale = post(client, items=[{"product_id": 1, "quantity": 1, "unit_price": 0}]).get_json()
    assert sale["items"][0]["unit_price"] == 25  # Oolong Tea 600ml


@pytest.mark.parametrize("body, message", [
    ({"employee_id": OTHER_STORE_CASHIER, "items": [{"product_id": 1, "quantity": 1}]}, "does not work at store"),
    ({"member_id": 9999, "items": [{"product_id": 1, "quantity": 1}]}, "does not exist"),
    ({"payment_method": "Bitcoin", "items": [{"product_id": 1, "quantity": 1}]}, "Payment method"),
    ({"items": [{"product_id": 9999, "quantity": 1}]}, "Not sold at store"),
    ({"items": []}, "at least one product"),
    ({"items": [{"product_id": 1, "quantity": 0}]}, "at least 1"),
    ({"items": [{"product_id": 1, "quantity": "two"}]}, "whole-number"),
    ({"items": [{"product_id": 1, "quantity": 101}]}, "At most 100"),
    ({"store_id": None, "items": [{"product_id": 1, "quantity": 1}]}, '"store_id" is required'),
])
def test_bad_checkout_is_refused_and_saves_nothing(client, conn, body, message):
    before = (sale_count(conn), stock(conn, 1))
    res = post(client, **body)
    assert res.status_code == 400
    assert message in res.get_json()["error"]
    assert (sale_count(conn), stock(conn, 1)) == before


def test_not_json_is_refused(client):
    res = client.post("/api/checkout", data="store_id=1")
    assert res.status_code == 400


def test_two_cashiers_cannot_both_sell_the_last_units(conn):
    """Two checkouts at the same moment each want all the stock: exactly one succeeds."""
    left = stock(conn, 5)
    results, start = [], threading.Barrier(2)

    def sell():
        c = db.connect()
        try:
            start.wait()
            checkout(c, STORE, CASHIER, None, "Cash", [{"product_id": 5, "quantity": left}],
                     "2026-11-30 12:00:00")
            results.append("sold")
        except CheckoutError as e:
            results.append(e.status)
        finally:
            c.close()

    threads = [threading.Thread(target=sell) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results, key=str) == [409, "sold"]
    assert stock(conn, 5) == 0
