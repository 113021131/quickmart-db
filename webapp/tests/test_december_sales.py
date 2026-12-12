"""database/add_december_sales.py (made-up sales for 1-15 December) and the rule that a sale
counts only once the clock reaches its time (db.sales_cutoff)."""
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import reports

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "database"))
import add_december_sales as december  # noqa: E402

DEC_1, DEC_16 = datetime(2026, 12, 1), datetime(2026, 12, 16)


def rows(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return cur.fetchall()


def sample_data(conn):
    """Everything the December sales must leave as it was."""
    return {
        "sales": rows(conn, "SELECT * FROM Sale ORDER BY sale_id"),
        "items": rows(conn, "SELECT * FROM Sale_Item ORDER BY sale_id, product_id"),
        "stock": rows(conn, "SELECT * FROM Store_Stock ORDER BY store_id, product_id"),
        "restocks": rows(conn, "SELECT * FROM Restock_Order ORDER BY restock_id"),
        "restock_items": rows(conn, "SELECT * FROM Restock_Item ORDER BY restock_id, product_id"),
    }


@pytest.fixture
def december_added(conn, reset_db, tmp_path):
    before = sample_data(conn)
    done = december.add(conn, record=tmp_path / "added.json")
    return before, done, tmp_path / "added.json"


def test_december_sales_fill_1_to_15_december_and_leave_the_rest(conn, december_added):
    before, done, record = december_added
    first, last = done["sales"]
    sales = rows(conn, "SELECT * FROM Sale WHERE sale_id BETWEEN %s AND %s", (first, last))
    assert len(sales) == done["checkouts"] == last - first + 1
    assert all(DEC_1 <= s["sale_time"] < DEC_16 for s in sales)
    assert rows(conn, "SELECT COUNT(*) AS n FROM Sale WHERE sale_time >= %s", (DEC_1,))[0]["n"] == len(sales)

    # Every day, every store, about as busy as October and November (about 54 a day).
    per_day = Counter(s["sale_time"].date() for s in sales)
    assert sorted(per_day) == [date(2026, 12, d) for d in range(1, 16)]
    assert all(40 <= n <= 75 for n in per_day.values()), per_day
    assert {s["store_id"] for s in sales} == {1, 2, 3, 4, 5}
    # Dali isn't open all night (7:00-23:00); the others sell at night too.
    assert all(7 <= s["sale_time"].hour < 23 for s in sales if s["store_id"] == 5)
    # Each cashier works at the store, members shop and walk-ins too, the usual ways to pay.
    staff = {e["employee_id"]: e["store_id"] for e in rows(conn, "SELECT employee_id, store_id FROM Employee")}
    assert all(staff[s["employee_id"]] == s["store_id"] for s in sales)
    assert 0.35 < sum(s["member_id"] is not None for s in sales) / len(sales) < 0.55
    assert {s["payment_method"] for s in sales} == {"Cash", "EasyCard", "LINE Pay", "Credit Card"}

    # October and November, the stock and the old deliveries are exactly as they were.
    after = sample_data(conn)
    assert after["stock"] == before["stock"]
    assert after["sales"][:len(before["sales"])] == before["sales"]
    assert after["items"][:len(before["items"])] == before["items"]
    assert after["restocks"][:len(before["restocks"])] == before["restocks"]
    assert after["restock_items"][:len(before["restock_items"])] == before["restock_items"]


def test_december_sales_follow_the_store_patterns(conn, december_added):
    _, done, _ = december_added
    lines = rows(conn, """
SELECT s.sale_id, s.store_id, si.product_id, si.quantity, si.unit_price, p.unit_price AS list_price,
       p.product_name, ss.quantity AS on_shelf
FROM Sale s
JOIN Sale_Item si ON si.sale_id = s.sale_id
JOIN Product p ON p.product_id = si.product_id
JOIN Store_Stock ss ON ss.store_id = s.store_id AND ss.product_id = si.product_id
WHERE s.sale_id BETWEEN %s AND %s""", done["sales"])
    assert len(lines) == len(rows(conn, "SELECT * FROM Sale_Item WHERE sale_id BETWEEN %s AND %s", done["sales"]))
    assert all(line["on_shelf"] > 0 for line in lines)      # nothing sold from an empty shelf
    assert all(line["unit_price"] in (line["list_price"], round(line["list_price"] * 9 / 10)) for line in lines)
    assert sum(line["quantity"] for line in lines) == done["units"]
    # Products bought together still are: tuna rice ball and tea egg in one checkout.
    baskets = {}
    for line in lines:
        baskets.setdefault(line["sale_id"], set()).add(line["product_name"])
    assert sum({"Rice Ball Tuna", "Tea Egg"} <= b for b in baskets.values()) >= 10


def test_december_deliveries_bring_back_what_december_sold(conn, december_added):
    _, done, _ = december_added
    sold = rows(conn, """
SELECT s.store_id, si.product_id, SUM(si.quantity) AS units
FROM Sale s JOIN Sale_Item si ON si.sale_id = s.sale_id
WHERE s.sale_id BETWEEN %s AND %s
GROUP BY s.store_id, si.product_id""", done["sales"])
    delivered = rows(conn, """
SELECT ro.store_id, ri.product_id, SUM(ri.quantity_received) AS units
FROM Restock_Order ro JOIN Restock_Item ri ON ri.restock_id = ro.restock_id
WHERE ro.restock_id BETWEEN %s AND %s
GROUP BY ro.store_id, ri.product_id""", done["restock_orders"])
    as_map = lambda rs: {(r["store_id"], r["product_id"]): r["units"] for r in rs}  # noqa: E731
    assert as_map(delivered) == as_map(sold)

    orders = rows(conn, """
SELECT ro.*, p.supplier_id AS product_supplier
FROM Restock_Order ro JOIN Restock_Item ri ON ri.restock_id = ro.restock_id
JOIN Product p ON p.product_id = ri.product_id
WHERE ro.restock_id BETWEEN %s AND %s""", done["restock_orders"])
    assert all(o["status"] == "Received" and o["supplier_id"] == o["product_supplier"] for o in orders)
    assert all(DEC_1 <= o["ordered_at"] < o["received_at"] <= december.DELIVERED_BY for o in orders)


def test_december_sales_are_added_once_and_can_be_removed(conn, december_added):
    before, done, record = december_added
    with pytest.raises(december.AlreadyAdded):
        december.add(conn, record=record)
    removed = december.remove(conn, record=record)
    assert removed == {"checkouts": done["checkouts"], "deliveries": done["deliveries"]}
    assert sample_data(conn) == before and not record.exists()
    with pytest.raises(FileNotFoundError):
        december.remove(conn, record=record)


def test_the_same_seed_gives_the_same_sales(conn):
    p = december.learn(conn)
    import random
    first = december.make_sales(p, random.Random(1))
    assert first == december.make_sales(p, random.Random(1)) != december.make_sales(p, random.Random(2))


# ---------------------------------------------------------------- a sale counts once its time comes

def test_a_pinned_day_counts_its_sales_and_none_after(conn, december_added, monkeypatch):
    monkeypatch.setenv("APP_TODAY", "2026-12-05")
    day = reports.dashboard(conn, date(2026, 12, 5))["totals"]["rows"]
    assert sum(r["checkouts"] for r in day) == rows(
        conn, "SELECT COUNT(*) AS n FROM Sale WHERE DATE(sale_time) = '2026-12-05'")[0]["n"] > 0
    # 6 December is after "today": nothing yet, and the latest day with sales is the 5th.
    assert sum(r["checkouts"] for r in reports.dashboard(conn, date(2026, 12, 6))["totals"]["rows"]) == 0
    assert reports.latest_sale_day(conn, date(2026, 12, 15)) == date(2026, 12, 5)
    month = reports.profit_by_category(conn, date(2026, 12, 1), date(2026, 12, 31))["rows"]
    assert sum(r["units_sold"] for r in month) == rows(conn, """
SELECT SUM(si.quantity) AS n FROM Sale s JOIN Sale_Item si ON si.sale_id = s.sale_id
WHERE s.sale_time >= '2026-12-01' AND s.sale_time < '2026-12-06'""")[0]["n"]


def test_with_the_real_date_a_sale_counts_once_its_time_comes(client, conn, reset_db, monkeypatch):
    """A sale saved for later today (like the made-up December sales) isn't on the dashboard,
    the member's card or receipts until the clock reaches it."""
    import member_queries as mq
    monkeypatch.setenv("APP_TODAY", "")
    member = 5
    with conn.cursor() as cur:
        for minutes in (-1, 30):     # one a minute ago, one in half an hour
            cur.execute("INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method) "
                        "VALUES (1, 1, %s, %s, 'Cash')", (member, datetime.now() + timedelta(minutes=minutes)))
            cur.execute("INSERT INTO Sale_Item VALUES (LAST_INSERT_ID(), 10, 1, 55)")
        cur.execute("SELECT MAX(sale_id) AS later FROM Sale")
        later = cur.fetchone()["later"]
    now = datetime.now()
    if (now + timedelta(minutes=31)).date() != now.date():
        pytest.skip("too close to midnight: the later sale would be on tomorrow")

    totals = client.get("/api/dashboard").get_json()["totals"]["rows"]
    assert sum(r["checkouts"] for r in totals) == 1          # the sample data has nothing today
    receipts = mq.receipts(conn, member)["rows"]
    assert receipts[0]["sale_id"] == later - 1 and later not in {r["sale_id"] for r in receipts}
    assert mq.receipt(conn, member, later)[0]["rows"] == []
    card = mq.member_card(conn, member)["rows"][0]
    assert card["purchases"] == len(receipts)


def test_after_a_reload_they_can_be_added_again_and_new_checkouts_are_never_removed(december_added):
    import db
    _, done, record = december_added
    db.reset_database(db.settings()["database"])       # reset-db, or seed.sql in Workbench
    conn = db.connect()
    try:
        # A checkout made since then gets the first freed sale number. It must stay.
        with conn.cursor() as cur:
            cur.execute("INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method) "
                        "VALUES (1, 1, NULL, '2026-12-11 09:00:00', 'Cash')")
            new_sale = cur.lastrowid
        assert new_sale == done["sales"][0]
        assert december.remove(conn, record=record) == {"checkouts": 0, "deliveries": 0}
        assert not record.exists()
        assert rows(conn, "SELECT sale_id FROM Sale WHERE sale_id = %s", (new_sale,))

        again = december.add(conn, record=record)
        assert again["checkouts"] == done["checkouts"] and again["sales"][0] == new_sale + 1
        assert december.remove(conn, record=record)["checkouts"] == done["checkouts"]
        assert rows(conn, "SELECT sale_id FROM Sale WHERE sale_id = %s", (new_sale,))
    finally:
        conn.close()


def test_reset_db_december_reloads_the_sample_data_and_adds_december(reset_db):
    import db
    from app import app
    record = december.record_for(db.settings()["database"])
    try:
        result = app.test_cli_runner().invoke(args=["reset-db", "--december", "--yes"])
        assert result.exit_code == 0, result.output
        assert "reloaded from schema.sql and seed.sql" in result.output
        assert f"Added to {db.settings()['database']}: " in result.output and record.exists()
        conn = db.connect()
        try:
            assert rows(conn, "SELECT COUNT(*) AS n FROM Sale WHERE sale_time >= %s", (DEC_1,))[0]["n"] > 700
        finally:
            conn.close()
    finally:
        record.unlink(missing_ok=True)
