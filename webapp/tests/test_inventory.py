"""The Inventory page: each product's cost, price and stock at one store, and − and + to
change the stock (stock.py: one transaction, never below 0)."""
import re
from decimal import ROUND_HALF_UP, Decimal
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

import db
import stock
from customer_actions import ActionError
from pages import format_money
from test_pages import Page, get_html, selected

GREEN_TEA = 2   # store 1 (QuickMart Asia University): 32 in stock, reorder level 24


# ---------------------------------------------------------------- helpers

def token(client):
    """The form secret of this browser's session (every form sent with POST must send it)."""
    with client.session_transaction() as session:
        return session.setdefault("csrf_token", "test-form-token")


def change(client, product_id, amount, direction, store_id=1, **form):
    """Press + (direction "add") or − ("remove") with amount in the box."""
    return client.post(f"/inventory/{product_id}", data={
        "csrf_token": token(client), "store_id": store_id, "amount": amount, "change": direction, **form})


def follow(client, res):
    assert res.status_code == 302, res.get_data(as_text=True)[:300]
    return get_html(client, res.headers["Location"].split("#")[0])


def text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def in_stock(conn, store_id, product_id):
    with conn.cursor() as cur:
        cur.execute("SELECT quantity FROM Store_Stock WHERE store_id = %s AND product_id = %s",
                    (store_id, product_id))
        return cur.fetchone()["quantity"]


def products(conn, store_id):
    with conn.cursor() as cur:
        cur.execute("""
SELECT p.product_id, p.product_name, p.barcode, p.unit_cost, p.unit_price, ss.quantity, ss.reorder_level
FROM Store_Stock ss JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = %s""", (store_id,))
        return {r["product_id"]: r for r in cur.fetchall()}


def row_of(html, product_id):
    """The <tr> of one product, and the message row under it (if any)."""
    match = re.search(rf'<tr data-row id="product-{product_id}".*?</tr>(\s*<tr class="change-row">.*?</tr>)?', html, re.S)
    assert match, f"no row for product {product_id}"
    return match.group(0)


def tile(html, name):
    return re.search(rf'data-total="{name}">([^<]+)<', html).group(1)


# ---------------------------------------------------------------- the page

def test_every_product_with_its_cost_price_and_stock(client, conn):
    p = Page(get_html(client, "/inventory"))
    rows = p.tables["inventory"]
    expected = products(conn, 1)
    assert len(rows) == len(expected) == 60
    assert selected(p.selects["store_id"]) == ["1"], "the first store when none is chosen"
    by_name = {r[0].rsplit(" ", 1)[0]: r for r in rows}  # "Green Tea 600ml 4710...": the name, then the barcode
    for product in expected.values():
        row = by_name[product["product_name"]]
        cost, price = product["unit_cost"], product["unit_price"]
        assert row[0] == f'{product["product_name"]} {product["barcode"]}'
        margin = (100 * (price - cost) / price).quantize(Decimal("0.1"), ROUND_HALF_UP)  # as MySQL's ROUND
        assert row[1:5] == [format_money(cost), format_money(price), format_money(price - cost), f"{margin}%"]
        assert row[5].endswith(f'{product["quantity"]:,}')
        assert row[6] == f'{product["reorder_level"]:,}'


def test_the_table_has_the_api_rows(client):
    rows = Page(get_html(client, "/inventory?store_id=3")).tables["inventory"]
    res = client.get("/api/stores/3/inventory")
    assert res.status_code == 200
    report = res.get_json()
    assert report["query"] == "Inventory" and "FROM Store_Stock ss" in report["sql"]
    # The page groups the rows by category, in the API's order.
    assert [r[0].rsplit(" ", 1)[0] for r in rows] == [r["product_name"] for r in report["rows"]]
    assert client.get("/api/stores/99/inventory").status_code == 404


def test_the_totals_add_up(client, conn):
    html = get_html(client, "/inventory")
    rows = products(conn, 1).values()
    assert tile(html, "products") == "60"
    assert tile(html, "units") == f'{sum(r["quantity"] for r in rows):,}'
    at_cost = sum((r["quantity"] * r["unit_cost"] for r in rows), Decimal(0))
    at_price = sum((r["quantity"] * r["unit_price"] for r in rows), Decimal(0))
    assert tile(html, "at-cost") == format_money(at_cost)
    assert tile(html, "at-price") == format_money(at_price)
    assert f"{format_money(at_price - at_cost)} profit once it all sells" in text(html)


def test_another_store(client, conn):
    p = Page(get_html(client, "/inventory?store_id=4"))
    assert selected(p.selects["store_id"]) == ["4"]
    assert len(p.tables["inventory"]) == len(products(conn, 4))
    assert get_html(client, "/inventory?store_id=99", 404)


def test_search_by_name_or_barcode(client, conn):
    html = get_html(client, "/inventory?store_id=4&q=tea")
    rows = Page(html).tables["inventory"]
    assert rows and all("tea" in r[0].lower() for r in rows)
    assert tile(html, "products") == str(len(rows))
    assert f"{len(rows)} products match “tea”" in text(html)
    assert 'href="/inventory?store_id=4">Show all products' in html
    assert html.count('<input type="hidden" name="q" value="tea">') == len(rows), "+ and − keep the search"

    barcode = products(conn, 1)[GREEN_TEA]["barcode"]
    rows = Page(get_html(client, f"/inventory?q={barcode}")).tables["inventory"]
    assert [r[0] for r in rows] == [f"Green Tea 600ml {barcode}"]

    for nothing in ("%", "_", "no such product"):           # % and _ mean themselves, not "anything"
        html = get_html(client, "/inventory?" + urlencode({"q": nothing}))
        assert Page(html).tables["inventory"] == []
        assert "No product at this store matches" in text(html) and tile(html, "products") == "0"


def test_every_stock_form_sends_the_secret_and_ignores_enter(client):
    html = get_html(client, "/inventory")
    forms = re.findall(r'<form\b[^>]*method="post".*?</form>', html, re.S)
    assert len(forms) == 60
    for form in forms:
        assert 'name="csrf_token"' in form, form[:120]
        # Enter in the box presses the form's first submit button: it must be the disabled one.
        first = re.search(r'<button type="submit"[^>]*>', form).group(0)
        assert "disabled" in first and "hidden" in first, first


# ---------------------------------------------------------------- + and −

def test_add_stock(client, conn, reset_db):
    other_store = in_stock(conn, 2, GREEN_TEA)
    res = change(client, GREEN_TEA, 10, "add")
    location = urlsplit(res.headers["Location"])
    assert location.path == "/inventory" and location.fragment == f"product-{GREEN_TEA}"
    assert parse_qs(location.query) == {"store_id": ["1"], "changed": [str(GREEN_TEA)]}
    assert in_stock(conn, 1, GREEN_TEA) == 42
    html = follow(client, res)
    row = row_of(html, GREEN_TEA)
    assert 'class="is-changed"' in row
    assert "Added 10 Green Tea 600ml: 32 → 42 in stock." in text(row), "the message is under the row"
    assert in_stock(conn, 2, GREEN_TEA) == other_store, "only store 1 changed"
    # The message is shown once: reloading the page doesn't show it again.
    assert "Added 10" not in text(get_html(client, res.headers["Location"].split("#")[0]))


def test_take_away_and_restock_alerts(client, conn, reset_db):
    html = follow(client, change(client, GREEN_TEA, 10, "remove"))
    assert "Took away 10 Green Tea 600ml: 32 → 22 in stock. It's now on Restock alerts." in text(row_of(html, GREEN_TEA))
    restock = Page(get_html(client, "/restock?store_id=1")).tables["restock-alerts"]
    assert ["Low", "Green Tea 600ml", "22", "24"] in [r[:4] for r in restock]

    html = follow(client, change(client, GREEN_TEA, 10, "add"))
    assert "Added 10 Green Tea 600ml: 22 → 32 in stock. It's off Restock alerts." in text(row_of(html, GREEN_TEA))
    restock = Page(get_html(client, "/restock?store_id=1")).tables["restock-alerts"]
    assert "Green Tea 600ml" not in [r[1] for r in restock]


def test_never_below_zero(client, conn, reset_db):
    html = follow(client, change(client, GREEN_TEA, 33, "remove"))
    row = row_of(html, GREEN_TEA)
    assert "Only 32 Green Tea 600ml in stock, so 33 can't be taken away. Nothing changed." in text(row)
    assert 'role="alert"' in row
    assert in_stock(conn, 1, GREEN_TEA) == 32

    html = follow(client, change(client, GREEN_TEA, 32, "remove"))
    row = row_of(html, GREEN_TEA)
    assert in_stock(conn, 1, GREEN_TEA) == 0
    assert "Out of stock" in text(row)
    assert re.search(r'value="remove"[^>]* disabled', row), "nothing left to take away"


@pytest.mark.parametrize("amount", ["0", "-1", "1001", "2.5", "abc", ""])
def test_amount_must_be_1_to_1000(client, conn, amount):
    html = follow(client, change(client, GREEN_TEA, amount, "add"))
    assert "Type how many: a whole number from 1 to 1,000." in text(row_of(html, GREEN_TEA))
    assert in_stock(conn, 1, GREEN_TEA) == 32


def test_plus_or_minus_must_be_pressed(client, conn):
    html = follow(client, change(client, GREEN_TEA, 5, ""))
    assert "Press + to add to the stock, or − to take some away." in text(html)
    assert in_stock(conn, 1, GREEN_TEA) == 32


def test_a_search_is_kept(client, reset_db):
    res = change(client, GREEN_TEA, 1, "add", q="green")
    assert parse_qs(urlsplit(res.headers["Location"]).query)["q"] == ["green"]


def test_unknown_product_store_or_no_secret(client, conn):
    assert change(client, 999, 1, "add").status_code == 404
    assert change(client, GREEN_TEA, 1, "add", store_id=99).status_code == 404
    assert change(client, GREEN_TEA, 1, "add", store_id="").status_code == 400
    res = client.post(f"/inventory/{GREEN_TEA}", data={"store_id": 1, "amount": 5, "change": "add"})
    assert res.status_code == 400 and res.mimetype == "text/html"
    assert client.get(f"/inventory/{GREEN_TEA}").status_code == 405
    assert in_stock(conn, 1, GREEN_TEA) == 32


# ---------------------------------------------------------------- the transaction (stock.py)

def test_adjust_stock_is_one_transaction(conn, reset_db):
    done = stock.adjust_stock(conn, 1, GREEN_TEA, -5)
    assert (done["stock_before"], done["stock_after"], done["product_name"]) == (32, 27, "Green Tea 600ml")
    sql = done["sql"]
    assert sql.startswith("START TRANSACTION;") and sql.endswith("COMMIT;")
    assert "FOR UPDATE OF ss" in sql and "SET quantity = quantity - 5" in sql
    assert in_stock(conn, 1, GREEN_TEA) == 27


@pytest.mark.parametrize("bad", [0, 1001, -1001, True, "5", 2.0])
def test_adjust_stock_refuses_bad_changes(conn, bad):
    with pytest.raises(ActionError):
        stock.adjust_stock(conn, 1, GREEN_TEA, bad)
    assert in_stock(conn, 1, GREEN_TEA) == 32


def test_adjust_stock_rolls_back(conn):
    with pytest.raises(ActionError) as error:
        stock.adjust_stock(conn, 1, GREEN_TEA, -40)
    assert error.value.status == 409
    with pytest.raises(ActionError) as error:
        stock.adjust_stock(conn, 1, 999, 1)
    assert error.value.status == 404
    assert in_stock(conn, 1, GREEN_TEA) == 32
    other = db.connect()                              # nothing is left locked: another connection
    try:                                              # can lock the row at once
        other.begin()
        with other.cursor() as cur:
            cur.execute("SELECT quantity FROM Store_Stock WHERE store_id = 1 AND product_id = %s FOR UPDATE NOWAIT",
                        (GREEN_TEA,))
            assert cur.fetchone()["quantity"] == 32
        other.rollback()
    finally:
        other.close()
