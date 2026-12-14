"""The report queries behind the webpage.

Q1-Q8 are the same queries as queries/queries.sql. The only changes are that the fixed
dates, the store and the limits became parameters (%(name)s), so the page can change them.
With the default parameters each one returns exactly the same rows as queries.sql
(tests/test_reports.py checks this).

Every function returns the result of db.run_query() plus the query number, a title and
the parameters used. The JSON API returns all of it, SQL included.
"""
from datetime import timedelta

from db import run_query, sales_end


def _store_filter(alias, store_id):
    # Only fixed text goes into the SQL here; the store id itself stays a parameter.
    return f"AND {alias}.store_id = %(store_id)s" if store_id else ""


def _report(conn, query_id, title, sql, params):
    result = run_query(conn, sql, params)
    shown = {k: (str(v) if hasattr(v, "isoformat") else v) for k, v in params.items()}
    return {"query": query_id, "title": title, "params": shown, **result}


def _day_range(start, end):
    """Inclusive dates -> the half-open range the SQL uses: start <= sale_time < end + 1 day.
    The end stops at now (db.sales_end): a sale whose time hasn't come yet doesn't count."""
    return {"start": start, "end": sales_end(end)}


# ---------------------------------------------------------------- default periods

def this_month(today):
    """1st of the month up to today. With the sample data: 2026-11-01 to 2026-11-30."""
    return today.replace(day=1), today


def this_and_last_month(today):
    """1st of last month up to today. With the sample data: 2026-10-01 to 2026-11-30."""
    first_of_this = today.replace(day=1)
    return (first_of_this - timedelta(days=1)).replace(day=1), today


def quick_dates(today):
    """The Quick dates links above a report: (label, start, end), both days included."""
    first_of_this = today.replace(day=1)
    last_of_last = first_of_this - timedelta(days=1)
    return [
        ("Last 7 days", today - timedelta(days=6), today),
        ("This month", first_of_this, today),
        ("Last month", last_of_last.replace(day=1), last_of_last),
        ("This year", today.replace(month=1, day=1), today),
    ]


def latest_sale_day(conn, up_to, store_id=None):
    """The last day with a sale, on or before up_to (at one store, or any). None if there's none.
    The dashboard offers it when the day it shows has no sales."""
    at_store = "\n  AND store_id = %(store_id)s" if store_id else ""
    rows = run_query(conn, f"""
SELECT DATE(MAX(sale_time)) AS day
FROM Sale
WHERE sale_time < %(end)s{at_store}""", {"end": sales_end(up_to), "store_id": store_id})["rows"]
    return rows[0]["day"]


# ---------------------------------------------------------------- Q1-Q8

def restock_alerts(conn, as_of, store_id=None):
    """Q1. Products at or below their reorder level, with last week's sales and an order suggestion."""
    sql = f"""
SELECT st.store_name,
       p.product_name,
       ss.quantity                          AS in_stock,
       ss.reorder_level,
       COALESCE(recent.units_7d, 0)         AS sold_last_7_days,
       sp.supplier_name,
       sp.phone                             AS supplier_phone,
       GREATEST(ss.reorder_level * 2 + COALESCE(recent.units_7d, 0) - ss.quantity, 0)
                                            AS suggested_order_qty
FROM Store_Stock ss
JOIN Store    st ON st.store_id    = ss.store_id
JOIN Product  p  ON p.product_id   = ss.product_id
JOIN Supplier sp ON sp.supplier_id = p.supplier_id
LEFT JOIN (
        SELECT s.store_id, si.product_id, SUM(si.quantity) AS units_7d
        FROM Sale s
        JOIN Sale_Item si ON si.sale_id = s.sale_id
        WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
        GROUP BY s.store_id, si.product_id
     ) recent ON recent.store_id = ss.store_id AND recent.product_id = ss.product_id
WHERE ss.quantity <= ss.reorder_level
  {_store_filter("ss", store_id)}
ORDER BY st.store_name, sold_last_7_days DESC"""
    params = _day_range(as_of - timedelta(days=6), as_of) | {"store_id": store_id}
    return _report(conn, "Q1", "Restock alert", sql, params)


def best_category_by_time(conn, start, end, store_id=None):
    """Q2. The best-selling category at each store in each part of the day."""
    sql = f"""
WITH band_sales AS (
    SELECT st.store_name,
           CASE
               WHEN HOUR(s.sale_time) BETWEEN 6  AND 9  THEN '1 Morning (06-10)'
               WHEN HOUR(s.sale_time) BETWEEN 10 AND 13 THEN '2 Lunch (10-14)'
               WHEN HOUR(s.sale_time) BETWEEN 14 AND 16 THEN '3 Afternoon (14-17)'
               WHEN HOUR(s.sale_time) BETWEEN 17 AND 20 THEN '4 Evening (17-21)'
               ELSE '5 Night (21-06)'
           END                       AS time_band,
           c.category_name,
           SUM(si.quantity)          AS units_sold
    FROM Sale s
    JOIN Store     st ON st.store_id    = s.store_id
    JOIN Sale_Item si ON si.sale_id     = s.sale_id
    JOIN Product   p  ON p.product_id   = si.product_id
    JOIN Category  c  ON c.category_id  = p.category_id
    WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
      {_store_filter("s", store_id)}
    GROUP BY st.store_name, time_band, c.category_name
),
ranked AS (
    SELECT band_sales.*,
           RANK() OVER (PARTITION BY store_name, time_band ORDER BY units_sold DESC) AS rnk
    FROM band_sales
)
SELECT store_name, time_band, category_name AS top_category, units_sold
FROM ranked
WHERE rnk = 1
ORDER BY store_name, time_band"""
    params = _day_range(start, end) | {"store_id": store_id}
    return _report(conn, "Q2", "Best-selling category by time of day", sql, params)


def profit_by_category(conn, start, end, store_id=None):
    """Q3. Revenue, cost, profit and margin per category at each store."""
    sql = f"""
SELECT st.store_name,
       c.category_name,
       SUM(si.quantity)                                          AS units_sold,
       SUM(si.quantity * si.unit_price)                          AS revenue,
       SUM(si.quantity * p.unit_cost)                            AS cost,
       SUM(si.quantity * (si.unit_price - p.unit_cost))          AS profit,
       ROUND(100 * SUM(si.quantity * (si.unit_price - p.unit_cost))
                 / SUM(si.quantity * si.unit_price), 1)          AS margin_pct
FROM Sale s
JOIN Store     st ON st.store_id   = s.store_id
JOIN Sale_Item si ON si.sale_id    = s.sale_id
JOIN Product   p  ON p.product_id  = si.product_id
JOIN Category  c  ON c.category_id = p.category_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
  {_store_filter("s", store_id)}
GROUP BY st.store_name, c.category_name
ORDER BY st.store_name, profit DESC"""
    params = _day_range(start, end) | {"store_id": store_id}
    return _report(conn, "Q3", "Profit by category and store", sql, params)


def profit_by_product(conn, start, end, store_id=None):
    """Q3 in detail: the same numbers for each product, so a category can be opened to see
    which of its products make the profit. Adding up a category's products gives its Q3 row."""
    sql = f"""
SELECT st.store_name,
       c.category_name,
       p.product_name,
       SUM(si.quantity)                                          AS units_sold,
       SUM(si.quantity * si.unit_price)                          AS revenue,
       SUM(si.quantity * p.unit_cost)                            AS cost,
       SUM(si.quantity * (si.unit_price - p.unit_cost))          AS profit,
       ROUND(100 * SUM(si.quantity * (si.unit_price - p.unit_cost))
                 / SUM(si.quantity * si.unit_price), 1)          AS margin_pct
FROM Sale s
JOIN Store     st ON st.store_id   = s.store_id
JOIN Sale_Item si ON si.sale_id    = s.sale_id
JOIN Product   p  ON p.product_id  = si.product_id
JOIN Category  c  ON c.category_id = p.category_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
  {_store_filter("s", store_id)}
GROUP BY st.store_name, c.category_name, p.product_id, p.product_name
ORDER BY st.store_name, c.category_name, profit DESC, p.product_name"""
    params = _day_range(start, end) | {"store_id": store_id}
    return _report(conn, "Q3 detail", "Profit by product, within each category", sql, params)


def bought_together(conn, start, end, min_times=20, limit=10):
    """Q4. Product pairs that appear in the same checkout most often."""
    sql = """
SELECT pa.product_name            AS product_a,
       pb.product_name            AS product_b,
       COUNT(*)                   AS times_together
FROM Sale s
JOIN Sale_Item a  ON a.sale_id = s.sale_id
JOIN Sale_Item b  ON b.sale_id = s.sale_id
                 AND a.product_id < b.product_id          -- each pair once, no self-pairs
JOIN Product   pa ON pa.product_id = a.product_id
JOIN Product   pb ON pb.product_id = b.product_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY pa.product_name, pb.product_name
HAVING COUNT(*) >= %(min_times)s
ORDER BY times_together DESC
LIMIT %(limit)s"""
    params = _day_range(start, end) | {"min_times": min_times, "limit": limit}
    return _report(conn, "Q4", "Products bought together", sql, params)


def supplier_performance(conn):
    """Q5. How often each supplier is late, by how many days, and how much it short-ships."""
    sql = """
SELECT sp.supplier_name,
       COUNT(*)                                                   AS orders_received,
       ROUND(AVG(o.days_to_deliver), 1)                           AS avg_days_to_deliver,
       ROUND(100 * AVG(o.is_late), 1)                             AS late_pct,
       SUM(o.units_ordered)                                       AS units_ordered,
       SUM(o.units_received)                                      AS units_received,
       ROUND(100 * (1 - SUM(o.units_received) / SUM(o.units_ordered)), 1) AS short_pct
FROM Supplier sp
JOIN (
        SELECT ro.restock_id,
               ro.supplier_id,
               DATEDIFF(ro.received_at, ro.ordered_at)              AS days_to_deliver,
               DATE(ro.received_at) > DATE(ro.expected_at)          AS is_late,
               SUM(ri.quantity_ordered)                             AS units_ordered,
               SUM(ri.quantity_received)                            AS units_received
        FROM Restock_Order ro
        JOIN Restock_Item  ri ON ri.restock_id = ro.restock_id
        WHERE ro.status = 'Received'
        GROUP BY ro.restock_id, ro.supplier_id, ro.received_at, ro.ordered_at, ro.expected_at
     ) o ON o.supplier_id = sp.supplier_id
GROUP BY sp.supplier_id, sp.supplier_name
ORDER BY late_pct DESC, short_pct DESC"""
    return _report(conn, "Q5", "Supplier delivery performance", sql, {})


def top_members(conn, start, end, limit=10):
    """Q6. The members who spent the most, with each one's favorite category."""
    sql = """
WITH member_spend AS (
    SELECT m.member_id, m.name,
           COUNT(DISTINCT s.sale_id)          AS visits,
           SUM(si.quantity * si.unit_price)   AS total_spent
    FROM Member m
    JOIN Sale      s  ON s.member_id = m.member_id
    JOIN Sale_Item si ON si.sale_id  = s.sale_id
    WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
    GROUP BY m.member_id, m.name
),
member_category AS (
    SELECT s.member_id, c.category_name,
           SUM(si.quantity * si.unit_price) AS spent,
           ROW_NUMBER() OVER (PARTITION BY s.member_id
                              ORDER BY SUM(si.quantity * si.unit_price) DESC) AS rn
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id    = s.sale_id
    JOIN Product   p  ON p.product_id  = si.product_id
    JOIN Category  c  ON c.category_id = p.category_id
    WHERE s.member_id IS NOT NULL
      AND s.sale_time >= %(start)s AND s.sale_time < %(end)s
    GROUP BY s.member_id, c.category_name
)
SELECT ms.name, ms.visits, ms.total_spent,
       ROUND(ms.total_spent / ms.visits, 0) AS avg_per_visit,
       mc.category_name                     AS favorite_category
FROM member_spend ms
JOIN member_category mc ON mc.member_id = ms.member_id AND mc.rn = 1
ORDER BY ms.total_spent DESC
LIMIT %(limit)s"""
    params = _day_range(start, end) | {"limit": limit}
    return _report(conn, "Q6", "Top members and their favorite category", sql, params)


def employee_ranking(conn, start, end, store_id=None):
    """Q7. Employees ranked by the revenue they rang up, within each store."""
    sql = f"""
SELECT st.store_name,
       e.name                                            AS employee,
       e.position,
       COUNT(DISTINCT s.sale_id)                         AS checkouts,
       SUM(si.quantity * si.unit_price)                  AS revenue,
       ROUND(SUM(si.quantity * si.unit_price)
             / COUNT(DISTINCT s.sale_id), 1)             AS avg_basket,
       RANK() OVER (PARTITION BY st.store_id
                    ORDER BY SUM(si.quantity * si.unit_price) DESC) AS rank_in_store
FROM Employee e
JOIN Store     st ON st.store_id = e.store_id
JOIN Sale      s  ON s.employee_id = e.employee_id
JOIN Sale_Item si ON si.sale_id    = s.sale_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
  {_store_filter("e", store_id)}
GROUP BY st.store_id, st.store_name, e.employee_id, e.name, e.position
ORDER BY st.store_name, rank_in_store"""
    params = _day_range(start, end) | {"store_id": store_id}
    return _report(conn, "Q7", "Employee ranking within each store", sql, params)


def slow_moving_stock(conn, as_of, store_id=None, max_units=2, limit=15):
    """Q8. Stock that sold max_units or fewer in the last 30 days, and the money tied up in it."""
    sql = f"""
SELECT st.store_name,
       p.product_name,
       c.category_name,
       ss.quantity                              AS in_stock,
       COALESCE(sold.units_30d, 0)              AS sold_last_30_days,
       ss.quantity * p.unit_cost                AS money_tied_up
FROM Store_Stock ss
JOIN Store    st ON st.store_id   = ss.store_id
JOIN Product  p  ON p.product_id  = ss.product_id
JOIN Category c  ON c.category_id = p.category_id
LEFT JOIN (
        SELECT s.store_id, si.product_id, SUM(si.quantity) AS units_30d
        FROM Sale s
        JOIN Sale_Item si ON si.sale_id = s.sale_id
        WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
        GROUP BY s.store_id, si.product_id
     ) sold ON sold.store_id = ss.store_id AND sold.product_id = ss.product_id
WHERE ss.quantity > 0
  AND COALESCE(sold.units_30d, 0) <= %(max_units)s
  {_store_filter("ss", store_id)}
ORDER BY money_tied_up DESC
LIMIT %(limit)s"""
    params = (_day_range(as_of - timedelta(days=29), as_of)
              | {"store_id": store_id, "max_units": max_units, "limit": limit})
    return _report(conn, "Q8", "Slow-moving stock", sql, params)


# ---------------------------------------------------------------- dashboard

def dashboard(conn, day, store_id=None):
    """One day's checkouts, revenue and profit per store, plus sales by hour.
    With a store_id, both parts cover only that store.

    LEFT JOINs keep a store that sold nothing that day (it shows 0 instead of disappearing).
    """
    store_where = "WHERE st.store_id = %(store_id)s" if store_id else ""
    totals_sql = f"""
SELECT st.store_id,
       st.store_name,
       COUNT(DISTINCT s.sale_id)                                      AS checkouts,
       COALESCE(SUM(si.quantity), 0)                                  AS units_sold,
       COALESCE(SUM(si.quantity * si.unit_price), 0)                  AS revenue,
       COALESCE(SUM(si.quantity * (si.unit_price - p.unit_cost)), 0)  AS profit
FROM Store st
LEFT JOIN Sale      s  ON s.store_id    = st.store_id
                      AND s.sale_time >= %(start)s AND s.sale_time < %(end)s
LEFT JOIN Sale_Item si ON si.sale_id    = s.sale_id
LEFT JOIN Product   p  ON p.product_id  = si.product_id
{store_where}
GROUP BY st.store_id, st.store_name
ORDER BY st.store_id"""
    by_hour_sql = f"""
SELECT HOUR(s.sale_time)                 AS hour,
       COUNT(DISTINCT s.sale_id)         AS checkouts,
       SUM(si.quantity * si.unit_price)  AS revenue
FROM Sale s
JOIN Sale_Item si ON si.sale_id = s.sale_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
  {_store_filter("s", store_id)}
GROUP BY HOUR(s.sale_time)
ORDER BY hour"""
    params = _day_range(day, day) | {"store_id": store_id}
    return {
        "day": day.isoformat(),
        "totals": _report(conn, "Dashboard", "Sales per store", totals_sql, params),
        "by_hour": _report(conn, "Dashboard", "Sales by hour", by_hour_sql, params),
    }


# ---------------------------------------------------------------- lists for the checkout form

def stores(conn):
    return run_query(conn, """
SELECT store_id, store_name, district, open_24h
FROM Store
ORDER BY store_id""")


def categories(conn):
    return run_query(conn, """
SELECT category_id, category_name
FROM Category
ORDER BY category_id""")


def employees(conn, store_id):
    return run_query(conn, """
SELECT employee_id, name, position
FROM Employee
WHERE store_id = %(store_id)s
ORDER BY FIELD(position, 'Cashier', 'Shift Lead', 'Store Manager'), name""",
                     {"store_id": store_id})


def store_products(conn, store_id):
    return run_query(conn, """
SELECT p.product_id, p.product_name, c.category_name, p.barcode, p.unit_price,
       ss.quantity AS in_stock, ss.reorder_level
FROM Store_Stock ss
JOIN Product  p ON p.product_id  = ss.product_id
JOIN Category c ON c.category_id = p.category_id
WHERE ss.store_id = %(store_id)s
ORDER BY c.category_name, p.product_name""", {"store_id": store_id})


def members(conn, search=None):
    if search:
        return run_query(conn, """
SELECT member_id, name, phone
FROM Member
WHERE name LIKE %(pattern)s OR phone LIKE %(pattern)s
ORDER BY name
LIMIT 20""", {"pattern": f"%{search}%"})
    return run_query(conn, """
SELECT member_id, name, phone
FROM Member
ORDER BY name""")


# ---------------------------------------------------------------- the Inventory page

def inventory(conn, store_id, search=None):
    """The Inventory page: every product a store sells, with what it costs, what it sells
    for, the profit on one, and the stock. value_at_cost and value_at_price are what that
    stock is worth (for the totals at the top of the page). search: part of the product's
    name or its barcode."""
    search_filter = """
  AND (p.product_name LIKE %(pattern)s OR p.barcode LIKE %(pattern)s)""" if search else ""
    sql = f"""
SELECT p.product_id,
       c.category_name,
       p.product_name,
       p.barcode,
       p.unit_cost,
       p.unit_price,
       p.unit_price - p.unit_cost                  AS unit_profit,
       ROUND(100 * (p.unit_price - p.unit_cost) / NULLIF(p.unit_price, 0), 1)
                                                   AS margin_pct,
       ss.quantity                                 AS in_stock,
       ss.reorder_level,
       ss.quantity * p.unit_cost                   AS value_at_cost,
       ss.quantity * p.unit_price                  AS value_at_price
FROM Store_Stock ss
JOIN Product  p ON p.product_id  = ss.product_id
JOIN Category c ON c.category_id = p.category_id
WHERE ss.store_id = %(store_id)s{search_filter}
ORDER BY c.category_name, p.product_name"""
    params = {"store_id": store_id}
    if search:
        # A % or _ typed in the search box means itself, not "anything".
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params["pattern"] = f"%{escaped}%"
    return _report(conn, "Inventory", "Cost, price and stock", sql, params)
