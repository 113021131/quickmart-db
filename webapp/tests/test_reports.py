"""The report endpoints. The main check: with the default parameters, each webpage query
returns exactly the same rows as the original query in queries/queries.sql."""
import pytest

import db
import reports
from datetime import date

TODAY = date(2026, 11, 30)
NOVEMBER = (date(2026, 11, 1), TODAY)
OCT_NOV = (date(2026, 10, 1), TODAY)

# The app's version of each query, called with the defaults the API uses.
APP_VERSIONS = {
    "Q1": lambda c: reports.restock_alerts(c, TODAY),
    "Q2": lambda c: reports.best_category_by_time(c, *NOVEMBER),
    "Q3": lambda c: reports.profit_by_category(c, *NOVEMBER),
    "Q4": lambda c: reports.bought_together(c, *OCT_NOV),
    "Q5": lambda c: reports.supplier_performance(c),
    "Q6": lambda c: reports.top_members(c, *NOVEMBER),
    "Q7": lambda c: reports.employee_ranking(c, *NOVEMBER),
    "Q8": lambda c: reports.slow_moving_stock(c, TODAY),
}


def original_queries():
    statements = db.read_statements(db.REPO_DIR / "queries" / "queries.sql")
    statements = [s for s in statements if not s.strip().upper().startswith("USE ")]
    assert len(statements) == 8, "queries.sql should hold Q1-Q8"
    return dict(zip(APP_VERSIONS, statements))


@pytest.mark.parametrize("query_id", list(APP_VERSIONS))
def test_same_rows_as_queries_sql(conn, query_id):
    original = db.run_query(conn, original_queries()[query_id])
    ours = APP_VERSIONS[query_id](conn)
    assert ours["query"] == query_id
    assert ours["columns"] == original["columns"]
    assert ours["rows"] == original["rows"]
    assert ours["row_count"] > 0


def test_row_counts_match_docs(conn):
    # docs/queries.md: Q1 has 24 rows, Q4 shows 10 pairs, Q5 has all 7 suppliers.
    assert reports.restock_alerts(conn, TODAY)["row_count"] == 24
    assert reports.bought_together(conn, *OCT_NOV)["row_count"] == 10
    assert reports.supplier_performance(conn)["row_count"] == 7
    top_pair = reports.bought_together(conn, *OCT_NOV)["rows"][0]
    assert (top_pair["product_a"], top_pair["product_b"], top_pair["times_together"]) == \
        ("Rice Ball Tuna", "Tea Egg", 77)


ENDPOINTS = [
    "/api/reports/restock-alerts",
    "/api/reports/best-category-by-time",
    "/api/reports/profit-by-category",
    "/api/reports/bought-together",
    "/api/reports/supplier-performance",
    "/api/reports/top-members",
    "/api/reports/employee-ranking",
    "/api/reports/slow-moving-stock",
]


@pytest.mark.parametrize("url", ENDPOINTS)
def test_endpoint_returns_rows_and_sql(client, url):
    res = client.get(url)
    assert res.status_code == 200, res.get_json()
    body = res.get_json()
    assert body["row_count"] == len(body["rows"]) > 0
    assert body["sql"].lstrip().startswith(("SELECT", "WITH"))
    assert "%(" not in body["sql"], "the shown SQL should have the values filled in"
    assert list(body["rows"][0]) == body["columns"], "row keys keep the SELECT order"


def test_shown_sql_has_the_dates_filled_in(client):
    body = client.get("/api/reports/restock-alerts").get_json()
    assert "s.sale_time >= '2026-11-24' AND s.sale_time < '2026-12-01'" in body["sql"]
    assert body["params"]["start"] == "2026-11-24"


@pytest.mark.parametrize("url", [
    "/api/reports/restock-alerts?store_id=3",
    "/api/reports/best-category-by-time?store_id=3",
    "/api/reports/profit-by-category?store_id=3",
    "/api/reports/employee-ranking?store_id=3",
    "/api/reports/slow-moving-stock?store_id=3",
])
def test_store_filter(client, url):
    body = client.get(url).get_json()
    assert body["rows"]
    assert {r["store_name"] for r in body["rows"]} == {"QuickMart Fengjia"}


def test_date_range_changes_result(client):
    october = client.get("/api/reports/profit-by-category?start=2026-10-01&end=2026-10-31&store_id=1").get_json()
    november = client.get("/api/reports/profit-by-category?store_id=1").get_json()
    assert "'2026-10-01'" in october["sql"] and "'2026-11-01'" in october["sql"]
    assert october["rows"] != november["rows"]


def test_only_end_given_uses_that_month(client):
    body = client.get("/api/reports/top-members?end=2026-10-31").get_json()
    assert body["params"]["start"] == "2026-10-01"


def test_profit_figures_match_docs(client):
    rows = client.get("/api/reports/profit-by-category?store_id=1").get_json()["rows"]
    coffee = next(r for r in rows if r["category_name"] == "Coffee & Tea")
    assert coffee == {"store_name": "QuickMart Asia University", "category_name": "Coffee & Tea",
                      "units_sold": 153, "revenue": 8435, "cost": 2556, "profit": 5879,
                      "margin_pct": 69.7}


@pytest.mark.parametrize("url", [
    "/api/reports/profit-by-category?start=2026-11-30&end=2026-11-01",
    "/api/reports/profit-by-category?start=30/11/2026",
    "/api/reports/restock-alerts?store_id=abc",
    "/api/reports/restock-alerts?store_id=0",
    "/api/reports/top-members?limit=5000",
])
def test_bad_parameters_get_400(client, url):
    res = client.get(url)
    assert res.status_code == 400
    assert "error" in res.get_json()


def test_dashboard(client):
    body = client.get("/api/dashboard").get_json()
    assert body["day"] == "2026-11-30"
    totals = body["totals"]["rows"]
    assert len(totals) == 5, "every store appears, even with no sales"
    assert sum(r["checkouts"] for r in totals) > 0
    by_hour = body["by_hour"]["rows"]
    assert sum(r["checkouts"] for r in by_hour) == sum(r["checkouts"] for r in totals)


def test_dashboard_store_filter(client):
    everyone = client.get("/api/dashboard").get_json()
    body = client.get("/api/dashboard?store_id=3").get_json()
    assert [r["store_name"] for r in body["totals"]["rows"]] == ["QuickMart Fengjia"]
    fengjia = next(r for r in everyone["totals"]["rows"] if r["store_name"] == "QuickMart Fengjia")
    assert body["totals"]["rows"][0] == fengjia
    assert sum(r["checkouts"] for r in body["by_hour"]["rows"]) == fengjia["checkouts"]


def test_dashboard_day_without_sales_shows_zeros(client):
    body = client.get("/api/dashboard?day=2026-12-25").get_json()
    assert [r["revenue"] for r in body["totals"]["rows"]] == [0, 0, 0, 0, 0]
    assert body["by_hour"]["rows"] == []


def test_checkout_form_lists(client):
    assert len(client.get("/api/stores").get_json()["rows"]) == 5
    employees = client.get("/api/stores/1/employees").get_json()["rows"]
    assert len(employees) == 4 and employees[0]["position"] == "Cashier"
    products = client.get("/api/stores/1/products").get_json()["rows"]
    assert len(products) == 60 and {"in_stock", "unit_price"} <= set(products[0])
    assert len(client.get("/api/members").get_json()["rows"]) == 100
    found = client.get("/api/members?q=Chen").get_json()["rows"]
    assert found and all("Chen" in m["name"] or "Chen" in m["phone"] for m in found)
    assert "Cash" in client.get("/api/payment-methods").get_json()["payment_methods"]


@pytest.mark.parametrize("query", ["", "?store_id=2", "?start=2026-10-01&end=2026-10-31"])
def test_products_add_up_to_their_category(client, query):
    """The detail rows on the Reports page: a category's products add up to its Q3 row."""
    categories = client.get(f"/api/reports/profit-by-category{query}").get_json()["rows"]
    products = client.get(f"/api/reports/profit-by-product{query}").get_json()["rows"]
    sums = {}
    for p in products:
        total = sums.setdefault((p["store_name"], p["category_name"]), [0, 0, 0, 0])
        for i, key in enumerate(["units_sold", "revenue", "cost", "profit"]):
            total[i] += float(p[key])
    assert len(sums) == len(categories)
    for c in categories:
        got = sums[(c["store_name"], c["category_name"])]
        assert [round(v, 2) for v in got] == [float(c[k]) for k in ["units_sold", "revenue", "cost", "profit"]]


def test_api_index_lists_the_endpoints(client):
    body = client.get("/api").get_json()
    assert "/api/checkout" in str(body) and "/api/reports/restock-alerts" in str(body)


def test_health(client):
    body = client.get("/api/health").get_json()
    assert body["ok"] and body["database"] == "quickmart_test" and body["today"] == "2026-11-30"
