"""The member app at /app: signing in, every screen's numbers against the database
(worked out again here in Python, from the raw rows), a member can only see their own
receipts, the barcode reads back as the member number, and a sale made at the staff
checkout shows up in the app with its points."""
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from html import unescape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

import barcode
import member
import member_queries
from pages import format_money

MEMBER, NAME, PHONE = 87, "Liu Pei-Yu", "0999924800"  # the member with the most purchases
TODAY = date(2026, 11, 30)                             # APP_TODAY in conftest.py
SCREENS = ["/app/", "/app/card", "/app/receipts", "/app/receipts/3289", "/app/stores?q=egg", "/app/me"]


# ---------------------------------------------------------------- helpers

def sign_in(client, phone=PHONE, **form):
    return client.post("/app/sign-in", data={"phone": phone, **form})


def signed_in_page(client, path):
    sign_in(client)
    response = client.get(path)
    assert response.status_code == 200, path
    return response.get_data(as_text=True)


def text(html):
    """The words on the page, tags removed and spaces squeezed, for 'is this shown' checks."""
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S)
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def section(html, heading_id):
    """The HTML of the <section aria-labelledby=heading_id>."""
    found = re.search(rf'<section[^>]*aria-labelledby="{heading_id}"[^>]*>(.*?)</section>', html, re.S)
    assert found, heading_id
    return found.group(1)


def row_titles(html):
    return [text(t) for t in re.findall(r'<span class="row-title">(.*?)</span>', html, re.S)]


def receipt_ids(html):
    return [int(i) for i in re.findall(r'href="/app/receipts/(\d+)"', html)]


def rows(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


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


def points(total):
    return int(total // 50)


# ---------------------------------------------------------------- signing in

@pytest.mark.parametrize("path", SCREENS)
def test_every_screen_needs_sign_in(client, path):
    response = client.get(path)
    assert response.status_code == 302
    location = urlsplit(response.headers["Location"])
    assert location.path == "/app/sign-in"
    # After signing in, the member comes back to the screen they asked for (Home needs no note).
    assert parse_qs(location.query) == ({} if path == "/app/" else {"next": [path]})


@pytest.mark.parametrize("phone", ["0999924800", "0999-924-800", "0999 924 800", "+886 999 924 800",
                                   "+886-0999-924-800", "999924800", " 0999924800 "])
def test_sign_in_takes_the_phone_number_written_any_way(client, phone):
    response = sign_in(client, phone)
    assert response.status_code == 302 and response.headers["Location"] == "/app/"
    assert f"Hi, {NAME}" in text(client.get("/app/").get_data(as_text=True))


@pytest.mark.parametrize("phone, message", [
    ("", "Enter the phone number on your member card."),
    ("   ", "Enter the phone number on your member card."),
    ("0900-000-000", "No member has the phone number 0900-000-000."),
    ("hello", "No member has the phone number hello."),
])
def test_sign_in_refuses_a_wrong_phone(client, phone, message):
    response = sign_in(client, phone)
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert message in text(html)
    assert 'aria-invalid="true"' in html and 'aria-describedby="phone-error"' in html
    assert client.get("/app/").status_code == 302  # still not signed in


def test_sign_in_goes_back_to_the_screen_asked_for(client):
    location = client.get("/app/receipts/3289").headers["Location"]
    html = client.get(location).get_data(as_text=True)
    assert html.count('<input type="hidden" name="next" value="/app/receipts/3289">') == 2  # both forms
    response = sign_in(client, next="/app/receipts/3289")
    assert response.headers["Location"] == "/app/receipts/3289"
    assert "Receipt 3289" in text(client.get("/app/receipts/3289").get_data(as_text=True))


@pytest.mark.parametrize("target, expected", [
    ("/app/receipts", "/app/receipts"),
    ("/app/stores?q=tea", "/app/stores?q=tea"),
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
def test_sign_in_only_goes_back_to_this_app(client, target, expected):
    assert sign_in(client, next=target).headers["Location"] == expected


def test_signed_in_member_skips_the_sign_in_screen(client):
    sign_in(client)
    assert client.get("/app/sign-in").headers["Location"] == "/app/"
    assert client.get("/app/sign-in?next=/app/me").headers["Location"] == "/app/me"


def test_sign_out(client):
    sign_in(client)
    assert client.get("/app/sign-out").status_code == 405  # only a button (POST) signs out
    response = client.post("/app/sign-out")
    assert response.headers["Location"] == "/app/sign-in"
    assert "You're signed out." in text(client.get("/app/sign-in").get_data(as_text=True))
    assert client.get("/app/").status_code == 302


def test_a_member_that_no_longer_exists_is_signed_out(client):
    with client.session_transaction() as session:
        session["member_id"] = 99999
    assert client.get("/app/").headers["Location"] == "/app/sign-in"
    with client.session_transaction() as session:
        assert "member_id" not in session


def test_sign_in_cookie(client):
    cookie = sign_in(client).headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie


def test_sample_members_are_the_most_frequent_shoppers(client, conn):
    expected = rows(conn, """SELECT m.name, m.phone, COUNT(*) AS n FROM Member m JOIN Sale s ON s.member_id = m.member_id
                             GROUP BY m.member_id ORDER BY n DESC, m.member_id LIMIT 3""")
    html = client.get("/app/sign-in").get_data(as_text=True)
    buttons = re.findall(r'<button type="submit" class="row-link" name="phone" value="(\d+)">(.*?)</button>', html, re.S)
    assert [(phone, text(inner)) for phone, inner in buttons] == [
        (r["phone"], f"{r['name']} {member.format_phone(r['phone'])} {r['n']} purchases") for r in expected]
    sign_in(client, buttons[1][0])  # a sample button posts its phone number
    assert f"Hi, {expected[1]['name']}" in text(client.get("/app/").get_data(as_text=True))


# ---------------------------------------------------------------- the screens, against the database

def test_home_numbers_match_the_database(client, conn):
    html = signed_in_page(client, "/app/")
    sales = my_sales(conn)
    assert re.search(r'class="mcard-points-value">(\d+)<', html).group(1) == str(sum(points(s["total"]) for s in sales.values()))

    for heading, first in (("month-title", TODAY.replace(day=1)), (None, date(2026, 10, 1))):
        month = [s for s in sales.values() if (s["time"].year, s["time"].month) == (first.year, first.month)]
        spent, visits, pts = sum(s["total"] for s in month), len(month), sum(points(s["total"]) for s in month)
        if heading:  # November: the three figures
            figures = dict(re.findall(r"<dt>(\w+)</dt><dd>(.*?)</dd>", section(html, heading)))
            assert figures == {"Spent": format_money(spent), "Visits": str(visits), "Points": str(pts)}
        else:        # October: the line under them
            assert f"October: {format_money(spent)} on {visits} visits, {pts} points." in text(html)

    # The usual: the most visited store, and the products bought on the most visits.
    visits = Counter(s["store_id"] for s in sales.values())
    last = {sid: max(s["time"] for s in sales.values() if s["store_id"] == sid) for sid in visits}
    favourite = sorted(visits, key=lambda sid: (-visits[sid], -last[sid].timestamp(), sid))[0]
    store = rows(conn, "SELECT store_name FROM Store WHERE store_id = %s", (favourite,))[0]["store_name"]
    usual = section(html, "usual-title")
    assert f"Your usual at {store.removeprefix('QuickMart ')}" in text(usual)
    bought, units = Counter(), Counter()
    for s in sales.values():
        for item in s["items"]:
            units[item["product_id"]] += item["quantity"]
        bought.update({item["product_id"] for item in s["items"]})
    names = {r["product_id"]: r["product_name"] for r in rows(conn, "SELECT product_id, product_name FROM Product")}
    top = sorted(bought, key=lambda pid: (-bought[pid], -units[pid], names[pid]))[:4]
    stock = {r["product_id"]: r for r in rows(conn, "SELECT * FROM Store_Stock WHERE store_id = %s", (favourite,))}
    shown = [text(li) for li in re.findall(r'<li class="list-row">(.*?)</li>', usual, re.S)]
    for pid, line in zip(top, shown, strict=True):
        words = member.stock_status(stock[pid]["quantity"], stock[pid]["reorder_level"])[1]
        assert line.startswith(f"{names[pid]} {words} ") and line.endswith(f" Bought {bought[pid]} times")

    # The latest receipt.
    newest = max(sales, key=lambda sid: (sales[sid]["time"], sid))
    assert receipt_ids(section(html, "latest-title")) == [newest]


def test_picks_are_new_products_often_bought_with_the_members_products(client, conn):
    html = signed_in_page(client, "/app/")
    sales = my_sales(conn)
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
    best = {}  # each new product: its best partner among the member's products
    for (a, b), n in together.items():
        if b not in best or (n, -a) > (best[b][1], -best[b][0]):
            best[b] = (a, n)
    expected = sorted(best, key=lambda b: (-best[b][1], names[b]))[:3]
    picks = [text(li) for li in re.findall(r'<li class="list-row">(.*?)</li>', section(html, "picks-title"), re.S)]
    assert len(picks) == 3
    for b, line in zip(expected, picks, strict=True):
        assert line.startswith(f"{names[b]} Goes with your {names[best[b][0]]} ")


def test_receipts_list_every_purchase_newest_first(client, conn):
    html = signed_in_page(client, "/app/receipts")
    sales = my_sales(conn)
    assert receipt_ids(html) == sorted(sales, key=lambda sid: (sales[sid]["time"], sid), reverse=True)
    assert f"{len(sales)} purchases with your card" in text(html)
    for i, (month, label) in enumerate([(11, "November 2026"), (10, "October 2026")], start=1):
        month_sales = [s for s in sales.values() if s["time"].month == month]
        head = text(re.search(rf'<h2 id="month-{i}">.*?</p>', html, re.S).group(0))
        assert head == (f"{label} {format_money(sum(s['total'] for s in month_sales))}, "
                        f"{sum(points(s['total']) for s in month_sales)} points")
    first = re.search(r'<a class="row-link".*?</a>', html, re.S).group(0)
    assert text(first) == "Today, 20:33 Taichung Station NT$138 +2 points"


def test_one_receipt_matches_the_database(client, conn):
    html = signed_in_page(client, "/app/receipts/3289")
    sale = rows(conn, """SELECT s.sale_time, s.payment_method, st.store_name, st.address, st.city, e.name AS cashier
                         FROM Sale s JOIN Store st ON st.store_id = s.store_id JOIN Employee e ON e.employee_id = s.employee_id
                         WHERE s.sale_id = 3289 AND s.member_id = %s""", (MEMBER,))[0]
    items = my_sales(conn)[3289]["items"]
    names = {r["product_id"]: r["product_name"] for r in rows(conn, "SELECT product_id, product_name FROM Product")}
    paper = text(re.search(r'<article class="paper".*?</article>', html, re.S).group(0))
    total = sum(i["quantity"] * i["unit_price"] for i in items)
    lines = " ".join(f"{names[i['product_id']]} {i['quantity']} × {format_money(i['unit_price'])} "
                     f"{format_money(i['quantity'] * i['unit_price'])}"
                     for i in sorted(items, key=lambda i: names[i["product_id"]]))
    assert paper == (f"{sale['store_name']} {sale['address']}, {sale['city']} Mon 30 Nov 2026, 20:33 "
                     f"What you bought Product Quantity and price Amount {lines} "
                     f"Total, {sum(i['quantity'] for i in items)} items {format_money(total)} "
                     f"Paid with {sale['payment_method']} Points earned +{points(total)} "
                     f"Cashier {sale['cashier']} Member card QM000087")
    assert paper.startswith("QuickMart Taichung Station No. 35, Jianguo Rd., Central Dist., Taichung")
    assert "Pork Chop Rice 1 × NT$99 NT$99 Rice Ball Salmon 1 × NT$39 NT$39 Total, 2 items NT$138" in paper


def test_nobody_elses_receipt_is_shown(client, conn):
    sign_in(client)
    other = rows(conn, "SELECT MIN(sale_id) AS id FROM Sale WHERE member_id <> %s", (MEMBER,))[0]["id"]
    walk_in = rows(conn, "SELECT MIN(sale_id) AS id FROM Sale WHERE member_id IS NULL")[0]["id"]
    missing = rows(conn, "SELECT MAX(sale_id) + 1 AS id FROM Sale")[0]["id"]
    for sale_id in (other, walk_in, missing):
        response = client.get(f"/app/receipts/{sale_id}")
        html = response.get_data(as_text=True)
        assert response.status_code == 404
        assert f"There's no receipt {sale_id} on your card." in text(html)
        assert "member.css" in html and 'href="/app/receipts">See your receipts' in html
        assert "<article" not in html  # nothing of the sale itself
    assert client.get("/app/receipts/abc").status_code == 404


def test_card_points_and_latest(client, conn):
    html = signed_in_page(client, "/app/card")
    sales = my_sales(conn)
    by_month = defaultdict(int)
    for s in sales.values():
        by_month[s["time"].month] += points(s["total"])
    stats = dict((text(dt), text(dd)) for dt, dd in re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", section(html, "points-title")))
    assert stats == {"November so far": str(by_month[11]), "October": str(by_month[10]),
                     "All your points": str(sum(by_month.values()))}
    newest = sorted(sales, key=lambda sid: (sales[sid]["time"], sid), reverse=True)[:5]
    assert receipt_ids(section(html, "recent-title")) == newest


def test_stores_list_the_members_visits(client, conn):
    html = signed_in_page(client, "/app/stores")
    sales = my_sales(conn)
    visits = Counter(s["store_id"] for s in sales.values())
    stores = rows(conn, "SELECT store_id, store_name FROM Store")
    items = [text(li) for li in re.findall(r'<li class="list-row store-row">(.*?)</li>', section(html, "stores-title"), re.S)]
    assert len(items) == len(stores)
    favourite = max(visits, key=lambda sid: visits[sid])
    for s in stores:
        line = next(i for i in items if i.startswith(s["store_name"].removeprefix("QuickMart ") + " "))
        assert line.endswith(f" {visits[s['store_id']]} visits")
        assert ("Your store" in line) == (s["store_id"] == favourite)
    assert items[0].startswith("Taichung Station Your store") and "Last visit today, 20:33" in items[0]


def test_stock_search_shows_every_store(client, conn):
    html = signed_in_page(client, "/app/stores?q=Razor")
    expected = rows(conn, """SELECT st.store_name, ss.quantity, ss.reorder_level FROM Product p
                             JOIN Store_Stock ss ON ss.product_id = p.product_id JOIN Store st ON st.store_id = ss.store_id
                             WHERE p.product_name = 'Disposable Razor' ORDER BY st.store_id""")
    block = re.search(r'<div class="product-stock">(.*?)</div>', html, re.S).group(1)
    assert text(re.search(r"<h3>.*?</h3>", block, re.S).group(0)).startswith("Disposable Razor NT$")
    shown = [text(li) for li in re.findall(r"<li class=\"list-row\">(.*?)</li>", block, re.S)]
    assert [line.replace(" Your store", "") for line in shown] == [
        f"{r['store_name'].removeprefix('QuickMart ')} {member.stock_status(r['quantity'], r['reorder_level'])[1]}"
        for r in expected]
    # The sample data has this razor out of stock at Fengjia and low at Wufeng Center.
    assert "Fengjia Out of stock" in shown and "Wufeng Center Only 1 left" in shown
    assert 'class="stock stock-out"' in block and 'class="stock stock-low"' in block


def test_stock_search_finds_names_containing_the_words(client, conn):
    html = signed_in_page(client, "/app/stores?q=egg")
    expected = [r["product_name"] for r in rows(conn, "SELECT product_name FROM Product WHERE product_name LIKE '%egg%' ORDER BY product_name")]
    assert [text(h)[:len(n)] for h, n in zip(re.findall(r"<h3>(.*?)</h3>", html, re.S), expected)] == expected
    assert len(re.findall(r'<div class="product-stock">', html)) == len(expected)


@pytest.mark.parametrize("q", ["%", "_", "\\", "100%", "zzz"])
def test_stock_search_wildcards_are_plain_characters(client, q):
    html = signed_in_page(client, "/app/stores?q=" + q.replace("%", "%25"))
    assert '<div class="product-stock">' not in html  # no product name has these characters
    assert f"No product matches “{q}”." in text(html)


def test_stock_search_sql_escapes_the_wildcards(client):
    html = signed_in_page(client, "/app/stores?q=100%25_x")
    assert "LIKE &#39;%100\\\\%\\\\_x%&#39;" in html  # LIKE '%100\%\_x%' (the backslash doubled inside quotes)


def test_stock_search_keeps_the_first_100_characters(client):
    html = signed_in_page(client, "/app/stores?q=" + "a" * 500)
    assert 'value="' + "a" * 100 + '"' in html and "a" * 101 not in html


def test_me_spending_and_times_match_the_database(client, conn):
    html = signed_in_page(client, "/app/me")
    category = {r["product_id"]: r["category_name"] for r in rows(
        conn, "SELECT p.product_id, c.category_name FROM Product p JOIN Category c ON c.category_id = p.category_id")}
    spent = Counter()
    for s in my_sales(conn).values():
        if s["time"].month == 11:
            for item in s["items"]:
                spent[category[item["product_id"]]] += item["quantity"] * item["unit_price"]
    bars = [text(li) for li in re.findall(r"<li>(.*?)</li>", section(html, "spending-title"), re.S)]
    assert bars == [f"{name} {format_money(amount)}" for name, amount in sorted(spent.items(), key=lambda kv: (-kv[1], kv[0]))]
    assert "1–30 November, by kind of product." in text(html)

    hours = Counter()
    for s in my_sales(conn).values():
        h = s["time"].hour
        hours["Morning" if 6 <= h <= 9 else "Lunch" if 10 <= h <= 13 else "Afternoon" if 14 <= h <= 16
              else "Evening" if 17 <= h <= 20 else "Night"] += 1
    bars = [text(li) for li in re.findall(r"<li>(.*?)</li>", section(html, "times-title"), re.S)]
    assert bars == [f"Morning 06:00–10:00 {hours['Morning']} visits", f"Lunch 10:00–14:00 {hours['Lunch']} visits",
                    f"Afternoon 14:00–17:00 {hours['Afternoon']} visits", f"Evening 17:00–21:00 {hours['Evening']} visits",
                    f"Night 21:00–06:00 {hours['Night']} visits"]
    account = text(section(html, "account-title"))
    assert account == "Your account Phone 0999-924-800 Card number QM000087 Purchases 140 Spent with your card NT$11,929"


def test_a_member_without_purchases_sees_empty_screens(client, conn, reset_db):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO Member (name, phone, joined_at) VALUES ('Test Newcomer', '0911000111', '2026-11-29 10:00:00')")
    conn.commit()
    sign_in(client, "0911-000-111")
    pages = {path: client.get(path) for path in ["/app/", "/app/card", "/app/receipts", "/app/stores?q=tea", "/app/me"]}
    assert all(r.status_code == 200 for r in pages.values())
    home = text(pages["/app/"].get_data(as_text=True))
    assert "0 points" in home and "Your usual After your first purchase" in home
    assert "Picks show up here after your first purchase." in home and "No purchases yet." in home
    assert "No points yet." in text(pages["/app/card"].get_data(as_text=True))
    assert "No receipts yet." in text(pages["/app/receipts"].get_data(as_text=True))
    stores = pages["/app/stores?q=tea"].get_data(as_text=True)
    assert '<span class="tag">Your store</span>' not in stores and '<span class="row-sub">Your store</span>' not in stores
    assert text(stores).count("You haven't shopped here yet") == 5
    me = text(pages["/app/me"].get_data(as_text=True))
    assert "No purchases yet this month." in me and "Morning 06:00–10:00 0 visits" in me


# ---------------------------------------------------------------- staff checkout -> member app

def points_on_home(html):
    card = int(re.search(r'class="mcard-points-value">(\d+)<', html).group(1))
    month = int(dict(re.findall(r"<dt>(\w+)</dt><dd>(.*?)</dd>", section(html, "month-title")))["Points"])
    return card, month


def test_a_staff_checkout_shows_up_in_the_member_app(client, conn, reset_db):
    sign_in(client)
    card_before, month_before = points_on_home(client.get("/app/").get_data(as_text=True))
    cashier = rows(conn, "SELECT employee_id FROM Employee WHERE store_id = 4 ORDER BY employee_id LIMIT 1")[0]["employee_id"]
    product = rows(conn, """SELECT p.product_id, p.product_name, p.unit_price FROM Product p
                            JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 4
                            WHERE ss.quantity >= 3 AND p.unit_price BETWEEN 40 AND 60 ORDER BY p.product_id LIMIT 1""")[0]
    sale = client.post("/api/checkout", json={"store_id": 4, "employee_id": cashier, "member_id": MEMBER,
                                              "payment_method": "EasyCard",
                                              "items": [{"product_id": product["product_id"], "quantity": 3}]}).get_json()
    total = product["unit_price"] * 3
    earned = points(total)
    assert earned >= 2

    assert points_on_home(client.get("/app/").get_data(as_text=True)) == (card_before + earned, month_before + earned)
    receipt = text(client.get(f"/app/receipts/{sale['sale_id']}").get_data(as_text=True))
    assert f"{product['product_name']} 3 × {format_money(product['unit_price'])} {format_money(total)}" in receipt
    assert f"Paid with EasyCard Points earned +{earned}" in receipt
    # The sale has today's date and the clock time, so it sits among today's receipts in time order.
    listed = receipt_ids(client.get("/app/receipts").get_data(as_text=True))
    times = {r["sale_id"]: r["sale_time"] for r in rows(conn, "SELECT sale_id, sale_time FROM Sale WHERE member_id = %s", (MEMBER,))}
    assert sale["sale_id"] in listed and listed == sorted(times, key=lambda sid: (times[sid], sid), reverse=True)
    assert times[sale["sale_id"]].date() == TODAY


def test_checkout_page_knows_every_card_number(client, conn):
    html = client.get("/checkout").get_data(as_text=True)
    options = re.findall(r'<option value="(\d+)" data-name="[^"]*" data-card="([^"]+)">', html)
    members = rows(conn, "SELECT member_id FROM Member")
    assert sorted(int(i) for i, _ in options) == sorted(m["member_id"] for m in members)
    assert all(card == f"QM{int(i):06d}" for i, card in options)
    assert '<input id="member-card" type="text"' in html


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
    html = signed_in_page(client, "/app/card")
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
    assert all(set(p) <= set("1234") for p in barcode.PATTERNS)
    # The worked example in the Code 128 description: PJJ123C has check value 55.
    assert barcode.symbols("PJJ123C") == [104, 48, 42, 42, 17, 18, 19, 35, 55, 106]
    assert barcode.member_number(87) == "QM000087"
    with pytest.raises(ValueError):
        barcode.symbols("café")
    with pytest.raises(ValueError):
        barcode.symbols("")


# ---------------------------------------------------------------- Show SQL, escaping, errors, files

@pytest.mark.parametrize("path, count", [("/app/", 6), ("/app/card", 3), ("/app/receipts", 2),
                                         ("/app/receipts/3289", 3), ("/app/stores?q=egg", 3), ("/app/me", 3)])
def test_every_screen_shows_its_sql(client, path, count):
    html = signed_in_page(client, path)
    panel = re.search(r'<section class="sql-panel".*?</section>', html, re.S).group(0)
    assert f"{count} queries" in text(panel)
    sqls = [unescape(s) for s in re.findall(r"<pre><code>(.*?)</code></pre>", panel, re.S)]
    assert len(sqls) == count
    for sql in sqls:
        assert sql.lstrip().startswith(("SELECT", "WITH")) and "%(" not in sql and "%s" not in sql
    assert any(f"member_id = {MEMBER}" in sql for sql in sqls)


def test_sign_in_screen_shows_the_lookup_sql(client):
    html = sign_in(client, "0900-000-000").get_data(as_text=True)
    assert "WHERE phone = &#39;0900000000&#39;" in html and "2 queries" in text(html)


def test_typed_text_is_escaped(client):
    html = sign_in(client, '<script>alert("x")</script>').get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;alert" in html
    html = signed_in_page(client, "/app/stores?q=%3Cb%3Ehi%3C/b%3E")
    assert "<b>hi</b>" not in html and "&lt;b&gt;hi&lt;/b&gt;" in html


def test_member_app_errors_use_its_own_page(client):
    response = client.get("/app/no-such-screen")
    html = response.get_data(as_text=True)
    assert response.status_code == 404 and "member.css" in html
    assert "There's no screen at this address in the member app." in text(html)
    assert 'class="tabbar"' not in html  # nobody is signed in
    assert client.get("/app").status_code == 308
    assert client.get("/nope").get_data(as_text=True).count("member.css") == 0  # the staff pages keep theirs
    assert set(client.get("/api/nope").get_json()) == {"error"}  # and JSON under /api


def test_signed_in_screens_are_not_cached(client):
    sign_in(client)
    for path in SCREENS:
        assert client.get(path).headers["Cache-Control"] == "no-store", path


def test_tab_bar_marks_the_current_screen(client):
    sign_in(client)
    for path, current, value in [("/app/", "Home", "page"), ("/app/receipts", "Receipts", "page"),
                                 ("/app/receipts/3289", "Receipts", "true"), ("/app/card", "Card", "page"),
                                 ("/app/stores", "Stores", "page"), ("/app/me", "Me", "page")]:
        html = client.get(path).get_data(as_text=True)
        nav = re.search(r'<nav class="tabbar".*?</nav>', html, re.S).group(0)
        marked = re.findall(r'aria-current="(\w+)">.*?<span class="tab-label">(\w+)</span>', nav, re.S)
        assert marked == [(value, current)], path


def test_font_and_styles_are_bundled(client):
    css = client.get("/static/member.css").get_data(as_text=True)
    fonts = re.findall(r'url\("(fonts/[^"]+)"\)', css)
    assert len(fonts) == 4
    static = Path(member.__file__).parent / "static"
    for font in fonts:
        assert (static / font).is_file() and client.get("/static/" + font).status_code == 200
    assert (static / "fonts" / "OFL.txt").read_text().count("SIL OPEN FONT LICENSE") >= 1
    assert "http" not in re.sub(r"/\*.*?\*/", "", css, flags=re.S)  # nothing from the internet


# ---------------------------------------------------------------- small helpers

@pytest.mark.parametrize("typed, stored", [("0999924800", "0999924800"), ("0999-924-800", "0999924800"),
                                           ("(0999) 924 800", "0999924800"), ("+886 999 924 800", "0999924800"),
                                           ("886999924800", "0999924800"), ("+886 0999 924 800", "0999924800"),
                                           ("999924800", "0999924800"), ("12345", "12345"), ("", "")])
def test_normalize_phone(typed, stored):
    assert member.normalize_phone(typed) == stored


def test_points_rule():
    assert [member_queries.points_for(Decimal(t)) for t in ("0", "49", "50", "99", "100", "138.00")] == [0, 0, 1, 1, 2, 2]


def test_purchase_times_read_like_an_app():
    when = member.format_when
    assert when(datetime(2026, 11, 30, 20, 33)) == "Today, 20:33"
    assert when(datetime(2026, 11, 29, 8, 5)) == "Yesterday, 08:05"
    assert when(datetime(2026, 11, 29, 8, 5), inline=True) == "yesterday, 08:05"
    assert when(datetime(2026, 11, 2, 7, 0)) == "2 Nov, 07:00"
    assert when(datetime(2025, 12, 31, 23, 59)) == "31 Dec 2025, 23:59"


def test_stock_status_words():
    assert member.stock_status(None, None) == ("none", "Not sold here")
    assert member.stock_status(0, 5) == ("out", "Out of stock")
    assert member.stock_status(5, 5) == ("low", "Only 5 left")  # at the reorder level: low, like Q1
    assert member.stock_status(6, 5) == ("in", "6 in stock")


def test_time_bands_come_from_the_sql():
    assert list(member.TIME_BANDS.values()) == [("Morning", "06:00–10:00"), ("Lunch", "10:00–14:00"),
                                                ("Afternoon", "14:00–17:00"), ("Evening", "17:00–21:00"),
                                                ("Night", "21:00–06:00")]
