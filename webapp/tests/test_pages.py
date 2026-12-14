"""The webpage: every page renders from the sample data, its tables hold the same rows as
the JSON API, the filters work, and an error gets an HTML page (but JSON under /api)."""
import re
from html import unescape
from html.parser import HTMLParser

import pytest

PAGES = {
    "/checkout": "Checkout",
    "/online-orders": "Online orders",
    "/customer-service": "Customer service",
    "/restock": "Restock alerts",
    "/inventory": "Inventory",
    "/": "Dashboard",
    "/reports": "Reports",
    "/bought-together": "Bought together",
    "/suppliers-members": "Suppliers & members",
}
GREEN_TEA = 2  # store 1 has 32, reorder level 24: selling 10 puts it on Restock alerts


class Page(HTMLParser):
    """Reads what the tests check: each table's data rows (tr[data-row]) as lists of cell
    texts, the products on the checkout page, and the options of each <select>."""

    def __init__(self, html):
        super().__init__()
        self.tables, self.products, self.selects = {}, [], {}
        self._rows = self._row = self._cell = self._select = None
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "table" and "id" in attrs:
            self._rows = self.tables.setdefault(attrs["id"], [])
        elif tag == "tr" and "data-product" in attrs:
            self.products.append(attrs)
        elif tag == "tr" and "data-row" in attrs and self._rows is not None:
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []
        elif tag == "select":
            self._select = self.selects.setdefault(attrs["name"], [])
        elif tag == "option" and self._select is not None:
            self._select.append(attrs)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self._rows.append(self._row)
            self._row = None
        elif tag == "table":
            self._rows = None
        elif tag == "select":
            self._select = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def get_html(client, url, status=200):
    res = client.get(url)
    assert res.status_code == status, res.get_data(as_text=True)[:300]
    assert res.mimetype == "text/html"
    return res.get_data(as_text=True)


def page(client, url):
    return Page(get_html(client, url))


def api(client, url):
    res = client.get(url)
    assert res.status_code == 200, res.get_json()
    return res.get_json()


def selected(options):
    return [o["value"] for o in options if "selected" in o]


# ---------------------------------------------------------------- every page

@pytest.mark.parametrize("url, name", PAGES.items())
def test_every_page_renders(client, url, name):
    html = get_html(client, url)
    assert f"<title>{name} · QuickMart</title>" in unescape(html)
    nav = re.findall(r'<a href="([^"]+)"( aria-current="page")?>([^<]+)</a>', html.split("</nav>")[0])
    assert [(href, unescape(label)) for href, _, label in nav] == list(PAGES.items())
    assert [unescape(label) for _, current, label in nav if current] == [name]
    assert "Mon 30 Nov 2026" in html, "today's date, from APP_TODAY"
    assert "Show SQL" not in html and "<pre><code>" not in html, "the SQL is in docs/webapp-sql.md"
    for leftover in ("{{", "{%", ">None<", "Undefined", ">nan<", "NaN"):
        assert leftover not in html


def test_the_header_stays_at_the_top(client):
    css = client.get("/static/style.css").get_data(as_text=True)
    assert re.search(r"\.site-header \{ position: sticky; top: 0;", css)


# ---------------------------------------------------------------- each table = its API report

@pytest.mark.parametrize("url, table_id, api_url", [
    ("/restock", "restock-alerts", "/api/reports/restock-alerts"),
    ("/restock", "slow-moving-stock", "/api/reports/slow-moving-stock"),
    ("/reports", "profit-by-category", "/api/reports/profit-by-category"),
    ("/reports", "employee-ranking", "/api/reports/employee-ranking"),
    ("/bought-together", "bought-together", "/api/reports/bought-together"),
    ("/suppliers-members", "supplier-performance", "/api/reports/supplier-performance"),
    ("/suppliers-members", "top-members", "/api/reports/top-members"),
    ("/restock?store_id=3&as_of=2026-11-15", "restock-alerts", "/api/reports/restock-alerts?store_id=3&as_of=2026-11-15"),
    ("/reports?start=2026-10-01&end=2026-10-31", "profit-by-category",
     "/api/reports/profit-by-category?start=2026-10-01&end=2026-10-31"),
])
def test_table_has_the_api_rows(client, url, table_id, api_url):
    rows = page(client, url).tables[table_id]
    report = api(client, api_url)
    assert len(rows) == report["row_count"] > 0
    # The table shows the text columns as they are (a store name may be a group heading instead).
    texts = [c for c in report["columns"] if isinstance(report["rows"][0][c], str) and c != "store_name"]
    for row, expected in zip(rows, report["rows"]):
        for column in texts:
            assert expected[column] in row, (column, row)


def test_restock_page_matches_the_docs(client):
    p = page(client, "/restock")
    assert len(p.tables["restock-alerts"]) == 24
    first = p.tables["restock-alerts"][0]
    # Status, product, in stock, reorder level, sold last 7 days, supplier, phone, suggested order
    assert first == ["Very low", "Sparkling Water 500ml", "10", "24", "4", "Island Beverage Co.", "04-2350-1101", "42"]
    html = get_html(client, "/restock")
    groups = re.findall(r'<tr class="group-row"><th[^>]*>([^<]+)</th>', html)
    assert groups[0] == "QuickMart Asia University" and len(groups) == len(set(groups)) == 5


def test_restock_flags_say_how_urgent(client):
    """Out of stock at 0, very low at half the reorder level or less, low up to the level."""
    p = page(client, "/restock")
    html = get_html(client, "/restock")
    expected = []
    for row in api(client, "/api/reports/restock-alerts")["rows"]:
        stock, level = row["in_stock"], row["reorder_level"]
        expected.append("Out of stock" if stock <= 0 else "Very low" if stock * 2 <= level else "Low")
    assert [r[0] for r in p.tables["restock-alerts"]] == expected
    counts = {word: expected.count(word) for word in ("Out of stock", "Very low", "Low")}
    assert counts == {"Out of stock": 2, "Very low": 13, "Low": 9}
    key = " ".join(re.search(r'<ul class="flag-key".*?</ul>', html, re.S).group(0).split())
    for number, words in [(2, "with nothing left"), (13, "at half the reorder level or less"),
                          (9, "at or below the reorder level")]:
        assert f"<strong>{number}</strong> {words}" in key
    for kind in ("out", "urgent", "low"):                      # a shape and a word, not only a color
        assert f'<tr data-row class="stock-{kind}">' in html
        assert re.search(rf'<span class="flag flag-{kind}"[^>]*><svg viewBox="0 0 16 16" aria-hidden="true">', html)


def test_profit_and_ranking_tables(client):
    p = page(client, "/reports")
    coffee = next(r for r in p.tables["profit-by-category"] if r[0] == "Coffee & Tea")
    assert coffee == ["Coffee & Tea", "153", "NT$8,435", "NT$2,556", "NT$5,879", "69.7%"]
    first = p.tables["employee-ranking"][0]
    assert first == ["1", "Huang Shu-Fen", "Cashier", "135", "NT$11,878", "NT$88.0"]
    baskets = [r[-1] for r in p.tables["employee-ranking"]]
    assert all(re.fullmatch(r"NT\$[\d,]+\.\d", b) for b in baskets), "always one decimal"


def test_time_of_day_grid_shows_each_winner(client):
    p = page(client, "/reports")
    q2 = api(client, "/api/reports/best-category-by-time")
    bands = ["1 Morning (06-10)", "2 Lunch (10-14)", "3 Afternoon (14-17)", "4 Evening (17-21)", "5 Night (21-06)"]
    stores = list(dict.fromkeys(r["store_name"] for r in q2["rows"]))
    expected = []
    for store in stores:
        cells = []
        for band in bands:
            winners = [r for r in q2["rows"] if r["store_name"] == store and r["time_band"] == band]
            cells.append(" ".join(f'{w["top_category"]} {w["units_sold"]} units' for w in winners) or "–")
        expected.append([store] + cells)
    assert p.tables["time-of-day-grid"] == expected
    assert expected[0][1:3] == ["Coffee & Tea 82 units", "Ready Meals 93 units"]


def test_time_of_day_grid_colors_follow_the_category(client):
    html = get_html(client, "/reports")
    grid = html.split('id="time-of-day-grid"')[1].split("</table>")[0]
    pairs = set(re.findall(r'swatch cat-(\w+)".*?class="winner-name">([^<]+)<', grid))
    colors = {}
    for color, name in pairs:
        colors.setdefault(unescape(name), set()).add(color)
    assert colors and all(len(c) == 1 for c in colors.values()), "one color per category"
    assert colors["Beverages"] == {"1"} and colors["Coffee & Tea"] == {"2"}


def test_pairs_and_suppliers_and_members(client):
    p = page(client, "/bought-together")
    assert p.tables["bought-together"][0] == ["1", "Rice Ball Tuna", "Tea Egg", "77"]
    p = page(client, "/suppliers-members")
    suppliers = {r[0]: r for r in p.tables["supplier-performance"]}
    assert suppliers["DailyNeeds Wholesale"] == ["DailyNeeds Wholesale", "9", "5.9", "33.3%", "498", "438", "12.0%"]
    assert all(re.fullmatch(r"\d+\.\d", r[2]) for r in suppliers.values()), "days always have one decimal"
    assert p.tables["top-members"][0] == ["1", "Liu Pei-Yu", "65", "NT$5,590", "NT$86", "Ready Meals"]


# ---------------------------------------------------------------- filters

def test_store_filter_on_restock(client):
    html = get_html(client, "/restock?store_id=3")
    p = Page(html)
    assert selected(p.selects["store_id"]) == ["3"]
    groups = re.findall(r'<tr class="group-row"><th[^>]*>([^<]+)</th>', html)
    assert set(groups) == {"QuickMart Fengjia"}
    report = api(client, "/api/reports/restock-alerts?store_id=3")
    assert len(p.tables["restock-alerts"]) == report["row_count"] and "AND ss.store_id = 3" in report["sql"]


def test_a_category_opens_to_its_products(client):
    """Profit by category: each category is a button; its products are rows under it,
    hidden until it is pressed, and they add up to the category's row."""
    html = get_html(client, "/reports")
    toggle = re.search(r'<button type="button" class="row-toggle" aria-expanded="false" data-opens="([^"]+)"\s+'
                       r'aria-controls="([^"]+)">Coffee &amp; Tea</button>', html)
    key, controls = toggle.groups()
    rows = re.findall(rf'<tr class="detail-row" id="([^"]+)" data-detail-of="{key}" hidden>\s*'
                      r'<th scope="row" class="detail-name">([^<]+)</th>\s*<td class="num">([\d,]+)</td>', html)
    assert [r[0] for r in rows] == controls.split()           # the button names the rows it opens
    assert sum(int(r[2].replace(",", "")) for r in rows) == 153  # Coffee & Tea at the first store: 153 sold
    assert rows[0][1] == "Iced Americano (L)"                 # the most profitable product first
    assert "Press a category to see its products." in html


def test_date_filters_keep_their_values(client):
    html = get_html(client, "/reports?start=2026-10-01&end=2026-10-31&store_id=2")
    assert 'name="start" value="2026-10-01"' in html and 'name="end" value="2026-10-31"' in html
    report = api(client, "/api/reports/profit-by-category?start=2026-10-01&end=2026-10-31&store_id=2")
    assert "'2026-10-01'" in report["sql"] and "'2026-11-01'" in report["sql"]
    assert len(Page(html).tables["profit-by-category"]) == report["row_count"]
    assert selected(Page(html).selects["store_id"]) == ["2"]


def test_no_date_after_today(client):
    """Nothing has happened after today (2026-11-30 in the tests), so the date fields stop
    there, and a later day says why it has no sales."""
    html = get_html(client, "/?day=2026-12-11")
    assert 'max="2026-11-30"' in html
    assert "Fri 11 Dec 2026 is after today, Mon 30 Nov 2026, so it has no sales yet." in unescape(html)
    assert "is after today" not in unescape(get_html(client, "/"))
    for path in ("/reports", "/restock", "/bought-together", "/suppliers-members"):
        dates = re.findall(r'<input type="date"[^>]*>', get_html(client, path))
        assert dates and all('max="2026-11-30"' in d for d in dates), path


def test_the_real_date_is_the_default(monkeypatch):
    from datetime import date, datetime, timedelta
    from db import app_now, app_today, today_is_fixed
    monkeypatch.setenv("APP_TODAY", "")
    assert not today_is_fixed() and app_today() == date.today()
    assert abs(datetime.now() - app_now()) < timedelta(seconds=5)
    monkeypatch.setenv("APP_TODAY", "2026-11-30")
    assert today_is_fixed() and app_today() == date(2026, 11, 30) and app_now().date() == date(2026, 11, 30)


def test_a_day_without_sales_offers_the_latest_day(client, monkeypatch):
    monkeypatch.setenv("APP_TODAY", "2026-12-11")      # eleven days after the sample data ends
    html = get_html(client, "/?store_id=2")
    assert "No sales on Fri 11 Dec 2026 yet at QuickMart Wufeng Center." in " ".join(unescape(html).split())
    assert "The latest were on Mon 30 Nov 2026." in unescape(html)
    assert 'href="/?store_id=2&amp;day=2026-11-30">Show Mon 30 Nov 2026</a>' in html
    assert 'id="day-live" data-live' in html                          # today keeps itself up to date
    assert 'href="/?store_id=2&amp;day=2026-12-10"' in html and "Next day" not in html


def test_a_past_day_steps_back_and_forward_and_stays_still(client):
    html = get_html(client, "/?day=2026-11-29")
    assert 'href="/?day=2026-11-28"' in html and 'href="/?day=2026-11-30"' in html
    assert 'id="day-live">' in html and "No sales on" not in html      # a past day doesn't refresh
    assert "data-live" not in get_html(client, "/restock?as_of=2026-11-29")
    assert 'id="restock-live" data-live' in get_html(client, "/restock")


@pytest.mark.parametrize("path, anchor", [("/reports?store_id=2", ""), ("/bought-together", ""),
                                          ("/suppliers-members", "#members")])
def test_quick_dates(client, path, anchor):
    html = unescape(get_html(client, path))
    links = re.findall(r'<a href="([^"]+)"( aria-current="true")?>([^<]+)</a>',
                       html[html.index('class="quick-dates"'):])[:4]
    keep = "store_id=2&" if "store_id" in path else ""
    base = path.split("?")[0]
    assert [(href, label) for href, _, label in links] == [
        (f"{base}?{keep}start=2026-11-24&end=2026-11-30{anchor}", "Last 7 days"),
        (f"{base}?{keep}start=2026-11-01&end=2026-11-30{anchor}", "This month"),
        (f"{base}?{keep}start=2026-10-01&end=2026-10-31{anchor}", "Last month"),
        (f"{base}?{keep}start=2026-01-01&end=2026-11-30{anchor}", "This year"),
    ]
    current = [label for _, mark, label in links if mark]
    assert current == ([] if base == "/bought-together" else ["This month"])  # Bought together: Oct-Nov


def test_number_filters(client):
    rows = page(client, "/bought-together?min_times=60").tables["bought-together"]
    assert rows and all(int(r[-1]) >= 60 for r in rows)
    assert len(page(client, "/bought-together?limit=3").tables["bought-together"]) == 3
    assert len(page(client, "/suppliers-members?limit=4").tables["top-members"]) == 4


def test_filters_with_no_rows_say_so(client):
    html = get_html(client, "/bought-together?min_times=1000")
    assert "No pair was bought together that often. Try a lower number." in html
    assert Page(html).tables["bought-together"] == []
    html = get_html(client, "/reports?start=2026-12-01&end=2026-12-31")
    assert html.count("No rows for these filters.") == 2  # profit, employee ranking
    assert '<p class="empty-box">No sales for these filters.</p>' in html
    assert 'id="time-of-day-grid"' not in html
    html = get_html(client, "/suppliers-members?start=2026-12-01&end=2026-12-31")
    assert "No member bought anything in these dates." in html
    assert Page(html).tables["top-members"] == []


# ---------------------------------------------------------------- dashboard

def test_dashboard_tiles_add_up_the_stores(client):
    html = get_html(client, "/")
    totals = api(client, "/api/dashboard")["totals"]["rows"]
    tiles = dict(re.findall(r'data-total="(\w+)">([^<]+)<', html))
    assert tiles["checkouts"] == f'{sum(r["checkouts"] for r in totals):,}'
    assert tiles["units"] == f'{sum(r["units_sold"] for r in totals):,}'
    assert tiles["revenue"] == f'NT${sum(r["revenue"] for r in totals):,.0f}'
    assert tiles["profit"] == f'NT${sum(r["profit"] for r in totals):,.0f}'
    assert len(Page(html).tables["store-totals"]) == 5


def test_dashboard_chart(client):
    html = get_html(client, "/")
    by_hour = {r["hour"]: r for r in api(client, "/api/dashboard")["by_hour"]["rows"]}
    columns = re.findall(r'<g class="col[^"]*"[^>]*?data-tip-value="([^"]+)"\s+data-tip-label="([^"]+)"', html)
    assert len(columns) == 24, "one column per hour, empty hours included"
    assert html.count('role="img" tabindex="0"') == 1, "the chart is one Tab stop; arrow keys move within it"
    assert html.count('role="img" tabindex="-1"') == 23
    peak_hour = max(by_hour, key=lambda h: (by_hour[h]["revenue"], -h))
    peak = by_hour[peak_hour]
    assert columns[peak_hour][0] == f'NT${peak["revenue"]:,.0f}'
    assert unescape(columns[peak_hour][1]).startswith(f"{peak_hour:02d}:00–{(peak_hour + 1) % 24:02d}:00")
    assert html.count('class="peak-label"') == 1
    # The table view lists the same 24 hours.
    table = html.split('class="table-view"')[1].split("</table>")[0]
    assert table.count("<tr><td>") == 24


def test_dashboard_store_filter_and_empty_day(client):
    p = page(client, "/?store_id=3")
    assert [r[0] for r in p.tables["store-totals"]] == ["QuickMart Fengjia"]
    html = get_html(client, "/?day=2026-12-25")
    assert "No sales on this day" in html
    assert "<svg" not in html.split('id="by-hour"')[1].split("</section>")[0]


# ---------------------------------------------------------------- checkout page

def test_checkout_page_lists_the_stores_products(client):
    p = page(client, "/checkout")
    products = api(client, "/api/stores/1/products")["rows"]
    assert len(p.products) == len(products) == 60
    by_id = {int(r["data-id"]): r for r in p.products}
    for product in products:
        row = by_id[product["product_id"]]
        assert row["data-name"] == product["product_name"]
        assert int(row["data-stock"]) == product["in_stock"]
        assert float(row["data-price"]) == float(product["unit_price"])
    assert selected(p.selects["store_id"]) == ["1"]
    cashiers = [o["value"] for o in p.selects["employee_id"]]
    assert cashiers == [str(e["employee_id"]) for e in api(client, "/api/stores/1/employees")["rows"]]
    assert p.selects["member_id"][0]["value"] == "" and len(p.selects["member_id"]) == 101


def test_checkout_page_can_scan_barcodes(client):
    """checkout.js adds a product when its whole barcode is scanned (13 digits and Enter), so
    every row carries its barcode, and no two rows have the same one (UNIQUE in schema.sql)."""
    html = get_html(client, "/checkout")
    barcodes = [r["data-barcode"] for r in Page(html).products]
    assert len(barcodes) == len(set(barcodes)) == 60
    assert all(re.fullmatch(r"\d{13}", b) for b in barcodes)
    assert 'id="product-search"' in html and "data-scan-status" in html
    assert "Scan a barcode, or press + to add a product." in html


def test_checkout_page_for_another_store(client):
    html = get_html(client, "/checkout?store_id=4")
    assert 'data-store-id="4"' in html and 'data-api="/api/checkout"' in html
    assert selected(Page(html).selects["store_id"]) == ["4"]
    assert 'href="/restock?store_id=4"' in html


@pytest.mark.usefixtures("reset_db")
def test_sale_shows_up_on_the_pages(client):
    """The demo: sell 10 Green Tea at store 1, and the pages show the new stock."""
    def green_tea_row(url):
        return next(r for r in page(client, url).tables["restock-alerts"] if r[1] == "Green Tea 600ml")

    def tile(name):
        return re.search(rf'data-total="{name}">([^<]+)<', get_html(client, "/")).group(1)

    with pytest.raises(StopIteration):
        green_tea_row("/restock?store_id=1")
    revenue_before = tile("revenue")
    res = client.post("/api/checkout", json={
        "store_id": 1, "employee_id": 3, "member_id": None, "payment_method": "Cash",
        "items": [{"product_id": GREEN_TEA, "quantity": 10}]})
    assert res.status_code == 201, res.get_json()
    assert res.get_json()["total"] == 250

    assert green_tea_row("/restock?store_id=1")[:4] == ["Low", "Green Tea 600ml", "22", "24"]
    row = next(r for r in page(client, "/checkout").products if r["data-id"] == str(GREEN_TEA))
    assert row["data-stock"] == "22"
    before = int(revenue_before.removeprefix("NT$").replace(",", ""))
    assert tile("revenue") == f"NT${before + 250:,}"


@pytest.mark.usefixtures("reset_db")
def test_names_are_escaped(client, conn):
    with conn.cursor() as cur:
        cur.execute("UPDATE Member SET name = %s WHERE member_id = 1", ('<b>Bold</b> & "Co"',))
    html = get_html(client, "/checkout")
    assert "<b>Bold</b>" not in html
    assert "&lt;b&gt;Bold&lt;/b&gt; &amp; &#34;Co&#34;" in html


# ---------------------------------------------------------------- errors

@pytest.mark.parametrize("url, status, message", [
    ("/nope", 404, "Not found"),
    ("/restock?store_id=99", 404, "There is no store 99."),
    ("/checkout?store_id=99", 404, "There is no store 99."),
    ("/restock?as_of=yesterday", 400, '"as_of" must be a date like 2026-11-30.'),
    ("/reports?start=2026-11-30&end=2026-11-01", 400, "start"),
    ("/bought-together?limit=0", 400, "limit"),
    ("/suppliers-members?limit=abc", 400, "limit"),
])
def test_page_errors_are_html(client, url, status, message):
    html = unescape(get_html(client, url, status))
    assert message in html
    assert f"Error {status}" in html and 'href="/"' in html
    assert "Show SQL" not in html


def test_api_errors_stay_json(client):
    for url, status in [("/api/nope", 404), ("/api/reports/restock-alerts?as_of=yesterday", 400),
                        ("/api/stores/99/products", 404), ("/api/stores/99/employees", 404)]:
        res = client.get(url)
        assert res.status_code == status and res.is_json and res.get_json()["error"]


def test_wrong_method_is_405(client):
    res = client.post("/restock")
    assert res.status_code == 405 and res.mimetype == "text/html"
    assert client.get("/api/checkout").status_code == 405


def test_database_down(client, monkeypatch):
    monkeypatch.setenv("DB_PORT", "1")  # nothing listens there
    html = unescape(get_html(client, "/restock", 503))
    assert "Can't reach the database" in html and "Try again" in html and "webapp/.env" in html
    res = client.get("/api/stores")
    assert res.status_code == 503 and "webapp/.env" in res.get_json()["error"]


def test_staff_forms_need_the_form_secret(client):
    assert client.post("/online-orders/3/ready").status_code == 400
    assert client.post("/customer-service/101", data={"employee_id": "1", "body": "Hi"}).status_code == 400


def test_staff_forms_send_the_form_secret(client):
    for url, forms in [("/online-orders", 'action="/online-orders/'), ("/customer-service?customer_id=101", 'id="reply"')]:
        html = get_html(client, url)
        assert forms in html, url
        for form in re.findall(r'<form\b[^>]*method="post".*?</form>', html, re.S):
            assert 'name="csrf_token"' in form, form[:120]


def test_static_files(client):
    for url in ["/static/style.css", "/static/app.js", "/static/checkout.js", "/static/favicon.svg"]:
        res = client.get(url)
        assert res.status_code == 200 and res.data, url
        res.close()
