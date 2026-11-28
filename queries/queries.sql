-- QuickMart: 8 non-trivial queries (MySQL 8.0+)
-- The sample data covers 2026-10-01 to 2026-11-30, so "today" is 2026-11-30
-- and "this month" is November 2026. In the webpage, these dates become parameters.
USE quickmart;

-- =====================================================================
-- Q1. Restock alert
-- Which products are at or below their reorder level in each store,
-- how fast are they selling, who supplies them, and how many should we order?
-- Tables: Store, Store_Stock, Product, Supplier, Sale, Sale_Item
-- =====================================================================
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
        WHERE s.sale_time >= '2026-11-24' AND s.sale_time < '2026-12-01'
        GROUP BY s.store_id, si.product_id
     ) recent ON recent.store_id = ss.store_id AND recent.product_id = ss.product_id
WHERE ss.quantity <= ss.reorder_level
ORDER BY st.store_name, sold_last_7_days DESC;

-- =====================================================================
-- Q2. Best-selling category at each store, by time of day (November)
-- Tables: Store, Sale, Sale_Item, Product, Category
-- =====================================================================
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
    WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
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
ORDER BY store_name, time_band;

-- =====================================================================
-- Q3. Profit by category and store (November)
-- Revenue, cost, profit and margin, best categories first.
-- Tables: Store, Sale, Sale_Item, Product, Category
-- =====================================================================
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
WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY st.store_name, c.category_name
ORDER BY st.store_name, profit DESC;

-- =====================================================================
-- Q4. Products bought together
-- Which pairs of products appear in the same checkout most often?
-- Tables: Sale, Sale_Item (twice), Product (twice)
-- =====================================================================
SELECT pa.product_name            AS product_a,
       pb.product_name            AS product_b,
       COUNT(*)                   AS times_together
FROM Sale s
JOIN Sale_Item a  ON a.sale_id = s.sale_id
JOIN Sale_Item b  ON b.sale_id = s.sale_id
                 AND a.product_id < b.product_id          -- each pair once, no self-pairs
JOIN Product   pa ON pa.product_id = a.product_id
JOIN Product   pb ON pb.product_id = b.product_id
WHERE s.sale_time >= '2026-10-01' AND s.sale_time < '2026-12-01'
GROUP BY pa.product_name, pb.product_name
HAVING COUNT(*) >= 20
ORDER BY times_together DESC
LIMIT 10;

-- =====================================================================
-- Q5. Supplier delivery performance
-- How often is each supplier late, by how many days, and how much do they short-ship?
-- Tables: Supplier, Restock_Order, Restock_Item
-- =====================================================================
-- Step 1 (derived table o): one row per received order, with its own totals.
-- Step 2: average those per supplier. Averaging after joining Restock_Item
-- directly would count an order once per item and skew the averages.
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
ORDER BY late_pct DESC, short_pct DESC;

-- =====================================================================
-- Q6. Top 10 members in November, with each one's favorite category
-- Tables: Member, Sale, Sale_Item, Product, Category
-- =====================================================================
WITH member_spend AS (
    SELECT m.member_id, m.name,
           COUNT(DISTINCT s.sale_id)          AS visits,
           SUM(si.quantity * si.unit_price)   AS total_spent
    FROM Member m
    JOIN Sale      s  ON s.member_id = m.member_id
    JOIN Sale_Item si ON si.sale_id  = s.sale_id
    WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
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
      AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
    GROUP BY s.member_id, c.category_name
)
SELECT ms.name, ms.visits, ms.total_spent,
       ROUND(ms.total_spent / ms.visits, 0) AS avg_per_visit,
       mc.category_name                     AS favorite_category
FROM member_spend ms
JOIN member_category mc ON mc.member_id = ms.member_id AND mc.rn = 1
ORDER BY ms.total_spent DESC
LIMIT 10;

-- =====================================================================
-- Q7. Employee performance, ranked within each store (November)
-- Tables: Store, Employee, Sale, Sale_Item
-- =====================================================================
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
WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY st.store_id, st.store_name, e.employee_id, e.name, e.position
ORDER BY st.store_name, rank_in_store;

-- =====================================================================
-- Q8. Slow-moving stock
-- Products sitting on the shelf that sold 2 units or fewer in the last 30 days,
-- and how much money is tied up in them (quantity x cost).
-- Tables: Store, Store_Stock, Product, Category, Sale, Sale_Item
-- =====================================================================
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
        WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
        GROUP BY s.store_id, si.product_id
     ) sold ON sold.store_id = ss.store_id AND sold.product_id = ss.product_id
WHERE ss.quantity > 0
  AND COALESCE(sold.units_30d, 0) <= 2
ORDER BY money_tied_up DESC
LIMIT 15;
