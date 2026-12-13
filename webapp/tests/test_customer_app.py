"""The customer app at /app.

Guests can look around and fill a cart; ordering, orders and the chat need an account;
membership is optional. These tests check each of those rules, the numbers on every screen
against the database (worked out again here in Python from the raw rows), the order's whole
life (placed, ready, handed over: a sale), the chat both ways, joining as a member, the
member card's barcode, and that no screen shows SQL (docs/webapp-sql.md lists it)."""
import re
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import ROUND_FLOOR, Decimal
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from werkzeug.security import check_password_hash

import barcode
import customer
import customer_actions as actions
import customer_queries as cq
import member_queries
import membership
from pages import format_money

PASSWORD = "quickmart"                  # every sample account's password
TODAY = date(2026, 11, 30)              # APP_TODAY in conftest.py
LIU = "liu.peiyu@example.com"           # customer 87, member 87: the member with the most purchases
MEMBER, NAME = 87, "Liu Pei-Yu"
KAO = "kao.tingyu@example.com"          # customer 101: no member card, wrote a message nobody has read yet
SHIH = "shih.yuan@example.com"          # customer 102: order 3, placed, pickup at store 1
CHIU = "chiu.weiting@example.com"       # customer 17, member 17: orders 4 (a delivery from store 3) and 5, handed over
# The other sample orders: 1 is cancelled, 2 (Hung Yu-Ting, store 4) is handed over. Order 3 is the only open one,
# so a test that needs another open order places it through the app (place_order below).

GUEST_SCREENS = ["/app/", "/app/shop", "/app/shop?q=tea", "/app/shop?category=3", "/app/shop/1", "/app/stores",
                 "/app/cart", "/app/membership", "/app/sign-in", "/app/sign-up"]
ACCOUNT_SCREENS = ["/app/checkout", "/app/orders", "/app/orders/3", "/app/chat",
                   "/app/card", "/app/receipts", "/app/receipts/3289", "/app/insights"]


# ---------------------------------------------------------------- helpers

def token(client):
    """The form secret of this browser's session (every form sent with POST must send it)."""
    with client.session_transaction() as session:
        return session.setdefault("csrf_token", "test-form-token")


def post(client, path, data=None, script=False, **kwargs):
    """A form sent like the browser sends it; script=True like customer.js sends it."""
    headers = {"X-Requested-With": "fetch"} if script else {}
    return client.post(path, data={"csrf_token": token(client), **(data or {})}, headers=headers, **kwargs)


def log_in(client, email=LIU, password=PASSWORD, **form):
    return post(client, "/app/sign-in", {"email": email, "password": password, **form})


def add(client, product_id, quantity=1, script=False, **form):
    return post(client, "/app/cart", {"product_id": product_id, "quantity": quantity, "action": "add", **form},
                script=script)


def choose_store(client, store_id):
    return post(client, "/app/stores", {"store_id": store_id, "next": "/app/"})


def order(client, fulfilment="Pickup", address="", payment="LINE Pay"):
    return post(client, "/app/checkout", {"fulfilment": fulfilment, "address": address, "payment": payment})


def page(client, path, status=200, **kwargs):
    response = client.get(path, **kwargs)
    assert response.status_code == status, (path, response.status_code)
    return response.get_data(as_text=True)


def text(html):
    """The words on the page, tags removed and spaces squeezed, for 'is this shown' checks."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def section(html, heading_id):
    """The HTML of the <section> or <aside> that heading_id names."""
    found = re.search(rf'<(section|aside)\b[^>]*aria-labelledby="{heading_id}"[^>]*>(.*?)</\1>', html, re.S)
    assert found, heading_id
    return found.group(2)


def receipt_ids(html):
    return [int(i) for i in re.findall(r'href="/app/receipts/(\d+)"', html)]


def rows(conn, sql, params=None):
    conn.commit()  # see what the app committed since this connection's last read
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def one(conn, sql, params=None):
    found = rows(conn, sql, params)
    assert len(found) == 1, found
    return found[0]


def stock(conn, store_id, product_id):
    return one(conn, "SELECT quantity FROM Store_Stock WHERE store_id = %s AND product_id = %s",
               (store_id, product_id))["quantity"]


def member_price(price):
    return (Decimal(price) * Decimal("0.9")).to_integral_value(rounding=ROUND_FLOOR)


def points(total):
    return int(total // 50)


def my_sales(conn, member_id=MEMBER):
    """Every sale of the member with its total, added up here from the raw sale items."""
    sales = {}
    for r in rows(conn, """SELECT s.sale_id, s.sale_time, s.store_id, si.product_id, si.quantity, si.unit_price
                           FROM Sale s JOIN Sale_Item si ON si.sale_id = s.sale_id
                           WHERE s.member_id = %s""", (member_id,)):
        sale = sales.setdefault(r["sale_id"], {"time": r["sale_time"], "store_id": r["store_id"],
                                               "total": Decimal(0), "items": []})
        sale["total"] += r["quantity"] * r["unit_price"]
        sale["items"].append(r)
    return sales


def in_stock_products(conn, store_id, at_least=5, price_from=20, price_to=60, count=2):
    """Products the store has plenty of, in a price range: handy for an order."""
    return rows(conn, """SELECT p.product_id, p.product_name, p.unit_price, ss.quantity
                         FROM Product p JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %s
                         WHERE ss.quantity >= %s AND p.unit_price BETWEEN %s AND %s
                         ORDER BY p.product_id LIMIT %s""", (store_id, at_least, price_from, price_to, count))


def place_order(client, conn, email, store_id, fulfilment="Pickup", address="", payment="LINE Pay"):
    """Log in, put two products of the store in the cart and order them; return the order id."""
    log_in(client, email)
    choose_store(client, store_id)
    for product in in_stock_products(conn, store_id):
        add(client, product["product_id"])
    response = order(client, fulfilment, address, payment)
    assert response.status_code == 302, text(response.get_data(as_text=True))
    return int(re.fullmatch(r"/app/orders/(\d+)", response.headers["Location"]).group(1))


# ---------------------------------------------------------------- guests

@pytest.mark.parametrize("path", GUEST_SCREENS)
def test_guests_can_look_around(client, path):
    html = page(client, path)
    assert 'class="topbar"' in html and 'class="tabbar"' in html
    assert re.search(r'<a class="icon-link account-link" href="/app/sign-in"[^>]*>.*?Log in</span></a>', html, re.S)


def test_account_is_the_log_in_form_for_a_guest(client):
    assert client.get("/app/account").headers["Location"] == "/app/sign-in"
    log_in(client)
    html = page(client, "/app/account")
    assert NAME in text(html) and re.search(r'<a class="icon-link account-link" href="/app/account"', html)


@pytest.mark.parametrize("path", ACCOUNT_SCREENS)
def test_ordering_and_the_rest_need_an_account(client, path):
    response = client.get(path)
    assert response.status_code == 302
    location = urlsplit(response.headers["Location"])
    assert location.path == "/app/sign-in" and parse_qs(location.query) == {"next": [path]}
    # The sign-in screen says why, and logging in comes back here.
    assert "Log in" in text(page(client, response.headers["Location"]))
    assert log_in(client, next=path).headers["Location"] == path


def test_a_guest_fills_a_cart_and_keeps_it_when_logging_in(client, conn):
    first, second = in_stock_products(conn, 1)
    assert add(client, first["product_id"], 2).headers["Location"] == "/app/cart"    # without the page script
    assert add(client, second["product_id"], next="/app/shop?q=tea").headers["Location"] == "/app/shop?q=tea"
    add(client, first["product_id"])                           # adding again adds up
    html = page(client, "/app/cart")
    shown = dict(re.findall(r'<li class="cart-line" id="line-(\d+)">.*?<span class="qty-value">(\d+)</span>', html, re.S))
    assert shown == {str(first["product_id"]): "3", str(second["product_id"]): "1"}
    total = first["unit_price"] * 3 + second["unit_price"]
    assert f"Total {format_money(total)}" in text(section(html, "summary-title"))
    assert "Log in to order" in text(html) and "Check out" not in text(html)
    assert re.search(r'<span data-cart-number>4</span>', html)

    log_in(client, SHIH)
    html = page(client, "/app/cart")
    assert "Check out" in text(html) and len(re.findall(r'class="cart-line"', html)) == 2


def test_cart_buttons_set_and_remove(client, conn):
    product = in_stock_products(conn, 1, count=1)[0]
    pid = product["product_id"]
    add(client, pid)
    post(client, "/app/cart", {"product_id": pid, "quantity": 5, "action": "set"})
    assert '<span class="qty-value">5</span>' in page(client, "/app/cart")
    post(client, "/app/cart", {"product_id": pid, "quantity": 0, "action": "set"})  # 0 takes it out
    assert "Your cart is empty." in text(page(client, "/app/cart"))
    add(client, pid)
    post(client, "/app/cart", {"product_id": pid, "action": "remove"})
    assert "Your cart is empty." in text(page(client, "/app/cart"))


def test_cart_limits(client, conn):
    pid = in_stock_products(conn, 1, count=1)[0]["product_id"]
    add(client, pid, 15)
    add(client, pid, 15)                                         # at most 20 of one product
    assert '<span class="qty-value">20</span>' in page(client, "/app/cart")
    assert post(client, "/app/cart", {"product_id": pid, "quantity": 21, "action": "set"}).status_code == 400
    assert add(client, 99999).status_code == 404
    assert post(client, "/app/cart", {"product_id": "x", "quantity": 1}).status_code == 400
    others = [r["product_id"] for r in rows(conn, "SELECT product_id FROM Product WHERE product_id <> %s ORDER BY product_id", (pid,))]
    for other in others[:29]:
        assert add(client, other).status_code == 302
    full = add(client, others[29])                               # 30 different products at most
    assert full.status_code == 400 and "can hold 30 different products" in text(full.get_data(as_text=True))
    by_set = post(client, "/app/cart", {"product_id": others[29], "quantity": 1, "action": "set"})  # − n + too
    assert by_set.status_code == 400 and "can hold 30 different products" in text(by_set.get_data(as_text=True))


def test_add_to_cart_from_the_page_script_answers_json(client, conn):
    product = in_stock_products(conn, 1, count=1)[0]
    answer = add(client, product["product_id"], 2, script=True)
    assert answer.status_code == 200
    assert answer.get_json() == {"ok": True, "count": 2, "quantity": 2,
                                 "message": f"Added {product['product_name']} to your cart."}
    missing = add(client, 99999, script=True)
    assert missing.status_code == 404
    assert missing.get_json() == {"ok": False, "error": "There's no product 99999 in the shop."}


def control(html, product_id):
    """The first Add / − n + control of one product on a page."""
    found = re.search(rf'<div class="cart-control" data-cart-control="{product_id}"[^>]*>.*?</form>\s*<form.*?</form>\s*</div>',
                      html, re.S)
    assert found, product_id
    return found.group(0)


def test_a_card_turns_add_into_the_quantity_in_the_cart(client, conn):
    p = in_stock_products(conn, 1, count=1)[0]
    pid = p["product_id"]
    html = control(page(client, "/app/shop"), pid)
    assert 'data-qty="0"' in html and "data-add>" in html and re.search(r"data-step-form[^>]*hidden>", html)

    add(client, pid, 2)                                          # in the cart: − 2 + instead of Add
    html = control(page(client, "/app/shop"), pid)
    assert 'data-qty="2"' in html and "data-add hidden>" in html and not re.search(r"data-step-form[^>]*hidden>", html)
    assert '<span class="step-qty" data-step-number>2</span>' in html
    assert 'value="1" data-step="less" aria-label="One less ' in html and 'value="3" data-step="more"' in html

    # Without JavaScript the buttons are plain forms, back to the card.
    response = post(client, "/app/cart", {"product_id": pid, "action": "set", "quantity": 1, "next": f"/app/shop#p-{pid}"})
    assert response.status_code == 302 and response.headers["Location"].endswith(f"/app/shop#p-{pid}")
    assert 'value="0" data-step="less" aria-label="Remove ' in control(page(client, "/app/shop"), pid)  # at 1, a bin

    # customer.js sends the same forms and reads the new quantity from the answer.
    answer = post(client, "/app/cart", {"product_id": pid, "action": "set", "quantity": 4}, script=True).get_json()
    assert answer == {"ok": True, "count": 4, "quantity": 4, "message": f"{p['product_name']}: 4 in your cart."}
    answer = post(client, "/app/cart", {"product_id": pid, "action": "remove", "quantity": 0}, script=True).get_json()
    assert (answer["quantity"], answer["count"]) == (0, 0)
    assert 'data-qty="0"' in control(page(client, "/app/shop"), pid)


def test_a_cards_plus_stops_at_what_the_store_has(client, conn):
    low = one(conn, """SELECT product_id, quantity FROM Store_Stock WHERE store_id = 1 AND quantity BETWEEN 2 AND 19
                       ORDER BY product_id LIMIT 1""")
    post(client, "/app/cart", {"product_id": low["product_id"], "action": "set", "quantity": low["quantity"]})
    html = control(page(client, "/app/shop"), low["product_id"])
    assert f'data-most="{low["quantity"]}"' in html and re.search(r'data-step="more"[^>]*disabled>', html)


def test_product_page_asks_how_many_with_minus_and_plus(client, conn):
    pid = in_stock_products(conn, 1, count=1)[0]["product_id"]
    form = re.search(r'<form class="add-big".*?</form>', page(client, f"/app/shop/{pid}"), re.S).group(0)
    most = min(20, stock(conn, 1, pid))
    assert "<select" not in form
    assert f'type="number" inputmode="numeric" min="1" max="{most}" value="1" required>' in form
    assert re.search(r'data-pick="less"[^>]*disabled>', form) and 'data-pick="more"' in form


@pytest.mark.parametrize("sent", [None, "wrong"])
def test_forms_without_the_secret_are_refused(client, conn, sent):
    pid = in_stock_products(conn, 1, count=1)[0]["product_id"]
    page(client, "/app/")
    data = {"product_id": pid, "quantity": 1} | ({"csrf_token": sent} if sent else {})
    response = client.post("/app/cart", data=data)
    assert response.status_code == 400 and "came from another site" in text(response.get_data(as_text=True))
    assert "Your cart is empty." in text(page(client, "/app/cart"))
    response = client.post("/app/sign-in", data={"email": LIU, "password": PASSWORD})
    assert response.status_code == 400 and log_in(client).status_code == 302


def test_a_form_from_a_browser_without_a_secret_is_refused(client):
    # A browser that never opened a form has no secret in its session: an empty one doesn't match it.
    response = client.post("/app/sign-in", data={"email": LIU, "password": PASSWORD, "csrf_token": ""})
    assert response.status_code == 400
    with client.session_transaction() as session:
        assert "customer_id" not in session


def test_choosing_a_store_changes_the_stock_shown(client, conn):
    html = page(client, "/app/")
    assert "Your store: Asia University" in text(html)               # a guest starts at the first store
    assert choose_store(client, 4).headers["Location"] == "/app/"
    html = page(client, "/app/shop/1")
    assert "Your store: Taichung Station" in text(html)              # the header names it on every screen
    expected = stock(conn, 4, 1)
    assert re.search(rf"Taichung Station: .*?{expected} in stock", text(html))
    assert post(client, "/app/stores", {"store_id": 99}).status_code == 400


# ---------------------------------------------------------------- the shop, against the database

def shop_names(html):
    return [text(n) for n in re.findall(r'<span class="product-name">(.*?)</span>', html, re.S)]


def test_shop_lists_every_product_most_popular_first(client, conn):
    sold = Counter()
    for r in rows(conn, """SELECT si.product_id, si.quantity FROM Sale s JOIN Sale_Item si ON si.sale_id = s.sale_id
                           WHERE s.store_id = 1 AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'"""):
        sold[r["product_id"]] += r["quantity"]
    products = rows(conn, "SELECT product_id, product_name FROM Product")
    expected = [p["product_name"] for p in sorted(products, key=lambda p: (-sold[p["product_id"]], p["product_name"]))]
    html = page(client, "/app/shop")
    assert shop_names(html) == expected
    assert f"{len(products)} products" in text(html)


@pytest.mark.parametrize("query, where, chips", [
    ("category=4", "p.category_id = 4", []),
    ("price=up-to-30", "p.unit_price <= 30", ["NT$30 or less"]),
    ("price=30-to-50", "p.unit_price > 30 AND p.unit_price <= 50", ["NT$31 to 50"]),
    ("price=over-100", "p.unit_price > 100", ["Over NT$100"]),
    ("in_stock=1", "ss.quantity > 0", ["In stock"]),
    ("min=20&max=40", "p.unit_price BETWEEN 20 AND 40", ["NT$20 to 40"]),
    ("min=40&max=20", "p.unit_price BETWEEN 20 AND 40", ["NT$20 to 40"]),      # the wrong way round
    ("min=100", "p.unit_price >= 100", ["NT$100 and up"]),
    ("max=25", "p.unit_price <= 25", ["Up to NT$25"]),
    ("price=up-to-30&min=50", "p.unit_price >= 50", ["NT$50 and up"]),        # typed in wins
    ("q=tea", "p.product_name LIKE '%tea%'", []),
    ("q=tea&price=30-to-50&in_stock=1",
     "p.product_name LIKE '%tea%' AND p.unit_price > 30 AND p.unit_price <= 50 AND ss.quantity > 0",
     ["In stock", "NT$31 to 50"]),
])
def test_shop_filters(client, conn, query, where, chips):
    expected = {r["product_name"] for r in rows(conn, f"""SELECT p.product_name FROM Product p
                LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1 WHERE {where}""")}
    html = page(client, "/app/shop?" + query)
    assert set(shop_names(html)) == expected and len(shop_names(html)) == len(expected)
    # Each filter in use is a chip that takes it away; a category or a search is not a filter.
    shown = [re.sub(r"<[^>]+>|, remove this filter", "", c).strip()
             for c in re.findall(r'<a class="chip" [^>]*>(.*?)</a>', html, re.S)]
    assert shown == chips
    assert ("Clear filters" in text(html)) == bool(chips)


def test_shop_filter_chips_take_one_filter_away(client):
    html = page(client, "/app/shop?category=3&in_stock=1&min=20&max=40&sort=price")
    links = dict((re.sub(r"<[^>]+>|, remove this filter", "", label).strip(), href.replace("&amp;", "&"))
                 for href, label in re.findall(r'<a class="chip" href="([^"]+)"[^>]*>(.*?)</a>', html, re.S))
    assert links == {"In stock": "/app/shop?category=3&min=20&max=40&sort=price",
                     "NT$20 to 40": "/app/shop?category=3&in_stock=1&sort=price"}
    clear = re.search(r'<a class="chips-clear" href="([^"]+)"', html).group(1).replace("&amp;", "&")
    assert clear == "/app/shop?category=3&sort=price"   # keeps the category and the sort
    assert 'name="min" value="20"' in html and 'name="max" value="40"' in html
    assert not re.search(r'name="price" value="[^"]*" checked', html)   # no range picked: one is typed in


@pytest.mark.parametrize("sort, key", [("price", lambda p: (p["unit_price"], p["product_name"])),
                                       ("price_desc", lambda p: (-p["unit_price"], p["product_name"])),
                                       ("name", lambda p: p["product_name"])])
def test_shop_sorts(client, conn, sort, key):
    expected = [p["product_name"] for p in sorted(rows(conn, "SELECT product_name, unit_price FROM Product"), key=key)]
    assert shop_names(page(client, "/app/shop?sort=" + sort)) == expected


@pytest.mark.parametrize("q", ["%", "_", "\\", "100%", "zzz"])
def test_shop_search_wildcards_are_plain_characters(client, q):
    html = page(client, "/app/shop?q=" + q.replace("%", "%25"))
    assert shop_names(html) == []                     # no product name has these characters
    assert "Nothing matches" in text(html)


def test_shop_search_sql_escapes_the_wildcards(client, conn):
    assert "LIKE '%100\\\\%\\\\_x%'" in cq.products(conn, 1, TODAY, q="100%_x")["sql"]  # the backslash doubled inside quotes
    assert shop_names(page(client, "/app/shop?q=100%25_x")) == []


def test_a_search_with_nothing_in_its_category_shows_the_other_categories(client, conn):
    water = {r["product_name"] for r in rows(conn, "SELECT product_name FROM Product WHERE product_name LIKE '%water%'")}
    assert water and not rows(conn, "SELECT 1 FROM Product WHERE category_id = 3 AND product_name LIKE '%water%'")
    html = page(client, "/app/shop?q=water&category=3")                    # Snacks: no water there
    assert "No results for “water” in Snacks Sort by" in text(html)
    assert "Showing 2 matches from other categories." in text(html) and len(water) == 2
    assert set(shop_names(html)) == water and len(shop_names(html)) == len(water)
    # The filters still count: in stock and over NT$30 leaves the sparkling water only.
    html = page(client, "/app/shop?q=water&category=3&min=30")
    assert set(shop_names(html)) == {r["product_name"] for r in rows(
        conn, "SELECT product_name FROM Product WHERE product_name LIKE '%water%' AND unit_price >= 30")}
    # Found in its own category: only that category. Found nowhere: nothing else either.
    html = page(client, "/app/shop?q=water&category=1")
    assert set(shop_names(html)) == water and "other categories" not in text(html)
    html = page(client, "/app/shop?q=zzz&category=3")
    assert shop_names(html) == [] and "Nothing matches “zzz”" in text(html) and "other categories" not in text(html)


def test_shop_odd_addresses(client):
    assert client.get("/app/shop?category=99").status_code == 404
    assert len(shop_names(page(client, "/app/shop?category=abc&price=7&sort=nope"))) == 60  # ignored
    assert len(shop_names(page(client, "/app/shop?price=30&min=abc&max=-5"))) == 60  # ignored too
    html = page(client, "/app/shop?q=" + "a" * 500)
    assert re.search(r'<input[^>]*name="q"[^>]*value="(a*)"', html).group(1) == "a" * 100
    assert shop_names(html) == []                                       # and the search uses those 100


def test_product_page_shows_the_stock_at_every_store(client, conn):
    p = one(conn, "SELECT product_id, product_name, unit_price FROM Product WHERE product_name = 'Disposable Razor'")
    html = page(client, f"/app/shop/{p['product_id']}")
    expected = rows(conn, """SELECT st.store_name, ss.quantity, ss.reorder_level FROM Store st
                             LEFT JOIN Store_Stock ss ON ss.store_id = st.store_id AND ss.product_id = %s
                             ORDER BY st.store_id""", (p["product_id"],))
    shown = [text(li) for li in re.findall(r'<li class="list-row">(.*?)</li>', section(html, "stock-title"), re.S)]
    assert len(shown) == len(expected)
    for line, r in zip(shown, expected, strict=True):
        words = customer.stock_status(r["quantity"], r["reorder_level"])[1]
        assert line.startswith(r["store_name"].removeprefix("QuickMart ")) and words in line
    # The sample data has this razor out of stock at Fengjia and low at Wufeng Center.
    assert any(line.startswith("Fengjia") and "Out of stock" in line for line in shown)
    assert any(line.startswith("Wufeng Center") and "Only 1 left" in line for line in shown)
    assert f"NT${p['unit_price']:.0f}" in text(html) and f"Members {format_money(member_price(p['unit_price']))}" in text(html)


def test_a_member_sees_member_prices(client, conn):
    log_in(client)
    p = one(conn, "SELECT product_id, unit_price FROM Product WHERE product_id = 1")
    price = re.search(r'<p class="price price-large">(.*?)</p>', page(client, "/app/shop/1"), re.S).group(1)
    assert text(price) == f"{format_money(member_price(p['unit_price']))} Shelf price {format_money(p['unit_price'])}"


def test_product_that_does_not_exist(client):
    response = client.get("/app/shop/99999")
    assert response.status_code == 404
    assert "There's no product 99999 in the shop." in text(response.get_data(as_text=True))


# ---------------------------------------------------------------- accounts

def test_sign_up_makes_an_account_and_logs_in(client, conn, reset_db):
    response = post(client, "/app/sign-up", {"name": "  Lin   Mei-Ling ", "email": " Lin.MeiLing@Example.com ",
                                             "password": "a good password", "next": "/app/cart"})
    assert response.status_code == 302 and response.headers["Location"] == "/app/cart"
    account = one(conn, "SELECT * FROM Customer WHERE email = 'lin.meiling@example.com'")
    assert account["name"] == "Lin Mei-Ling" and account["member_id"] is None
    assert account["password_hash"].startswith("scrypt:") and "a good password" not in account["password_hash"]
    assert check_password_hash(account["password_hash"], "a good password")
    html = page(client, "/app/cart")
    assert "Welcome to QuickMart, Lin Mei-Ling." in text(html)
    assert "scrypt:" not in html
    # Logging out and in again works with the new password.
    post(client, "/app/sign-out")
    assert log_in(client, "lin.meiling@example.com", "a good password").status_code == 302


@pytest.mark.parametrize("name, email, password, field, message, status", [
    ("", "new@example.com", "long enough", "name", "Enter your name.", 400),
    ("x" * 61, "new@example.com", "long enough", "name", "Use at most 60 characters for your name.", 400),
    ("New Person", "", "long enough", "email", "Enter your email address.", 400),
    ("New Person", "not-an-email", "long enough", "email", "Enter an email address like name@example.com.", 400),
    ("New Person", "new@example", "long enough", "email", "Enter an email address like name@example.com.", 400),
    ("New Person", "new@example.com", "short", "password", "Use at least 8 characters for your password.", 400),
    ("New Person", "LIU.PEIYU@example.com", "long enough", "email", "There's already an account with this email.", 409),
])
def test_sign_up_rules(client, conn, name, email, password, field, message, status):
    before = one(conn, "SELECT COUNT(*) AS n FROM Customer")["n"]
    response = post(client, "/app/sign-up", {"name": name, "email": email, "password": password})
    html = response.get_data(as_text=True)
    assert response.status_code == status
    assert message in text(html)
    assert f'aria-invalid="true" aria-describedby="{field}-error"' in html
    assert one(conn, "SELECT COUNT(*) AS n FROM Customer")["n"] == before
    assert client.get("/app/orders").status_code == 302          # still not logged in


def test_every_sample_customer_has_an_account(conn):
    accounts = rows(conn, "SELECT c.customer_id, c.email, c.password_hash, c.member_id, m.name AS member_name, c.name "
                          "FROM Customer c LEFT JOIN Member m ON m.member_id = c.member_id ORDER BY c.customer_id")
    members = one(conn, "SELECT COUNT(*) AS n FROM Member")["n"]
    assert len(accounts) == members + 5                          # every member, and five without a card
    assert sum(a["member_id"] is None for a in accounts) == 5
    assert all(a["member_name"] in (None, a["name"]) for a in accounts)
    assert all(re.fullmatch(r"[a-z]+\.[a-z]+2?@example\.com", a["email"]) for a in accounts)
    hashes = [a["password_hash"] for a in accounts]
    assert len(set(hashes)) == len(hashes)                       # each has its own salt
    assert all(h.startswith("scrypt:32768:8:1$") for h in hashes)
    for a in (accounts[0], accounts[86], accounts[-1]):          # checking all 105 would take a while
        assert check_password_hash(a["password_hash"], PASSWORD)


@pytest.mark.parametrize("email", [LIU, "Liu.PeiYu@Example.com", f"  {LIU} "])
def test_log_in(client, email):
    response = log_in(client, email)
    assert response.status_code == 302 and response.headers["Location"] == "/app/"
    html = page(client, "/app/")
    assert f"Hi, {NAME}" in text(html) and f"Welcome back, {NAME}." in text(html)


@pytest.mark.parametrize("email, password", [(LIU, "wrong password"), ("nobody@example.com", PASSWORD),
                                             (LIU, ""), ("", PASSWORD)])
def test_log_in_refuses_a_wrong_email_or_password(client, email, password):
    response = log_in(client, email, password)
    html = response.get_data(as_text=True)
    assert response.status_code == 400
    assert ("Enter your email and your password." if not email or not password else
            "That email and password don't match an account.") in text(html)
    assert 'aria-invalid="true" aria-describedby="sign-in-error"' in html
    assert client.get("/app/orders").status_code == 302


@pytest.mark.parametrize("target, expected", [
    ("/app/receipts", "/app/receipts"),
    ("/app/shop?q=tea", "/app/shop?q=tea"),
    ("/app", "/app"),
    ("https://example.com/app/", "/app/"),
    ("//example.com/app/", "/app/"),
    ("/\\example.com", "/app/"),
    ("/app\\..\\..\\example.com", "/app/"),
    ("javascript:alert(1)", "/app/"),
    ("/application", "/app/"),
    ("/checkout", "/app/"),
    ("/app/\r\nSet-Cookie: x=1", "/app/"),
])
def test_log_in_only_goes_back_to_this_app(client, target, expected):
    assert log_in(client, next=target).headers["Location"] == expected


def test_logged_in_customer_skips_log_in_and_sign_up(client):
    log_in(client)
    assert client.get("/app/sign-in").headers["Location"] == "/app/"
    assert client.get("/app/sign-up?next=/app/orders").headers["Location"] == "/app/orders"


def test_log_out(client, conn):
    log_in(client)
    add(client, in_stock_products(conn, 1, count=1)[0]["product_id"])
    assert client.get("/app/sign-out").status_code == 405     # only a button (POST) logs out
    response = post(client, "/app/sign-out")
    assert response.headers["Location"] == "/app/"
    html = page(client, "/app/")
    assert "You're logged out." in text(html) and "Log in" in text(html)
    assert client.get("/app/orders").status_code == 302
    assert "Your cart is empty." in text(page(client, "/app/cart"))


def test_an_account_that_no_longer_exists_is_logged_out(client):
    with client.session_transaction() as session:
        session["customer_id"] = 99999
    assert "Order ahead from QuickMart" in text(page(client, "/app/"))
    with client.session_transaction() as session:
        assert "customer_id" not in session


def test_session_cookie(client):
    cookie = log_in(client).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    page(client, "/app/")                                        # the welcome message is used up here
    # Nothing changed: no cookie is sent back. (A page that updates itself every few seconds
    # would otherwise send back the session as it was, undoing a change made in between.)
    assert "Set-Cookie" not in client.get("/app/").headers


def test_sign_in_screen_lists_demo_accounts(client, conn):
    html = page(client, "/app/sign-in")
    demo = section(html, "demo-title")
    busiest = rows(conn, """SELECT c.name, c.email, COUNT(*) AS n FROM Customer c JOIN Sale s ON s.member_id = c.member_id
                            GROUP BY c.customer_id ORDER BY n DESC, c.customer_id LIMIT 2""")
    lines = [text(li) for li in re.findall(r'<li class="list-row">(.*?)</li>', demo, re.S)]
    assert lines[:2] == [f"{r['name']} {r['email']} Member, {r['n']} purchases Fill in {r['name']}" for r in busiest]
    assert lines[2] == "Kao Ting-Yu kao.tingyu@example.com No member card yet Fill in Kao Ting-Yu"
    assert f"the password {PASSWORD}" in text(demo)


# ---------------------------------------------------------------- ordering

def test_a_member_orders_for_pickup(client, conn, reset_db):
    log_in(client)
    choose_store(client, 1)
    first, second = in_stock_products(conn, 1)
    before = {p["product_id"]: p["quantity"] for p in (first, second)}
    add(client, first["product_id"], 2)
    add(client, second["product_id"])
    response = order(client)
    assert response.status_code == 302
    order_id = int(re.fullmatch(r"/app/orders/(\d+)", response.headers["Location"]).group(1))

    saved = one(conn, "SELECT * FROM Online_Order WHERE order_id = %s", (order_id,))
    assert (saved["customer_id"], saved["store_id"], saved["fulfilment"], saved["status"]) == (MEMBER, 1, "Pickup", "Placed")
    assert saved["delivery_address"] is None and saved["delivery_fee"] == 0 and saved["payment_method"] == "LINE Pay"
    assert saved["placed_at"].date() == TODAY
    items = {r["product_id"]: r for r in rows(conn, "SELECT * FROM Online_Order_Item WHERE order_id = %s", (order_id,))}
    assert {pid: (r["quantity"], r["unit_price"]) for pid, r in items.items()} == {
        first["product_id"]: (2, member_price(first["unit_price"])),
        second["product_id"]: (1, member_price(second["unit_price"]))}
    # The items are off the shelf, so nobody else can order them.
    assert stock(conn, 1, first["product_id"]) == before[first["product_id"]] - 2
    assert stock(conn, 1, second["product_id"]) == before[second["product_id"]] - 1

    html = page(client, response.headers["Location"])
    paid = member_price(first["unit_price"]) * 2 + member_price(second["unit_price"])
    shelf = first["unit_price"] * 2 + second["unit_price"]
    assert f"Order {order_id} is placed." in text(html)
    assert f"Total, 3 items {format_money(paid)}" in text(html)
    assert f"Member prices saved you {format_money(shelf - paid)}" in text(html)
    assert "Order placed: the store is packing it" in text(html) and "Cancel order" in text(html)
    assert "Your cart is empty." in text(page(client, "/app/cart"))


def test_a_customer_without_a_card_pays_shelf_prices_and_the_delivery_fee(client, conn, reset_db):
    log_in(client, KAO)
    product = in_stock_products(conn, 1, count=1)[0]
    add(client, product["product_id"], 2)
    html = page(client, "/app/checkout")
    sums = dict((how, text(dl)) for how, dl in re.findall(r'<dl class="sums" data-sums-for="(\w+)".*?>(.*?)</dl>', html, re.S))
    items = product["unit_price"] * 2
    assert sums["Pickup"].endswith(f"Pickup Free Total {format_money(items)}")
    assert sums["Delivery"].endswith(f"Delivery NT$60 Total {format_money(items + 60)}")
    response = order(client, "Delivery", "  No. 1,   Taiwan Blvd., Taichung ", "Cash")
    order_id = int(response.headers["Location"].rsplit("/", 1)[1])
    saved = one(conn, "SELECT * FROM Online_Order WHERE order_id = %s", (order_id,))
    assert saved["delivery_address"] == "No. 1, Taiwan Blvd., Taichung" and saved["delivery_fee"] == 60
    assert one(conn, "SELECT unit_price FROM Online_Order_Item WHERE order_id = %s", (order_id,))["unit_price"] == product["unit_price"]
    html = page(client, f"/app/orders/{order_id}")
    assert f"Delivery NT$60 Total, 2 items {format_money(items + 60)}" in text(html)
    assert "Payment Cash, on delivery" in text(html)


def test_members_get_free_delivery(client, conn, reset_db):
    log_in(client)
    add(client, in_stock_products(conn, 1, count=1)[0]["product_id"])
    order_id = int(order(client, "Delivery", "No. 2, Taiwan Blvd., Taichung").headers["Location"].rsplit("/", 1)[1])
    assert one(conn, "SELECT delivery_fee FROM Online_Order WHERE order_id = %s", (order_id,))["delivery_fee"] == 0


@pytest.mark.parametrize("form, field, message", [
    ({"fulfilment": "Delivery", "address": "  "}, "address", "Enter the address to deliver to."),
    ({"fulfilment": "Delivery", "address": "x" * 201}, "address", "Use at most 200 characters for the address."),
    ({"fulfilment": "Drone"}, "fulfilment", "Choose pickup or delivery."),
    ({"payment": "Bitcoin"}, "payment", "Choose how you'll pay."),
])
def test_checkout_form_rules(client, conn, form, field, message):
    log_in(client)
    add(client, in_stock_products(conn, 1, count=1)[0]["product_id"])
    before = one(conn, "SELECT COUNT(*) AS n FROM Online_Order")["n"]
    response = post(client, "/app/checkout", {"fulfilment": "Pickup", "address": "", "payment": "LINE Pay", **form})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and message in text(html)
    if field == "address":
        assert 'aria-invalid="true" aria-describedby="address-error"' in html
    assert one(conn, "SELECT COUNT(*) AS n FROM Online_Order")["n"] == before
    assert 'class="cart-line"' in page(client, "/app/cart")      # the cart is still there


def test_an_order_for_more_than_the_store_has_is_refused(client, conn, reset_db):
    product = in_stock_products(conn, 1, count=1)[0]
    with conn.cursor() as cur:
        cur.execute("UPDATE Store_Stock SET quantity = 1 WHERE store_id = 1 AND product_id = %s", (product["product_id"],))
    conn.commit()
    log_in(client)
    add(client, product["product_id"], 2)
    assert "Only 1 left" in text(page(client, "/app/cart"))
    before = one(conn, "SELECT COUNT(*) AS n FROM Online_Order")["n"]
    response = order(client)
    html = response.get_data(as_text=True)
    assert response.status_code == 409
    assert "QuickMart Asia University doesn't have enough of everything in your cart." in text(html)
    assert f"{product['product_name']}: you want 2, 1 left." in text(html)
    assert one(conn, "SELECT COUNT(*) AS n FROM Online_Order")["n"] == before
    assert stock(conn, 1, product["product_id"]) == 1


def test_checkout_with_an_empty_cart_goes_back_to_the_cart(client):
    log_in(client)
    response = client.get("/app/checkout")
    assert response.headers["Location"] == "/app/cart"
    assert "Your cart is empty. Add something from the shop first." in text(page(client, "/app/cart"))


def test_orders_show_a_members_purchases_at_the_counter(client, conn, reset_db):
    log_in(client)                                    # Liu Pei-Yu: a member, no app orders, many purchases in store
    assert not rows(conn, "SELECT 1 FROM Online_Order WHERE customer_id = %s", (MEMBER,))
    every = receipt_ids(page(client, "/app/receipts"))
    html = page(client, "/app/orders")
    assert "No orders yet" not in text(html)
    assert receipt_ids(section(html, "counter-title")) == every[:5]
    assert f"In-store purchases See all {len(every)}" in text(html)

    # An app order, once handed over, is a sale on the card too: it is under Past orders, not here.
    order_id = place_order(client.application.test_client(), conn, LIU, 1)
    staff = client.application.test_client()
    clerk = one(conn, "SELECT employee_id FROM Employee WHERE store_id = 1 ORDER BY employee_id LIMIT 1")["employee_id"]
    post(staff, f"/online-orders/{order_id}/ready")
    post(staff, f"/online-orders/{order_id}/hand-over", data={"employee_id": clerk})
    sale_id = one(conn, "SELECT sale_id FROM Online_Order WHERE order_id = %s", (order_id,))["sale_id"]
    receipts = receipt_ids(page(client, "/app/receipts"))
    assert sale_id in receipts and len(receipts) == len(every) + 1
    # The sale's time is the real clock time on the pinned day, so it isn't always the newest:
    # the count shows it is left out wherever it falls.
    html = page(client, "/app/orders")
    assert f'href="/app/orders/{order_id}"' in section(html, "done-title")
    assert sale_id not in receipt_ids(section(html, "counter-title"))
    assert f"See all {len(every)}" in text(html)


def test_orders_without_a_member_card_have_no_counter_purchases(client):
    log_in(client, KAO)                               # no member card: purchases at the counter aren't hers
    html = page(client, "/app/orders")
    assert 'id="counter-title"' not in html and "No orders yet." in text(html)


def test_customers_see_only_their_own_orders(client, conn, reset_db):
    theirs = place_order(client.application.test_client(), conn, LIU, 1)   # someone else's open order
    log_in(client, SHIH)
    html = page(client, "/app/orders")
    assert re.findall(r'href="/app/orders/(\d+)"', html) == ["3"]
    assert "Order 3" in text(section(html, "open-title"))
    for order_id in (1, 2, 4, theirs, 999):                    # someone else's, or no such order
        response = client.get(f"/app/orders/{order_id}")
        assert response.status_code == 404 and f"You have no order {order_id}." in text(response.get_data(as_text=True))
        assert post(client, f"/app/orders/{order_id}/cancel").status_code == 404
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = %s", (theirs,))["status"] == "Placed"


def test_order_page_matches_the_database(client, conn):
    log_in(client, CHIU)
    html = page(client, "/app/orders/4")
    head = one(conn, "SELECT * FROM Online_Order WHERE order_id = 4")
    items = rows(conn, """SELECT p.product_name, oi.quantity, oi.unit_price, p.unit_price AS shelf
                          FROM Online_Order_Item oi JOIN Product p ON p.product_id = oi.product_id
                          WHERE oi.order_id = 4 ORDER BY p.product_name""")
    paid = sum(i["quantity"] * i["unit_price"] for i in items)
    lines = " ".join(f"{i['product_name']} {i['quantity']} × {format_money(i['unit_price'])} "
                     f"{format_money(i['quantity'] * i['unit_price'])}" for i in items)
    paper = text(re.search(r'<article class="paper".*?</article>', html, re.S).group(0))
    assert paper.startswith(f"What you ordered Products in order 4 Product Quantity and price Amount {lines} "
                            f"Delivery Free Total, 4 items {format_money(paid + head['delivery_fee'])}")
    assert f"Deliver to {head['delivery_address']}" in paper and "Payment LINE Pay" in paper
    assert f"Member prices saved you {format_money(sum(i['quantity'] * i['shelf'] for i in items) - paid)}" in paper


def test_a_customer_cancels_an_order_before_it_is_packed(client, conn, reset_db):
    items = rows(conn, "SELECT product_id, quantity FROM Online_Order_Item WHERE order_id = 3")
    before = {i["product_id"]: stock(conn, 1, i["product_id"]) for i in items}
    log_in(client, SHIH)
    assert post(client, "/app/orders/3/cancel").headers["Location"] == "/app/orders/3"
    saved = one(conn, "SELECT status, cancelled_at FROM Online_Order WHERE order_id = 3")
    assert saved["status"] == "Cancelled" and saved["cancelled_at"].date() == TODAY
    for i in items:                                            # back on the shelf
        assert stock(conn, 1, i["product_id"]) == before[i["product_id"]] + i["quantity"]
    html = page(client, "/app/orders/3")
    assert "Order 3 is cancelled." in text(html) and "Its items went back on the shelf" in text(html)
    assert "Cancel order" not in text(html)
    post(client, "/app/orders/3/cancel")                       # again: nothing changes
    assert "Order 3 is already cancelled." in text(page(client, "/app/orders/3"))
    assert stock(conn, 1, items[0]["product_id"]) == before[items[0]["product_id"]] + items[0]["quantity"]


def test_a_customer_cannot_cancel_a_packed_order(client, conn, reset_db):
    post(client.application.test_client(), "/online-orders/3/ready")    # the store packs it
    log_in(client, SHIH)
    post(client, "/app/orders/3/cancel")
    assert "The store has already packed order 3" in text(page(client, "/app/orders/3"))
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = 3")["status"] == "Ready"
    log_in(client, CHIU)                                       # nor one that is already handed over
    post(client, "/app/orders/4/cancel")
    assert "Order 4 has already been handed over." in text(page(client, "/app/orders/4"))
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = 4")["status"] == "Completed"


# ---------------------------------------------------------------- the staff side of an order

def board_columns(html):
    """{column: [order ids]} on the Online orders page."""
    return {key: [int(i) for i in re.findall(r'<article class="order-card[^"]*" id="order-(\d+)"', body)]
            for key, body in re.findall(r'<section class="board-col board-(\w+)".*?>(.*?)</section>', html, re.S)}


def test_online_orders_board(client):
    # Orders 4, 5 and 2 were handed over today (30 Nov) at 12:48, 12:46 and 12:45: the latest first.
    assert board_columns(page(client, "/online-orders")) == {"new": [3], "ready": [], "done": [4, 5, 2]}
    assert board_columns(page(client, "/online-orders?store_id=4")) == {"new": [], "ready": [], "done": [2]}
    html = page(client, "/online-orders")
    assert "Hung Yu-Ting Member QM000085" in text(html)
    assert "To No. 100, Wenhua Rd., Xitun Dist., Taichung" in text(html)
    assert client.get("/online-orders?store_id=99").status_code == 404


def test_staff_mark_ready_then_hand_over_makes_a_sale(client, conn, reset_db):
    order_id = place_order(client, conn, CHIU, 3, "Delivery", "No. 100, Wenhua Rd., Xitun Dist., Taichung")
    card_before = int(re.search(r'class="mcard-points-value">(\d+)<', page(client, "/app/")).group(1))
    items = rows(conn, "SELECT product_id, quantity, unit_price FROM Online_Order_Item WHERE order_id = %s "
                       "ORDER BY product_id", (order_id,))
    shelf_before = {i["product_id"]: stock(conn, 3, i["product_id"]) for i in items}

    staff = client.application.test_client()
    assert post(staff, f"/online-orders/{order_id}/ready", data={"store_id": ""}).headers["Location"] \
        == f"/online-orders#order-{order_id}"
    saved = one(conn, "SELECT status, ready_at FROM Online_Order WHERE order_id = %s", (order_id,))
    assert saved["status"] == "Ready" and saved["ready_at"].date() == TODAY
    html = page(staff, "/online-orders")
    assert f"Order {order_id} is ready." in text(html) and board_columns(html)["ready"] == [order_id]
    html = page(client, f"/app/orders/{order_id}")
    assert "On its way to you" in text(html)
    # Each step that gets done has a key, so live.js marks it as new and it animates.
    assert re.findall(r'data-announce-key="(step-\w+)"', html) == ["step-packed"]

    elsewhere = one(conn, "SELECT employee_id FROM Employee WHERE store_id <> 3 ORDER BY employee_id LIMIT 1")["employee_id"]
    post(staff, f"/online-orders/{order_id}/hand-over", data={"employee_id": elsewhere})
    assert "Choose who is handing the order over" in text(page(staff, "/online-orders"))
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = %s", (order_id,))["status"] == "Ready"

    clerk = one(conn, "SELECT employee_id, name FROM Employee WHERE store_id = 3 ORDER BY employee_id LIMIT 1")
    post(staff, f"/online-orders/{order_id}/hand-over", data={"employee_id": clerk["employee_id"], "store_id": "3"})
    saved = one(conn, "SELECT status, sale_id FROM Online_Order WHERE order_id = %s", (order_id,))
    sale = one(conn, "SELECT * FROM Sale WHERE sale_id = %s", (saved["sale_id"],))
    assert saved["status"] == "Completed"
    assert (sale["store_id"], sale["employee_id"], sale["member_id"], sale["payment_method"]) == (3, clerk["employee_id"], 17, "LINE Pay")
    assert sale["sale_time"].date() == TODAY
    sold = rows(conn, "SELECT product_id, quantity, unit_price FROM Sale_Item WHERE sale_id = %s ORDER BY product_id", (sale["sale_id"],))
    assert sold == items                                       # at the prices the customer paid
    for i in items:                                            # taken off the shelf once, when ordered
        assert stock(conn, 3, i["product_id"]) == shelf_before[i["product_id"]]
    html = page(staff, "/online-orders?store_id=3")
    assert f"Order {order_id} is handed over by {clerk['name']}. It is now sale {sale['sale_id']}" in text(html)
    assert "It earns points on the customer's member card." in text(html)
    # Next to sample order 4 (handed over at 12:48): which is first depends on the clock when the tests run.
    assert sorted(board_columns(html)["done"]) == [4, order_id] and f"Sale {sale['sale_id']}" in text(html)

    total = sum(i["quantity"] * i["unit_price"] for i in items)
    assert int(re.search(r'class="mcard-points-value">(\d+)<', page(client, "/app/")).group(1)) == card_before + points(total)
    html = page(client, f"/app/orders/{order_id}")
    assert "Delivered" in text(html)
    assert re.findall(r'data-announce-key="(step-\w+)"', html) == ["step-packed", "step-completed"]
    count = sum(i["quantity"] for i in items)
    assert f"Total, {count} items {format_money(total)}" in text(page(client, f"/app/receipts/{sale['sale_id']}"))
    assert sale["sale_id"] in receipt_ids(page(client, "/app/receipts"))


def test_staff_order_actions_in_the_wrong_order_are_refused(client, conn, reset_db):
    clerk = one(conn, "SELECT employee_id FROM Employee WHERE store_id = 1 ORDER BY employee_id LIMIT 1")["employee_id"]
    sales_before = one(conn, "SELECT COUNT(*) AS n FROM Sale")["n"]
    post(client, "/online-orders/3/hand-over", data={"employee_id": clerk})
    assert "Order 3 isn't packed yet. Mark it ready first." in text(page(client, "/online-orders"))
    post(client, "/online-orders/3/ready")
    assert "Order 3 is ready." in text(page(client, "/online-orders"))
    post(client, "/online-orders/3/ready")
    assert "Order 3 is already ready." in text(page(client, "/online-orders"))
    store_4 = one(conn, "SELECT employee_id FROM Employee WHERE store_id = 4 ORDER BY employee_id LIMIT 1")["employee_id"]
    for action, form in (("ready", {}), ("hand-over", {"employee_id": store_4}), ("cancel", {})):
        post(client, f"/online-orders/2/{action}", data=form)
        assert "Order 2 has already been handed over." in text(page(client, "/online-orders")), action
    post(client, "/online-orders/1/ready")
    assert "Order 1 is already cancelled." in text(page(client, "/online-orders"))
    assert post(client, "/online-orders/999/ready").status_code == 404
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = 3")["status"] == "Ready"
    assert one(conn, "SELECT status, sale_id FROM Online_Order WHERE order_id = 2") == {"status": "Completed", "sale_id": 3295}
    assert one(conn, "SELECT COUNT(*) AS n FROM Sale")["n"] == sales_before   # no second sale for order 2


def test_staff_cancel_puts_the_items_back(client, conn, reset_db):
    post(client, "/online-orders/3/ready")                      # packed: now only the staff can cancel it
    items = rows(conn, "SELECT product_id, quantity FROM Online_Order_Item WHERE order_id = 3")
    before = {i["product_id"]: stock(conn, 1, i["product_id"]) for i in items}
    post(client, "/online-orders/3/cancel", data={"store_id": "1"})
    assert one(conn, "SELECT status FROM Online_Order WHERE order_id = 3")["status"] == "Cancelled"
    for i in items:
        assert stock(conn, 1, i["product_id"]) == before[i["product_id"]] + i["quantity"]
    html = page(client, "/online-orders?store_id=1")
    assert "Order 3 is cancelled. Its items are back in stock." in text(html)
    columns = board_columns(html)                              # next to sample order 5, handed over at 12:46
    assert (columns["new"], columns["ready"], sorted(columns["done"])) == ([], [], [3, 5])


def test_staff_pages_need_no_form_secret(client, conn, reset_db):
    # The staff pages are a separate, older part of the site, without accounts (see the README).
    assert post(client, "/online-orders/3/ready").status_code == 302


# ---------------------------------------------------------------- pages that update themselves

def test_live_requests_use_nothing_up(client, conn, reset_db):
    log_in(client, SHIH)
    post(client, "/app/orders/3/cancel")
    live = page(client, "/app/orders/3", headers={"X-Live": "1"})
    assert "Order 3 is cancelled." not in text(live)
    html = page(client, "/app/orders/3")                       # the next real visit still gets the message
    assert "Order 3 is cancelled." in text(html)

    order_id = place_order(client.application.test_client(), conn, LIU, 1)
    post(client, f"/online-orders/{order_id}/ready")
    live = page(client, "/online-orders", headers={"X-Live": "1"})
    assert f"Order {order_id} is ready." not in text(live)
    assert f"Order {order_id} is ready." in text(page(client, "/online-orders"))


def test_a_live_request_after_logging_out_stops(client):
    response = client.get("/app/orders", headers={"X-Live": "1"})
    assert response.status_code == 401                         # no redirect to log in, no message kept
    with client.session_transaction() as session:
        assert "_flashes" not in session


def test_live_parts_have_ids(client):
    log_in(client, CHIU)
    for path, ids in [("/app/orders", ["orders-live"]), ("/app/orders/4", ["order-live"]), ("/app/chat", ["messages"])]:
        assert re.findall(r'id="([\w-]+)"[^>]*\bdata-live\b', page(client, path)) == ids, path
    assert re.findall(r'id="([\w-]+)"[^>]*\bdata-live\b', page(client, "/online-orders")) == ["board"]
    assert re.findall(r'id="([\w-]+)"[^>]*\bdata-live\b', page(client, "/customer-service?customer_id=17")) == ["inbox", "thread"]


# ---------------------------------------------------------------- chat

def test_chat_both_ways(client, conn, reset_db):
    log_in(client, KAO)
    assert post(client, "/app/chat", {"body": "  Is the Fengjia store open on Sunday?  "}).headers["Location"] == "/app/chat"
    sent = one(conn, "SELECT * FROM Chat_Message WHERE customer_id = 101 ORDER BY message_id DESC LIMIT 1")
    assert sent["body"] == "Is the Fengjia store open on Sunday?" and sent["employee_id"] is None
    assert "Is the Fengjia store open on Sunday?" in text(page(client, "/app/chat"))

    staff = client.application.test_client()
    inbox = page(staff, "/customer-service")
    first = text(re.search(r'<a class="inbox-item.*?</a>', inbox, re.S).group(0))
    assert first.startswith("Kao Ting-Yu") and first.endswith("Waiting for a reply 2 new")
    thread = page(staff, "/customer-service?customer_id=101")
    assert one(conn, "SELECT COUNT(*) AS n FROM Chat_Message WHERE customer_id = 101 AND read_at IS NULL")["n"] == 0
    assert "Is the Fengjia store open on Sunday?" in text(thread)
    employee = one(conn, "SELECT employee_id, name, store_id FROM Employee WHERE store_id = 3 ORDER BY employee_id LIMIT 1")
    response = post(staff, "/customer-service/101", data={"employee_id": employee["employee_id"], "body": "Yes, 24 hours."})
    assert response.headers["Location"] == f"/customer-service?customer_id=101&as={employee['employee_id']}#reply"

    html = page(client, "/app/")
    assert re.search(r'<span class="count">1<span class="visually-hidden"> new reply</span>', html)
    html = page(client, "/app/chat")
    assert f"{employee['name']}, Fengjia Yes, 24 hours." in text(html)
    assert one(conn, "SELECT read_at FROM Chat_Message WHERE body = 'Yes, 24 hours.'")["read_at"] is not None
    assert 'class="count">' not in page(client, "/app/")       # read now
    assert "Seen" in text(re.search(r'<ol class="messages staff-view".*?</ol>', page(staff, "/customer-service?customer_id=101"), re.S).group(0))


def test_chat_from_the_page_script_answers_json(client, conn, reset_db):
    log_in(client, KAO)
    answer = post(client, "/app/chat", {"body": "Hello"}, script=True)
    assert answer.status_code == 200 and answer.get_json()["ok"] is True
    assert one(conn, "SELECT body FROM Chat_Message WHERE message_id = %s", (answer.get_json()["message_id"],))["body"] == "Hello"
    assert "Hello" in text(page(client, "/app/chat"))                 # there when the page reloads its messages
    for body, error in [("   ", "Write a message first."), ("x" * 1001, "Keep a message under 1,000 characters.")]:
        answer = post(client, "/app/chat", {"body": body}, script=True)
        assert answer.status_code == 400 and answer.get_json() == {"ok": False, "error": error}


def test_chat_errors_without_the_script(client):
    log_in(client, KAO)
    response = post(client, "/app/chat", {"body": " "})
    html = response.get_data(as_text=True)
    assert response.status_code == 400 and "Write a message first." in text(html)
    assert 'aria-invalid="true" aria-describedby="body-error"' in html


def test_ask_about_an_order_starts_the_message(client):
    log_in(client, CHIU)
    assert re.search(r'<textarea id="body"[^>]*>About order 4: </textarea>', page(client, "/app/chat?order=4"))


def test_staff_reply_rules(client, conn):
    before = one(conn, "SELECT COUNT(*) AS n FROM Chat_Message")["n"]
    response = post(client, "/customer-service/101", data={"employee_id": "abc", "body": "Hi there"})
    assert response.headers["Location"] == "/customer-service?customer_id=101&draft=Hi+there#reply"
    html = page(client, response.headers["Location"])
    assert "Choose who is replying." in text(html) and ">Hi there</textarea>" in html
    assert post(client, "/customer-service/9999", data={"employee_id": "1", "body": "Hi"}).status_code == 404
    assert one(conn, "SELECT COUNT(*) AS n FROM Chat_Message")["n"] == before
    assert client.get("/customer-service?customer_id=9999").status_code == 404


# ---------------------------------------------------------------- membership

def test_joining_makes_a_member_card(client, conn, reset_db):
    log_in(client, KAO)
    product = in_stock_products(conn, 1, count=1)[0]
    add(client, product["product_id"])
    assert "Members would pay" in text(page(client, "/app/cart"))
    response = post(client, "/app/membership", {"phone": "+886 912-345-678"})
    assert response.headers["Location"] == "/app/card"
    account = one(conn, "SELECT c.member_id, m.name, m.phone, m.joined_at FROM Customer c JOIN Member m ON m.member_id = c.member_id "
                        "WHERE c.customer_id = 101")
    assert (account["name"], account["phone"]) == ("Kao Ting-Yu", "0912345678") and account["joined_at"].date() == TODAY
    html = page(client, "/app/card")
    assert "Welcome! You're a QuickMart member now." in text(html)
    assert barcode.member_number(account["member_id"]) in html and "0 points" in text(html)
    assert 'class="mcard is-new"' in html                      # the new card slides in, only this time
    assert 'class="mcard"' in page(client, "/app/card")
    # Member prices and free delivery right away.
    sums = text(page(client, "/app/cart"))
    assert f"{format_money(member_price(product['unit_price']))} each, member price" in sums
    assert "Delivery Free" in sums
    assert post(client, "/app/membership", {"phone": "0912345679"}).status_code == 409   # already a member


@pytest.mark.parametrize("phone, message, status", [
    ("", "Enter your mobile number.", 400),
    ("12345", "Enter a Taiwan mobile number: 10 digits starting with 09", 400),
    ("0212345678", "Enter a Taiwan mobile number: 10 digits starting with 09", 400),
    ("0999-924-800", "This phone number is already on a member card.", 409),   # Liu Pei-Yu's
])
def test_joining_rules(client, conn, phone, message, status):
    log_in(client, KAO)
    response = post(client, "/app/membership", {"phone": phone})
    html = response.get_data(as_text=True)
    assert response.status_code == status and message in text(html)
    assert 'aria-invalid="true" aria-describedby="phone-error"' in html
    assert one(conn, "SELECT member_id FROM Customer WHERE customer_id = 101")["member_id"] is None


def test_a_guest_must_log_in_to_join(client):
    response = post(client, "/app/membership", {"phone": "0912345678"})
    assert response.headers["Location"] == "/app/sign-in?next=/app/membership"


@pytest.mark.parametrize("path", ["/app/card", "/app/receipts", "/app/receipts/3289", "/app/insights"])
def test_member_screens_send_others_to_join(client, path):
    log_in(client, KAO)
    response = client.get(path)
    assert response.headers["Location"] == "/app/membership"
    assert "The card, receipts and points are for members." in text(page(client, "/app/membership"))


@pytest.mark.parametrize("typed, stored", [("0999924800", "0999924800"), ("0999-924-800", "0999924800"),
                                           ("(0999) 924 800", "0999924800"), ("+886 999 924 800", "0999924800"),
                                           ("886999924800", "0999924800"), ("+886 0999 924 800", "0999924800"),
                                           ("999924800", "0999924800"), ("12345", "12345"), ("", "")])
def test_normalize_phone(typed, stored):
    assert actions.normalize_phone(typed) == stored


# ---------------------------------------------------------------- the member's screens, against the database

def test_home_card_and_picks(client, conn):
    log_in(client)
    html = page(client, "/app/")
    sales = my_sales(conn)
    assert re.search(r'class="mcard-points-value">(\d+)<', html).group(1) == str(sum(points(s["total"]) for s in sales.values()))
    # Picks: products the member hasn't bought, often bought with ones they have.
    mine = {item["product_id"] for s in sales.values() for item in s["items"]}
    names = {r["product_id"]: r["product_name"] for r in rows(conn, "SELECT product_id, product_name FROM Product")}
    baskets = defaultdict(set)
    for r in rows(conn, "SELECT sale_id, product_id FROM Sale_Item"):
        baskets[r["sale_id"]].add(r["product_id"])
    together = Counter()
    for basket in baskets.values():
        for a in basket & mine:
            for b in basket - mine:
                together[(a, b)] += 1
    best = {}
    for (a, b), n in together.items():
        if b not in best or (n, -a) > (best[b][1], -best[b][0]):
            best[b] = (a, n)
    expected = sorted(best, key=lambda b: (-best[b][1], names[b]))[:4]
    # Each pick is a product card that says what it goes with, and can go in the cart.
    shelf = section(html, "picks-title")
    picks = [tuple(map(unescape, found)) for found in re.findall(
        r'class="product-name">([^<]+)</span><span class="product-note">Goes with your ([^<]+)</span>', shelf)]
    assert picks == [(names[b], names[best[b][0]]) for b in expected]
    assert shelf.count('<li class="product"') == 4 and 'id="pick-p-' in shelf


def test_card_points_and_latest(client, conn):
    log_in(client)
    html = page(client, "/app/card")
    sales = my_sales(conn)
    by_month = defaultdict(int)
    for s in sales.values():
        by_month[s["time"].month] += points(s["total"])
    stats = dict((text(dt), text(dd)) for dt, dd in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", section(html, "points-title")))
    assert stats == {"November so far": str(by_month[11]), "October": str(by_month[10]),
                     "All your points": str(sum(by_month.values()))}
    newest = sorted(sales, key=lambda sid: (sales[sid]["time"], sid), reverse=True)[:5]
    assert receipt_ids(section(html, "recent-title")) == newest


def test_receipts_list_every_purchase_newest_first(client, conn):
    log_in(client)
    html = page(client, "/app/receipts")
    sales = my_sales(conn)
    assert receipt_ids(html) == sorted(sales, key=lambda sid: (sales[sid]["time"], sid), reverse=True)
    assert f"{len(sales)} purchases on your card" in text(html)
    for i, (month, label) in enumerate([(11, "November 2026"), (10, "October 2026")], start=1):
        month_sales = [s for s in sales.values() if s["time"].month == month]
        head = text(re.search(rf'<h2 id="month-{i}">.*?</p>', html, re.S).group(0))
        assert head == (f"{label} {format_money(sum(s['total'] for s in month_sales))}, "
                        f"{sum(points(s['total']) for s in month_sales)} points")
    first = re.search(r'<a class="row-link".*?</a>', html, re.S).group(0)
    assert text(first) == "Today, 20:33 Taichung Station NT$138 +2 points"


def test_one_receipt_matches_the_database(client, conn):
    log_in(client)
    html = page(client, "/app/receipts/3289")
    sale = one(conn, """SELECT s.sale_time, s.payment_method, st.store_name, st.address, st.city, e.name AS cashier
                        FROM Sale s JOIN Store st ON st.store_id = s.store_id JOIN Employee e ON e.employee_id = s.employee_id
                        WHERE s.sale_id = 3289 AND s.member_id = %s""", (MEMBER,))
    items = my_sales(conn)[3289]["items"]
    names = {r["product_id"]: r["product_name"] for r in rows(conn, "SELECT product_id, product_name FROM Product")}
    paper = text(re.search(r'<article class="paper.*?</article>', html, re.S).group(0))
    total = sum(i["quantity"] * i["unit_price"] for i in items)
    lines = " ".join(f"{names[i['product_id']]} {i['quantity']} × {format_money(i['unit_price'])} "
                     f"{format_money(i['quantity'] * i['unit_price'])}"
                     for i in sorted(items, key=lambda i: names[i["product_id"]]))
    assert paper == (f"{sale['store_name']} {sale['address']}, {sale['city']} Mon 30 Nov 2026, 20:33 "
                     f"What you bought Product Quantity and price Amount {lines} "
                     f"Total, {sum(i['quantity'] for i in items)} items {format_money(total)} "
                     f"Paid with {sale['payment_method']} Points earned +{points(total)} "
                     f"Cashier {sale['cashier']} Member card QM000087")
    assert "Pork Chop Rice 1 × NT$99 NT$99 Rice Ball Salmon 1 × NT$39 NT$39 Total, 2 items NT$138" in paper


def test_nobody_elses_receipt_is_shown(client, conn):
    log_in(client)
    other = one(conn, "SELECT MIN(sale_id) AS id FROM Sale WHERE member_id <> %s", (MEMBER,))["id"]
    walk_in = one(conn, "SELECT MIN(sale_id) AS id FROM Sale WHERE member_id IS NULL")["id"]
    missing = one(conn, "SELECT MAX(sale_id) + 1 AS id FROM Sale")["id"]
    for sale_id in (other, walk_in, missing):
        response = client.get(f"/app/receipts/{sale_id}")
        html = response.get_data(as_text=True)
        assert response.status_code == 404
        assert f"There's no receipt {sale_id} on your card." in text(html)
        assert "customer.css" in html and 'href="/app/receipts">See your receipts' in html
        assert "<article" not in html                          # nothing of the sale itself
    assert client.get("/app/receipts/abc").status_code == 404


def test_insights_match_the_database(client, conn):
    log_in(client)
    html = page(client, "/app/insights")
    sales = my_sales(conn)
    november = [s for s in sales.values() if s["time"].month == 11]
    figures = dict(re.findall(r"<dt>(\w+)</dt><dd>(.*?)</dd>", section(html, "month-title")))
    assert figures == {"Spent": format_money(sum(s["total"] for s in november)), "Visits": str(len(november)),
                       "Points": str(sum(points(s["total"]) for s in november))}
    october = [s for s in sales.values() if s["time"].month == 10]
    assert (f"October: {format_money(sum(s['total'] for s in october))} on {len(october)} visits, "
            f"{sum(points(s['total']) for s in october)} points.") in text(html)

    category = {r["product_id"]: r["category_name"] for r in rows(
        conn, "SELECT p.product_id, c.category_name FROM Product p JOIN Category c ON c.category_id = p.category_id")}
    spent = Counter()
    for s in november:
        for item in s["items"]:
            spent[category[item["product_id"]]] += item["quantity"] * item["unit_price"]
    bars = [text(li) for li in re.findall(r"<li>(.*?)</li>", section(html, "spending-title"), re.S)]
    assert bars == [f"{name} {format_money(amount)}" for name, amount in sorted(spent.items(), key=lambda kv: (-kv[1], kv[0]))]
    assert "1–30 November, by kind of product." in text(html)

    hours = Counter()
    for s in sales.values():
        h = s["time"].hour
        hours["Morning" if 6 <= h <= 9 else "Lunch" if 10 <= h <= 13 else "Afternoon" if 14 <= h <= 16
              else "Evening" if 17 <= h <= 20 else "Night"] += 1
    bars = [text(li) for li in re.findall(r"<li>(.*?)</li>", section(html, "times-title"), re.S)]
    assert bars == [f"Morning 06:00–10:00 {hours['Morning']} visits", f"Lunch 10:00–14:00 {hours['Lunch']} visits",
                    f"Afternoon 14:00–17:00 {hours['Afternoon']} visits", f"Evening 17:00–21:00 {hours['Evening']} visits",
                    f"Night 21:00–06:00 {hours['Night']} visits"]


def test_stores_list_the_members_visits(client, conn):
    log_in(client)
    html = page(client, "/app/stores")
    sales = my_sales(conn)
    visits = Counter(s["store_id"] for s in sales.values())
    stores = rows(conn, "SELECT store_id, store_name FROM Store ORDER BY store_id")
    items = [text(li) for li in re.findall(r'<li class="list-row store-row">(.*?)</li>', html, re.S)]
    assert len(items) == len(stores)
    for s, line in zip(stores, items, strict=True):
        assert line.startswith(s["store_name"].removeprefix("QuickMart "))
        assert f"You've shopped here {visits[s['store_id']]} times" in line
    assert items[0].startswith("Asia University Your store") and "Chosen" in items[0]


def test_a_new_member_sees_empty_screens(client, conn, reset_db):
    log_in(client, KAO)
    post(client, "/app/membership", {"phone": "0911000111"})
    screens = {path: page(client, path) for path in ["/app/", "/app/card", "/app/receipts", "/app/insights", "/app/stores"]}
    assert "0 points" in text(screens["/app/"])
    assert "No points yet." in text(screens["/app/card"])
    assert "No receipts yet." in text(screens["/app/receipts"])
    assert "No purchases yet this month." in text(screens["/app/insights"])
    assert text(screens["/app/stores"]).count("You haven't shopped here yet") == 5


def test_a_staff_checkout_shows_up_in_the_member_app(client, conn, reset_db):
    log_in(client)
    card_before = int(re.search(r'class="mcard-points-value">(\d+)<', page(client, "/app/")).group(1))
    cashier = one(conn, "SELECT employee_id FROM Employee WHERE store_id = 4 ORDER BY employee_id LIMIT 1")["employee_id"]
    product = in_stock_products(conn, 4, at_least=3, price_from=40, price_to=60, count=1)[0]
    sale = client.post("/api/checkout", json={"store_id": 4, "employee_id": cashier, "member_id": MEMBER,
                                              "payment_method": "EasyCard",
                                              "items": [{"product_id": product["product_id"], "quantity": 3}]}).get_json()
    total = product["unit_price"] * 3
    earned = points(total)
    assert earned >= 2
    assert int(re.search(r'class="mcard-points-value">(\d+)<', page(client, "/app/")).group(1)) == card_before + earned
    receipt = text(page(client, f"/app/receipts/{sale['sale_id']}"))
    assert f"{product['product_name']} 3 × {format_money(product['unit_price'])} {format_money(total)}" in receipt
    assert f"Paid with EasyCard Points earned +{earned}" in receipt


# ---------------------------------------------------------------- the barcode

def read_barcode(path_d):
    """Read a drawn Code 128 barcode back to text: bar positions -> widths -> symbols."""
    bars = [(int(x), int(w)) for x, w in re.findall(r"M(\d+),0h(\d+)v\d+h-\d+z", path_d)]
    widths = []
    for (x, w), (next_x, _) in zip(bars, bars[1:] + [(None, None)]):
        widths.append(w)
        if next_x is not None:
            widths.append(next_x - x - w)  # the space up to the next bar
    assert bars[0][0] == barcode.QUIET
    values = [barcode.PATTERNS.index("".join(map(str, widths[i:i + 6]))) for i in range(0, len(widths) - 7, 6)]
    assert "".join(map(str, widths[-7:])) == barcode.PATTERNS[barcode.STOP]
    start, data, check = values[0], values[1:-1], values[-1]
    assert start == barcode.START_B
    assert check == (start + sum(i * v for i, v in enumerate(data, start=1))) % 103
    return "".join(chr(v + 32) for v in data), bars[-1][0] + bars[-1][1] + barcode.QUIET


def test_card_barcode_reads_back_as_the_member_number(client):
    log_in(client)
    html = page(client, "/app/card")
    svg = re.search(r'<svg class="barcode" width="(\d+)" height="96" viewBox="0 0 (\d+) (\d+)"[^>]*>\s*<path d="([^"]+)"/>', html)
    decoded, modules = read_barcode(svg.group(4))
    assert decoded == "QM000087"
    assert int(svg.group(2)) == modules and int(svg.group(1)) == 2 * modules  # 2 pixels per module
    assert 'aria-label="Barcode of member number QM000087"' in html
    assert '<p class="mcard-scan-number">QM000087</p>' in html


@pytest.mark.parametrize("value", ["QM000001", "QM999999", "PJJ123C", "Hello, QuickMart!", " ~{}|"])
def test_barcode_round_trip(value):
    assert read_barcode(barcode.code128(value)["path"])[0] == value


def test_barcode_table():
    assert len(barcode.PATTERNS) == 107 and len(set(barcode.PATTERNS)) == 107
    assert all(sum(map(int, p)) == 11 and len(p) == 6 for p in barcode.PATTERNS[:106])
    assert sum(map(int, barcode.PATTERNS[106])) == 13
    # The worked example in the Code 128 description: PJJ123C has check value 55.
    assert barcode.symbols("PJJ123C") == [104, 48, 42, 42, 17, 18, 19, 35, 55, 106]
    assert barcode.member_number(87) == "QM000087"
    with pytest.raises(ValueError):
        barcode.symbols("café")
    with pytest.raises(ValueError):
        barcode.symbols("")


def test_staff_checkout_knows_every_card_number(client, conn):
    html = page(client, "/checkout")
    options = re.findall(r'<option value="(\d+)" data-name="[^"]*" data-card="([^"]+)">', html)
    assert sorted(int(i) for i, _ in options) == sorted(m["member_id"] for m in rows(conn, "SELECT member_id FROM Member"))
    assert all(card == f"QM{int(i):06d}" for i, card in options)


# ---------------------------------------------------------------- no SQL on the screens, escaping, errors, files

@pytest.mark.parametrize("path, who", [("/app/", LIU), ("/app/shop?q=tea", None), ("/app/shop/1", None),
                                       ("/app/cart", None), ("/app/orders", CHIU), ("/app/orders/4", CHIU),
                                       ("/app/chat", CHIU), ("/app/card", LIU), ("/app/receipts", LIU),
                                       ("/app/receipts/3289", LIU), ("/app/insights", LIU), ("/app/stores", LIU),
                                       ("/app/sign-in", None)])
def test_no_screen_shows_sql(client, path, who):
    """The SQL of every screen is in docs/webapp-sql.md (sql_doc.py), not on the screen."""
    if who:
        log_in(client, who)
    html = page(client, path)
    for sql_word in ("Show SQL", "sql-panel", "<pre><code>", "SELECT ", "START TRANSACTION"):
        assert sql_word not in html, sql_word
    assert '<footer class="site-foot">' in html and "Photos from Pixabay" not in html


def test_actions_return_their_whole_transaction(conn, reset_db):
    """What sql_doc.py writes into docs/webapp-sql.md for a button: the whole transaction,
    every value filled in, and never a password hash."""
    now = datetime(2026, 11, 30, 12, 0)
    created = actions.create_account(conn, "Lin Mei-Ling", "lin.meiling@example.com", "scrypt:a-made-up-hash", now)
    assert "INSERT INTO Customer" in created["sql"] and "(the password hash, not shown)" in created["sql"]
    assert "scrypt:" not in created["sql"]
    first, second = in_stock_products(conn, 1)
    placed = actions.place_order(conn, created["customer_id"], 1, "Pickup", "", "LINE Pay",
                                 {first["product_id"]: 2, second["product_id"]: 1}, now)
    sql = placed["sql"]
    assert sql.startswith("START TRANSACTION;") and sql.rstrip().endswith("COMMIT;")
    assert "FOR UPDATE OF ss" in sql and sql.count("UPDATE Store_Stock") == 2
    assert "%(" not in sql and "%s" not in sql


def test_password_hashes_never_reach_a_page(client):
    wrong = log_in(client, LIU, "wrong password").get_data(as_text=True)
    assert "That email and password don't match an account." in unescape(wrong)
    log_in(client)
    for html in [wrong, page(client, "/app/"), page(client, "/app/account")]:
        assert "scrypt:" not in html


def test_typed_text_is_escaped(client, reset_db):
    html = page(client, "/app/shop?q=%3Cb%3Ehi%3C/b%3E")
    assert "<b>hi</b>" not in html and "&lt;b&gt;hi&lt;/b&gt;" in html
    log_in(client, KAO)
    post(client, "/app/chat", {"body": '<script>alert("x")</script>'})
    html = page(client, "/app/chat")
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html
    staff = page(client.application.test_client(), "/customer-service?customer_id=101")
    assert "<script>alert" not in staff and "&lt;script&gt;alert" in staff


def test_customer_app_errors_use_its_own_page(client):
    response = client.get("/app/no-such-screen")
    html = response.get_data(as_text=True)
    assert response.status_code == 404 and "customer.css" in html
    assert "There's no screen at this address in the QuickMart app." in text(html)
    assert client.get("/app").status_code == 308
    assert "customer.css" not in page(client, "/nope", status=404)  # the staff pages keep theirs
    assert set(client.get("/api/nope").get_json()) == {"error"}     # and JSON under /api
    answer = client.get("/app/no-such-screen", headers={"X-Requested-With": "fetch"})
    assert answer.status_code == 404 and answer.get_json()["ok"] is False


def test_app_screens_are_not_cached(client):
    log_in(client)
    for path in ["/app/", "/app/orders", "/app/chat", "/app/card", "/app/cart"]:
        assert client.get(path).headers["Cache-Control"] == "no-store", path


@pytest.mark.parametrize("path, current", [("/app/", "Home"), ("/app/stores", "Home"), ("/app/shop", "Shop"),
                                           ("/app/shop/1", "Shop"), ("/app/card", "Card"), ("/app/receipts/3289", "Card"),
                                           ("/app/orders", "Orders"), ("/app/checkout", "Orders"),
                                           ("/app/account", "Account"), ("/app/chat", None)])
def test_tab_bar_marks_the_current_screen(client, conn, path, current):
    log_in(client)
    add(client, in_stock_products(conn, 1, count=1)[0]["product_id"])
    nav = re.search(r'<nav class="tabbar".*?</nav>', page(client, path), re.S).group(0)
    marked = [label for label in re.findall(r'aria-current="\w+">.*?<span class="tab-label">(\w+)</span>', nav, re.S)]
    assert marked == ([current] if current else []), path


def test_guests_see_join_in_the_tab_bar(client):
    nav = re.search(r'<nav class="tabbar".*?</nav>', page(client, "/app/"), re.S).group(0)
    assert re.findall(r'<span class="tab-label">(\w+)</span>', nav) == ["Home", "Shop", "Join", "Orders", "Account"]


def test_font_styles_and_scripts_are_bundled(client):
    css = client.get("/static/customer.css").get_data(as_text=True)
    fonts = re.findall(r'url\("(fonts/[^"]+)"\)', css)
    assert len(fonts) == 4
    static = Path(customer.__file__).parent / "static"
    for font in fonts:
        assert (static / font).is_file() and client.get("/static/" + font).status_code == 200
    assert "SIL OPEN FONT LICENSE" in (static / "fonts" / "OFL.txt").read_text()
    for name in ("customer.css", "customer.js", "live.js"):
        source = re.sub(r"/\*.*?\*/", "", (static / name).read_text(), flags=re.S)
        source = source.replace("xmlns='http://www.w3.org/2000/svg'", "")     # a name inside a drawn arrow, not a link
        assert "http" not in source and "@import" not in source, name   # nothing loaded from the internet
    assert all(u.startswith(('"fonts/', '"data:')) for u in re.findall(r"url\(([^)]*)\)", css))


# ---------------------------------------------------------------- small helpers

def test_member_price_rule():
    assert [customer.cq.member_price(Decimal(p)) for p in ("55", "35", "13", "10", "9")] == [49, 31, 11, 9, 8]


def test_points_rule():
    assert [member_queries.points_for(Decimal(t)) for t in ("0", "49", "50", "99", "100", "138.00")] == [0, 0, 1, 1, 2, 2]


def test_times_read_like_an_app():
    when = membership.format_when
    assert when(datetime(2026, 11, 30, 20, 33)) == "Today, 20:33"
    assert when(datetime(2026, 11, 29, 8, 5)) == "Yesterday, 08:05"
    assert when(datetime(2026, 11, 29, 8, 5), inline=True) == "yesterday, 08:05"
    assert when(datetime(2026, 11, 2, 7, 0)) == "2 Nov, 07:00"
    assert when(datetime(2025, 12, 31, 23, 59)) == "31 Dec 2025, 23:59"


def test_stock_status_words():
    assert customer.stock_status(None, None) == ("none", "Not sold here")
    assert customer.stock_status(0, 5) == ("out", "Out of stock")
    assert customer.stock_status(5, 5) == ("low", "Only 5 left")  # at the reorder level: low, like Q1
    assert customer.stock_status(6, 5) == ("in", "6 in stock")


def test_order_status_words():
    words = {(s, f): customer.order_status({"status": s, "fulfilment": f})
             for s in ("Placed", "Ready", "Completed", "Cancelled") for f in ("Pickup", "Delivery")}
    assert words[("Ready", "Pickup")] == "Ready for pickup" and words[("Ready", "Delivery")] == "On its way to you"
    assert words[("Completed", "Pickup")] == "Picked up" and words[("Completed", "Delivery")] == "Delivered"


def test_time_bands_come_from_the_sql():
    assert list(membership.TIME_BANDS.values()) == [("Morning", "06:00–10:00"), ("Lunch", "10:00–14:00"),
                                                    ("Afternoon", "14:00–17:00"), ("Evening", "17:00–21:00"),
                                                    ("Night", "21:00–06:00")]
