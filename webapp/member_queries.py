"""The SQL behind the member's screens in the customer app (membership.py, and the member
card and picks on customer.py's home screen): one member's card, points, receipts, stores.

Every query is limited to the signed-in member with WHERE ... member_id = %(member_id)s,
so a member can only ever see their own purchases. And every query counts only sales before
%(cutoff)s (db.sales_cutoff(), now): a sale whose time hasn't come yet isn't on the card.

Points are not stored anywhere. They are counted from the receipts: every NT$50 in one
purchase earns 1 point (FLOOR(total / 50)), so a NT$120 purchase earns 2 points.

Each function returns db.run_query()'s result plus a title, so a screen can show its SQL.
"""
from datetime import timedelta

from customer_queries import MEMBER_RATE
from db import run_query, sales_cutoff, sales_end

NT_PER_POINT = 50

# The same time-of-day bands as Q2 (reports.best_category_by_time). The number in front
# only makes them sort in time order; the page shows the text after it.
TIME_BANDS = """CASE
         WHEN HOUR(s.sale_time) BETWEEN 6 AND 9   THEN '1 Morning (06-10)'
         WHEN HOUR(s.sale_time) BETWEEN 10 AND 13 THEN '2 Lunch (10-14)'
         WHEN HOUR(s.sale_time) BETWEEN 14 AND 16 THEN '3 Afternoon (14-17)'
         WHEN HOUR(s.sale_time) BETWEEN 17 AND 20 THEN '4 Evening (17-21)'
         ELSE '5 Night (21-06)'
       END"""


def _query(conn, title, sql, params):
    return {"title": title, **run_query(conn, sql, params)}


def points_for(total):
    """The points one purchase earns: 120 -> 2."""
    return int(total // NT_PER_POINT)


# ---------------------------------------------------------------- card and points

def member_card(conn, member_id):
    """Name, phone, joined date, and points counted from every purchase."""
    return _query(conn, "Your card: points from every purchase", """
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = %(member_id)s
      AND s.sale_time < %(cutoff)s
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / %(nt_per_point)s)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = %(member_id)s
GROUP BY m.member_id, m.name, m.phone, m.joined_at""",
                  {"member_id": member_id, "nt_per_point": NT_PER_POINT, "cutoff": sales_cutoff()})


def months(conn, member_id, today):
    """Spent, visits and points earned in this month and last month (up to today)."""
    first_of_this = today.replace(day=1)
    first_of_last = (first_of_this - timedelta(days=1)).replace(day=1)
    return _query(conn, "This month and last month", """
WITH my_sales AS (
    SELECT s.sale_id, s.sale_time, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = %(member_id)s
      AND s.sale_time >= %(start)s AND s.sale_time < %(end)s
    GROUP BY s.sale_id, s.sale_time
)
SELECT YEAR(sale_time)                         AS year,
       MONTH(sale_time)                        AS month,
       COUNT(*)                                AS visits,
       SUM(total)                              AS spent,
       SUM(FLOOR(total / %(nt_per_point)s))    AS points
FROM my_sales
GROUP BY YEAR(sale_time), MONTH(sale_time)
ORDER BY year, month""", {"member_id": member_id, "start": first_of_last,
                          "end": sales_end(today), "nt_per_point": NT_PER_POINT})


# ---------------------------------------------------------------- products

def picks_for_you(conn, member_id, store_id, limit=3):
    """Products this member has never bought that other shoppers often buy together with
    something this member does buy (the idea of Q4, for one person), with the price and
    the stock at the member's store, for the product cards."""
    return _query(conn, "Picked for you: often bought with what you buy", """
WITH mine AS (
    SELECT DISTINCT si.product_id
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = %(member_id)s
      AND s.sale_time < %(cutoff)s
),
pairs AS (
    SELECT a.product_id AS my_product, b.product_id AS new_product, COUNT(*) AS times_together
    FROM Sale_Item a
    JOIN Sale_Item b ON b.sale_id = a.sale_id AND b.product_id <> a.product_id
    JOIN Sale      s ON s.sale_id = a.sale_id
    WHERE s.sale_time < %(cutoff)s
      AND a.product_id IN (SELECT product_id FROM mine)
      AND b.product_id NOT IN (SELECT product_id FROM mine)
    GROUP BY a.product_id, b.product_id
),
best AS (
    SELECT my_product, new_product, times_together,
           ROW_NUMBER() OVER (PARTITION BY new_product
                              ORDER BY times_together DESC, my_product) AS rn
    FROM pairs
)
SELECT p.product_id, p.product_name, p.category_id, p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level,
       mp.product_name AS bought_with, best.times_together
FROM best
JOIN Product p  ON p.product_id  = best.new_product
JOIN Product mp ON mp.product_id = best.my_product
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %(store_id)s
WHERE best.rn = 1
ORDER BY best.times_together DESC, p.product_name
LIMIT %(limit)s""", {"member_id": member_id, "store_id": store_id, "limit": limit,
                     "member_rate": MEMBER_RATE, "cutoff": sales_cutoff()})




# ---------------------------------------------------------------- receipts

def counter_purchases(conn, member_id, limit=5):
    """The newest purchases at the counter with the member card, for the Orders screen:
    sales that no app order became (NOT EXISTS). purchases = how many there are in all
    (COUNT(*) OVER () counts the groups before LIMIT keeps the newest)."""
    return _query(conn, "Your purchases at the counter, newest first", """
SELECT s.sale_id, s.sale_time, st.store_name,
       SUM(si.quantity * si.unit_price)                                AS total,
       FLOOR(SUM(si.quantity * si.unit_price) / %(nt_per_point)s)     AS points,
       COUNT(*) OVER ()                                                AS purchases
FROM Sale s
JOIN Store     st ON st.store_id = s.store_id
JOIN Sale_Item si ON si.sale_id  = s.sale_id
WHERE s.member_id = %(member_id)s
  AND s.sale_time < %(cutoff)s
  AND NOT EXISTS (SELECT 1 FROM Online_Order o WHERE o.sale_id = s.sale_id)
GROUP BY s.sale_id, s.sale_time, st.store_name
ORDER BY s.sale_time DESC, s.sale_id DESC
LIMIT %(limit)s""", {"member_id": member_id, "nt_per_point": NT_PER_POINT, "limit": limit,
                     "cutoff": sales_cutoff()})


def receipts(conn, member_id, limit=None):
    """Every purchase, newest first, with its total and points."""
    limit_line = "LIMIT %(limit)s" if limit else ""
    return _query(conn, "Your receipts, newest first", f"""
SELECT s.sale_id, s.sale_time, st.store_name, s.payment_method,
       SUM(si.quantity)                                                AS items,
       SUM(si.quantity * si.unit_price)                                AS total,
       FLOOR(SUM(si.quantity * si.unit_price) / %(nt_per_point)s)     AS points
FROM Sale s
JOIN Store     st ON st.store_id = s.store_id
JOIN Sale_Item si ON si.sale_id  = s.sale_id
WHERE s.member_id = %(member_id)s
  AND s.sale_time < %(cutoff)s
GROUP BY s.sale_id, s.sale_time, st.store_name, s.payment_method
ORDER BY s.sale_time DESC, s.sale_id DESC
{limit_line}""", {"member_id": member_id, "nt_per_point": NT_PER_POINT, "limit": limit,
                    "cutoff": sales_cutoff()})


def receipt(conn, member_id, sale_id):
    """One receipt: where and when, and what was bought. Both queries also check that the
    sale is this member's, so changing the number in the address shows nobody else's."""
    cutoff = sales_cutoff()
    head = _query(conn, "The receipt: store, time and cashier", """
SELECT s.sale_id, s.sale_time, s.payment_method,
       st.store_name, st.address, st.city,
       e.name AS cashier
FROM Sale s
JOIN Store    st ON st.store_id   = s.store_id
JOIN Employee e  ON e.employee_id = s.employee_id
WHERE s.sale_id = %(sale_id)s AND s.member_id = %(member_id)s
  AND s.sale_time < %(cutoff)s""",
                  {"sale_id": sale_id, "member_id": member_id, "cutoff": cutoff})
    items = _query(conn, "The receipt: what you bought", """
SELECT p.product_name, si.quantity, si.unit_price,
       si.quantity * si.unit_price AS amount
FROM Sale_Item si
JOIN Sale    s ON s.sale_id    = si.sale_id
JOIN Product p ON p.product_id = si.product_id
WHERE si.sale_id = %(sale_id)s AND s.member_id = %(member_id)s
  AND s.sale_time < %(cutoff)s
ORDER BY p.product_name""", {"sale_id": sale_id, "member_id": member_id, "cutoff": cutoff})
    return head, items


# ---------------------------------------------------------------- stores and habits

def my_stores(conn, member_id):
    """Every store, with how often this member shops there; their store comes first."""
    return _query(conn, "Stores, and how often you shop at each", """
SELECT st.store_id, st.store_name, st.district, st.city, st.address, st.open_24h,
       COUNT(s.sale_id)  AS visits,
       MAX(s.sale_time)  AS last_visit
FROM Store st
LEFT JOIN Sale s ON s.store_id = st.store_id AND s.member_id = %(member_id)s
                AND s.sale_time < %(cutoff)s
GROUP BY st.store_id, st.store_name, st.district, st.city, st.address, st.open_24h
ORDER BY visits DESC, last_visit DESC, st.store_id""", {"member_id": member_id, "cutoff": sales_cutoff()})


def spending_by_category(conn, member_id, start, end):
    """What the money went on between two dates (both included)."""
    return _query(conn, "Where your money went", """
SELECT c.category_id, c.category_name,
       SUM(si.quantity)                  AS units,
       SUM(si.quantity * si.unit_price)  AS spent
FROM Sale s
JOIN Sale_Item si ON si.sale_id    = s.sale_id
JOIN Product   p  ON p.product_id  = si.product_id
JOIN Category  c  ON c.category_id = p.category_id
WHERE s.member_id = %(member_id)s
  AND s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY c.category_id, c.category_name
ORDER BY spent DESC, c.category_name""",
                  {"member_id": member_id, "start": start, "end": sales_end(end)})


def shopping_times(conn, member_id):
    """Visits in each part of the day."""
    return _query(conn, "When you shop", f"""
SELECT {TIME_BANDS} AS time_band,
       COUNT(*) AS visits
FROM Sale s
WHERE s.member_id = %(member_id)s
  AND s.sale_time < %(cutoff)s
GROUP BY time_band
ORDER BY time_band""", {"member_id": member_id, "cutoff": sales_cutoff()})
