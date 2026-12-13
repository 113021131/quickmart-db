# The SQL behind the web app

The web pages don't show their SQL. This file lists every statement each screen sends
to MySQL, as MySQL received it: the values are filled in, so you can paste any of them
into MySQL Workbench. It was made with the sample data, on "today" = 30 Nov 2026,
store 1 (QuickMart Asia University) and the demo accounts.

- Q1 to Q8 are the queries of [queries/queries.sql](../queries/queries.sql), with their
  dates, store and limits filled in by the page.
- A button that changes data runs **one transaction**: everything between
  `START TRANSACTION` and `COMMIT` happens together, or not at all.

Made by `webapp/sql_doc.py` on 13 Dec 2026. To update it after changing a query,
run `python sql_doc.py` in the webapp folder.

## Contents

- [Staff pages](#staff-pages)
  - Dashboard
  - Checkout
  - Restock alerts
  - Reports
  - Bought together
  - Suppliers & members
  - Online orders
  - Customer service
- [Customer app](#customer-app)
  - Home (a guest)
  - Home (a member who is logged in)
  - Shop
  - Product
  - Stores
  - Cart
  - Checkout
  - Orders
  - Order
  - Chat
  - Account
  - Membership
  - Member card
  - Receipts
  - Receipt
  - Insights
  - Log in
  - Sign up

## Staff pages

Open at <http://127.0.0.1:5000/>.

### Asked on every page with a store menu

**The stores, for the store menu** (query · 5 rows)

```sql
SELECT store_id, store_name, district, open_24h
FROM Store
ORDER BY store_id
```

### Dashboard

`/`

**Sales per store** (query · 5 rows)

```sql
SELECT st.store_id,
       st.store_name,
       COUNT(DISTINCT s.sale_id)                                      AS checkouts,
       COALESCE(SUM(si.quantity), 0)                                  AS units_sold,
       COALESCE(SUM(si.quantity * si.unit_price), 0)                  AS revenue,
       COALESCE(SUM(si.quantity * (si.unit_price - p.unit_cost)), 0)  AS profit
FROM Store st
LEFT JOIN Sale      s  ON s.store_id    = st.store_id
                      AND s.sale_time >= '2026-11-30' AND s.sale_time < '2026-12-01'
LEFT JOIN Sale_Item si ON si.sale_id    = s.sale_id
LEFT JOIN Product   p  ON p.product_id  = si.product_id
GROUP BY st.store_id, st.store_name
ORDER BY st.store_id
```

**Sales by hour** (query · 18 rows)

```sql
SELECT HOUR(s.sale_time)                 AS hour,
       COUNT(DISTINCT s.sale_id)         AS checkouts,
       SUM(si.quantity * si.unit_price)  AS revenue
FROM Sale s
JOIN Sale_Item si ON si.sale_id = s.sale_id
WHERE s.sale_time >= '2026-11-30' AND s.sale_time < '2026-12-01'
GROUP BY HOUR(s.sale_time)
ORDER BY hour
```

### Checkout

`/checkout`

**The staff of this store, for the cashier menu** (query · 4 rows)

```sql
SELECT employee_id, name, position
FROM Employee
WHERE store_id = 1
ORDER BY FIELD(position, 'Cashier', 'Shift Lead', 'Store Manager'), name
```

**The members, for the member menu** (query · 100 rows)

```sql
SELECT member_id, name, phone
FROM Member
ORDER BY name
```

**The products of this store, with stock and price** (query · 60 rows)

```sql
SELECT p.product_id, p.product_name, c.category_name, p.barcode, p.unit_price,
       ss.quantity AS in_stock, ss.reorder_level
FROM Store_Stock ss
JOIN Product  p ON p.product_id  = ss.product_id
JOIN Category c ON c.category_id = p.category_id
WHERE ss.store_id = 1
ORDER BY c.category_name, p.product_name
```

### Checkout: Complete sale

`POST /api/checkout`

**Completing a sale** (one transaction)

```sql
START TRANSACTION;

SELECT employee_id FROM Employee WHERE employee_id = 1 AND store_id = 1;

SELECT ss.product_id, p.product_name, p.unit_price, ss.quantity, ss.reorder_level
FROM Store_Stock ss
JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = 1 AND ss.product_id IN (1)
ORDER BY ss.product_id
FOR UPDATE OF ss;

INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method)
VALUES (1, 1, NULL, '2026-11-30 21:22:15', 'Cash');

INSERT INTO Sale_Item (sale_id, product_id, quantity, unit_price)
VALUES (3298, 1, 10, 25.00);

UPDATE Store_Stock
SET quantity = quantity - 10
WHERE store_id = 1 AND product_id = 1 AND quantity >= 10;

COMMIT;
```

### Restock alerts

`/restock`

**Q1. Restock alert** (query · 24 rows)

```sql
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
ORDER BY st.store_name, sold_last_7_days DESC
```

**Q8. Slow-moving stock** (query · 15 rows)

```sql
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
LIMIT 15
```

### Reports

`/reports`

**Q2. Best-selling category by time of day** (query · 25 rows)

```sql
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
ORDER BY store_name, time_band
```

**Q3. Profit by category and store** (query · 40 rows)

```sql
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
ORDER BY st.store_name, profit DESC
```

**Q3 detail. Profit by product, within each category** (query · 279 rows)

```sql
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
WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY st.store_name, c.category_name, p.product_id, p.product_name
ORDER BY st.store_name, c.category_name, profit DESC, p.product_name
```

**The categories, for the chart colors** (query · 8 rows)

```sql
SELECT category_id, category_name
FROM Category
ORDER BY category_id
```

**Q7. Employee ranking within each store** (query · 20 rows)

```sql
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
ORDER BY st.store_name, rank_in_store
```

### Bought together

`/bought-together`

**Q4. Products bought together** (query · 10 rows)

```sql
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
LIMIT 10
```

### Suppliers & members

`/suppliers-members`

**Q5. Supplier delivery performance** (query · 7 rows)

```sql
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
ORDER BY late_pct DESC, short_pct DESC
```

**Q6. Top members and their favorite category** (query · 10 rows)

```sql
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
LIMIT 10
```

### Online orders

`/online-orders`

**Open orders, and orders finished today** (query · 6 rows)

```sql
SELECT o.order_id, o.status, o.fulfilment, o.delivery_address, o.delivery_fee,
       o.payment_method, o.placed_at, o.ready_at, o.cancelled_at, o.sale_id,
       s.sale_time AS completed_at, e.name AS handed_over_by,
       o.store_id, st.store_name,
       c.customer_id, c.name AS customer_name, c.member_id,
       SUM(oi.quantity)                                  AS items,
       SUM(oi.quantity * oi.unit_price) + o.delivery_fee AS total
FROM Online_Order o
JOIN Customer          c  ON c.customer_id = o.customer_id
JOIN Store             st ON st.store_id   = o.store_id
JOIN Online_Order_Item oi ON oi.order_id   = o.order_id
LEFT JOIN Sale         s  ON s.sale_id     = o.sale_id
LEFT JOIN Employee     e  ON e.employee_id = s.employee_id
WHERE (o.status IN ('Placed', 'Ready')
       OR s.sale_time >= '2026-11-30'
       OR o.cancelled_at >= '2026-11-30')
GROUP BY o.order_id, o.status, o.fulfilment, o.delivery_address, o.delivery_fee,
         o.payment_method, o.placed_at, o.ready_at, o.cancelled_at, o.sale_id,
         s.sale_time, e.name, o.store_id, st.store_name, c.customer_id, c.name, c.member_id
ORDER BY o.placed_at, o.order_id
```

**What's in those orders** (query · 11 rows)

```sql
SELECT oi.order_id, p.product_name, oi.quantity
FROM Online_Order_Item oi
JOIN Product p ON p.product_id = oi.product_id
WHERE oi.order_id IN (2,3,4,5,6,7)
ORDER BY oi.order_id, p.product_name
```

**Staff** (query · 20 rows)

```sql
SELECT e.employee_id, e.name, e.position, e.store_id, st.store_name
FROM Employee e
JOIN Store st ON st.store_id = e.store_id
ORDER BY e.store_id, FIELD(e.position, 'Store Manager', 'Shift Lead', 'Cashier'), e.employee_id
```

### Online orders: Mark ready

`POST /online-orders/6/ready`

**Marking an order ready** (one transaction)

```sql
START TRANSACTION;

SELECT order_id, customer_id, store_id, status, payment_method
FROM Online_Order
WHERE order_id = 6
FOR UPDATE;

UPDATE Online_Order
SET status = 'Ready', ready_at = '2026-11-30 21:22:21'
WHERE order_id = 6;

COMMIT;
```

### Online orders: Hand over

`POST /online-orders/6/hand-over`

**Handing an order over: it becomes a sale** (one transaction)

```sql
START TRANSACTION;

SELECT order_id, customer_id, store_id, status, payment_method
FROM Online_Order
WHERE order_id = 6
FOR UPDATE;

SELECT e.employee_id, e.name
FROM Employee e
WHERE e.employee_id = 1 AND e.store_id = 1;

SELECT member_id FROM Customer WHERE customer_id = 87;

INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method)
VALUES (1, 1, 87, '2026-11-30 21:22:21', 'LINE Pay');

INSERT INTO Sale_Item (sale_id, product_id, quantity, unit_price)
SELECT 3299, product_id, quantity, unit_price
FROM Online_Order_Item
WHERE order_id = 6;

UPDATE Online_Order
SET status = 'Completed', sale_id = 3299
WHERE order_id = 6;

COMMIT;
```

### Online orders: Cancel

`POST /online-orders/3/cancel`

**Cancelling an order** (one transaction)

```sql
START TRANSACTION;

SELECT order_id, customer_id, store_id, status, payment_method
FROM Online_Order
WHERE order_id = 3
FOR UPDATE;

UPDATE Store_Stock ss
JOIN Online_Order_Item oi ON oi.product_id = ss.product_id
SET ss.quantity = ss.quantity + oi.quantity
WHERE oi.order_id = 3 AND ss.store_id = 1;

UPDATE Online_Order
SET status = 'Cancelled', cancelled_at = '2026-11-30 21:22:21'
WHERE order_id = 3;

COMMIT;
```

### Customer service

`/customer-service`

**Conversations, waiting for a reply first** (query · 3 rows)

```sql
WITH latest AS (
    SELECT customer_id,
           MAX(message_id)                                AS last_id,
           SUM(employee_id IS NULL AND read_at IS NULL)  AS unread
    FROM Chat_Message
    GROUP BY customer_id
)
SELECT c.customer_id, c.name, c.email, c.member_id,
       m.body AS last_body, m.sent_at AS last_sent_at,
       m.employee_id IS NULL AS waiting,
       latest.unread
FROM latest
JOIN Chat_Message m ON m.message_id  = latest.last_id
JOIN Customer     c ON c.customer_id = latest.customer_id
ORDER BY waiting DESC, m.sent_at DESC
```

**Staff** (query · 20 rows)

```sql
SELECT e.employee_id, e.name, e.position, e.store_id, st.store_name
FROM Employee e
JOIN Store st ON st.store_id = e.store_id
ORDER BY e.store_id, FIELD(e.position, 'Store Manager', 'Shift Lead', 'Cashier'), e.employee_id
```

### Customer service: a conversation

`/customer-service?customer_id=101`

**Conversations, waiting for a reply first** (query · 3 rows)

```sql
WITH latest AS (
    SELECT customer_id,
           MAX(message_id)                                AS last_id,
           SUM(employee_id IS NULL AND read_at IS NULL)  AS unread
    FROM Chat_Message
    GROUP BY customer_id
)
SELECT c.customer_id, c.name, c.email, c.member_id,
       m.body AS last_body, m.sent_at AS last_sent_at,
       m.employee_id IS NULL AS waiting,
       latest.unread
FROM latest
JOIN Chat_Message m ON m.message_id  = latest.last_id
JOIN Customer     c ON c.customer_id = latest.customer_id
ORDER BY waiting DESC, m.sent_at DESC
```

**Staff** (query · 20 rows)

```sql
SELECT e.employee_id, e.name, e.position, e.store_id, st.store_name
FROM Employee e
JOIN Store st ON st.store_id = e.store_id
ORDER BY e.store_id, FIELD(e.position, 'Store Manager', 'Shift Lead', 'Cashier'), e.employee_id
```

**The customer** (query · 1 row)

```sql
SELECT c.customer_id, c.name, c.email, c.member_id, c.created_at
FROM Customer c
WHERE c.customer_id = 101
```

**Their open orders** (query · 0 rows)

```sql
SELECT o.order_id, o.status, o.fulfilment, o.placed_at, st.store_name
FROM Online_Order o
JOIN Store st ON st.store_id = o.store_id
WHERE o.customer_id = 101 AND o.status IN ('Placed', 'Ready')
ORDER BY o.placed_at
```

**Marking the new messages as read** (one transaction)

```sql
START TRANSACTION;

UPDATE Chat_Message
SET read_at = '2026-11-30 21:22:21'
WHERE customer_id = 101 AND employee_id IS NULL AND read_at IS NULL;

COMMIT;
```

**The conversation** (query · 2 rows)

```sql
SELECT m.message_id, m.employee_id, m.body, m.sent_at, m.read_at,
       e.name AS staff_name, st.store_name AS staff_store
FROM Chat_Message m
LEFT JOIN Employee e  ON e.employee_id = m.employee_id
LEFT JOIN Store    st ON st.store_id   = e.store_id
WHERE m.customer_id = 101
ORDER BY m.message_id
```

**Conversations, waiting for a reply first** (query · 3 rows)

```sql
WITH latest AS (
    SELECT customer_id,
           MAX(message_id)                                AS last_id,
           SUM(employee_id IS NULL AND read_at IS NULL)  AS unread
    FROM Chat_Message
    GROUP BY customer_id
)
SELECT c.customer_id, c.name, c.email, c.member_id,
       m.body AS last_body, m.sent_at AS last_sent_at,
       m.employee_id IS NULL AS waiting,
       latest.unread
FROM latest
JOIN Chat_Message m ON m.message_id  = latest.last_id
JOIN Customer     c ON c.customer_id = latest.customer_id
ORDER BY waiting DESC, m.sent_at DESC
```

### Customer service: Send reply

`POST /customer-service/101`

**Sending a message** (one transaction)

```sql
START TRANSACTION;

SELECT employee_id FROM Employee WHERE employee_id = 1;

SELECT customer_id FROM Customer WHERE customer_id = 101;

INSERT INTO Chat_Message (customer_id, employee_id, body, sent_at)
VALUES (101, 1, 'Yes, Dali has 5 left. We can keep one for you.', '2026-11-30 21:22:21');

UPDATE Chat_Message
SET read_at = '2026-11-30 21:22:21'
WHERE customer_id = 101 AND employee_id IS NULL AND read_at IS NULL;

COMMIT;
```


## Customer app

Open at <http://127.0.0.1:5000/app>.

### Asked on every screen, for the header

**Stores** (query · 5 rows)

```sql
SELECT store_id, store_name, city, district, address, open_24h
FROM Store
ORDER BY store_id
```

**Categories, with how many products each has** (query · 8 rows)

```sql
SELECT c.category_id, c.category_name, COUNT(p.product_id) AS products
FROM Category c
LEFT JOIN Product p ON p.category_id = c.category_id
GROUP BY c.category_id, c.category_name
ORDER BY c.category_id
```

**Who is logged in** (query · 1 row)

```sql
SELECT c.customer_id, c.name, c.email, c.created_at, c.member_id,
       m.phone, m.joined_at
FROM Customer c
LEFT JOIN Member m ON m.member_id = c.member_id
WHERE c.customer_id = 87
```

**Replies you haven't read** (query · 1 row)

```sql
SELECT COUNT(*) AS unread
FROM Chat_Message
WHERE customer_id = 87
  AND employee_id IS NOT NULL
  AND read_at IS NULL
```

### Home (a guest)

`/app/`

**Popular: most units sold at your store in the last 30 days** (query · 10 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND ss.quantity > 0
ORDER BY sold_30_days DESC, p.product_name
LIMIT 10
```

**Q2. Best-selling category by time of day** (query · 5 rows)

```sql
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
      AND s.store_id = 1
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
ORDER BY store_name, time_band
```

**Right now: Beverages, in stock at your store** (query · 8 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.category_id = 1
  AND ss.quantity > 0
ORDER BY sold_30_days DESC, p.product_name
LIMIT 10
```

**Q4. Products bought together** (query · 3 rows)

```sql
SELECT pa.product_name            AS product_a,
       pb.product_name            AS product_b,
       COUNT(*)                   AS times_together
FROM Sale s
JOIN Sale_Item a  ON a.sale_id = s.sale_id
JOIN Sale_Item b  ON b.sale_id = s.sale_id
                 AND a.product_id < b.product_id          -- each pair once, no self-pairs
JOIN Product   pa ON pa.product_id = a.product_id
JOIN Product   pb ON pb.product_id = b.product_id
WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY pa.product_name, pb.product_name
HAVING COUNT(*) >= 20
ORDER BY times_together DESC
LIMIT 3
```

**The products in those pairs, with the stock at your store** (query · 6 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE p.product_name IN ('Chicken Bento','Croissant','Green Tea 600ml','Latte (M)','Rice Ball Tuna','Tea Egg')
ORDER BY p.product_name
```

**Member prices: the biggest savings first** (query · 10 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND ss.quantity > 0
ORDER BY p.unit_price DESC, p.product_name
LIMIT 10
```

### Home (a member who is logged in)

`/app/`

**Popular: most units sold at your store in the last 30 days** (query · 10 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND ss.quantity > 0
ORDER BY sold_30_days DESC, p.product_name
LIMIT 10
```

**Q2. Best-selling category by time of day** (query · 5 rows)

```sql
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
      AND s.store_id = 1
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
ORDER BY store_name, time_band
```

**Right now: Beverages, in stock at your store** (query · 8 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.category_id = 1
  AND ss.quantity > 0
ORDER BY sold_30_days DESC, p.product_name
LIMIT 10
```

**Q4. Products bought together** (query · 3 rows)

```sql
SELECT pa.product_name            AS product_a,
       pb.product_name            AS product_b,
       COUNT(*)                   AS times_together
FROM Sale s
JOIN Sale_Item a  ON a.sale_id = s.sale_id
JOIN Sale_Item b  ON b.sale_id = s.sale_id
                 AND a.product_id < b.product_id          -- each pair once, no self-pairs
JOIN Product   pa ON pa.product_id = a.product_id
JOIN Product   pb ON pb.product_id = b.product_id
WHERE s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY pa.product_name, pb.product_name
HAVING COUNT(*) >= 20
ORDER BY times_together DESC
LIMIT 3
```

**The products in those pairs, with the stock at your store** (query · 6 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE p.product_name IN ('Chicken Bento','Croissant','Green Tea 600ml','Latte (M)','Rice Ball Tuna','Tea Egg')
ORDER BY p.product_name
```

**Member prices: the biggest savings first** (query · 10 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND ss.quantity > 0
ORDER BY p.unit_price DESC, p.product_name
LIMIT 10
```

**Your open orders** (query · 0 rows)

```sql
SELECT o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
       o.sale_id, s.sale_time AS completed_at,
       st.store_name, o.delivery_fee,
       SUM(oi.quantity)                                  AS items,
       SUM(oi.quantity * oi.unit_price)                  AS paid_for_items,
       SUM(oi.quantity * (p.unit_price - oi.unit_price)) AS member_discount,
       SUM(oi.quantity * oi.unit_price) + o.delivery_fee AS total
FROM Online_Order o
JOIN Store             st ON st.store_id  = o.store_id
JOIN Online_Order_Item oi ON oi.order_id  = o.order_id
JOIN Product           p  ON p.product_id = oi.product_id
LEFT JOIN Sale         s  ON s.sale_id    = o.sale_id
WHERE o.customer_id = 87
  AND o.status IN ('Placed', 'Ready')
GROUP BY o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
         o.sale_id, s.sale_time, st.store_name, o.delivery_fee
ORDER BY o.placed_at DESC, o.order_id DESC
```

**Your card: points from every purchase** (query · 1 row)

```sql
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / 50)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = 87
GROUP BY m.member_id, m.name, m.phone, m.joined_at
```

**Picked for you: often bought with what you buy** (query · 4 rows)

```sql
WITH mine AS (
    SELECT DISTINCT si.product_id
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
),
pairs AS (
    SELECT a.product_id AS my_product, b.product_id AS new_product, COUNT(*) AS times_together
    FROM Sale_Item a
    JOIN Sale_Item b ON b.sale_id = a.sale_id AND b.product_id <> a.product_id
    JOIN Sale      s ON s.sale_id = a.sale_id
    WHERE s.sale_time < '2026-12-01 00:00:00'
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
       FLOOR(p.unit_price * 0.9) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level,
       mp.product_name AS bought_with, best.times_together
FROM best
JOIN Product p  ON p.product_id  = best.new_product
JOIN Product mp ON mp.product_id = best.my_product
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE best.rn = 1
ORDER BY best.times_together DESC, p.product_name
LIMIT 4
```

### Shop

`/app/shop`

**Products, with the stock at your store** (query · 60 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
ORDER BY sold_30_days DESC, p.product_name
```

### Shop: a search in one category

`/app/shop?q=tea&category=2`

**Products, with the stock at your store** (query · 1 row)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.product_name LIKE '%tea%'
  AND p.category_id = 2
ORDER BY sold_30_days DESC, p.product_name
```

### Shop: nothing in the category, so every category

`/app/shop?q=water&category=3`

**Products, with the stock at your store** (query · 0 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.product_name LIKE '%water%'
  AND p.category_id = 3
ORDER BY sold_30_days DESC, p.product_name
```

**The same search in every category** (query · 2 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.product_name LIKE '%water%'
ORDER BY sold_30_days DESC, p.product_name
```

### Shop: in stock, NT$31 to 50

`/app/shop?in_stock=1&price=30-to-50`

**Products, with the stock at your store** (query · 24 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.unit_price > 30
  AND p.unit_price <= 50
  AND ss.quantity > 0
ORDER BY sold_30_days DESC, p.product_name
```

### Shop: a price typed in, NT$20 to 40

`/app/shop?min=20&max=40`

**Products, with the stock at your store** (query · 29 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = 1
             AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
  AND p.unit_price >= 20
  AND p.unit_price <= 40
ORDER BY sold_30_days DESC, p.product_name
```

### Product

`/app/shop/1`

**The product** (query · 1 row)

```sql
SELECT p.product_id, p.product_name, p.barcode, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * 0.9) AS member_price
FROM Product p
JOIN Category c ON c.category_id = p.category_id
WHERE p.product_id = 1
```

**Its stock at every store** (query · 5 rows)

```sql
SELECT st.store_id, st.store_name, st.district, st.open_24h,
       ss.quantity AS in_stock, ss.reorder_level
FROM Store st
LEFT JOIN Store_Stock ss ON ss.store_id = st.store_id AND ss.product_id = 1
ORDER BY st.store_id
```

**Often bought with it** (query · 4 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * 0.9) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level,
       COUNT(*)    AS times_together
FROM Sale_Item a
JOIN Sale_Item b ON b.sale_id = a.sale_id AND b.product_id <> a.product_id
JOIN Product   p ON p.product_id = b.product_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE a.product_id = 1
GROUP BY p.product_id, p.product_name, p.category_id, p.unit_price, ss.quantity, ss.reorder_level
ORDER BY times_together DESC, p.product_name
LIMIT 4
```

### Stores

`/app/stores`

**Stores, and how often you shop at each** (query · 5 rows)

```sql
SELECT st.store_id, st.store_name, st.district, st.city, st.address, st.open_24h,
       COUNT(s.sale_id)  AS visits,
       MAX(s.sale_time)  AS last_visit
FROM Store st
LEFT JOIN Sale s ON s.store_id = st.store_id AND s.member_id = 87
                AND s.sale_time < '2026-12-01 00:00:00'
GROUP BY st.store_id, st.store_name, st.district, st.city, st.address, st.open_24h
ORDER BY visits DESC, last_visit DESC, st.store_id
```

### Cart

`/app/cart`

**Your cart: prices, and the stock at your store** (query · 2 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * 0.9) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE p.product_id IN (1,13)
ORDER BY p.product_name
```

### Checkout

`/app/checkout`

**Your cart: prices, and the stock at your store** (query · 2 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * 0.9) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = 1
WHERE p.product_id IN (1,13)
ORDER BY p.product_name
```

### Checkout: Place order

`POST /app/checkout`

**Placing an order** (one transaction)

```sql
START TRANSACTION;

SELECT customer_id, member_id
FROM Customer
WHERE customer_id = 87;

SELECT store_id, store_name FROM Store WHERE store_id = 1;

SELECT ss.product_id, p.product_name, p.unit_price,
       FLOOR(p.unit_price * 0.9) AS member_price,
       ss.quantity
FROM Store_Stock ss
JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = 1 AND ss.product_id IN (1,13)
ORDER BY ss.product_id
FOR UPDATE OF ss;

INSERT INTO Online_Order (customer_id, store_id, fulfilment, delivery_address, delivery_fee,
                          payment_method, status, placed_at)
VALUES (87, 1, 'Pickup', NULL, 0, 'LINE Pay', 'Placed', '2026-11-30 21:22:19');

INSERT INTO Online_Order_Item (order_id, product_id, quantity, unit_price)
VALUES (6, 1, 2, 22);

INSERT INTO Online_Order_Item (order_id, product_id, quantity, unit_price)
VALUES (6, 13, 1, 49);

UPDATE Store_Stock
SET quantity = quantity - 2
WHERE store_id = 1 AND product_id = 1 AND quantity >= 2;

UPDATE Store_Stock
SET quantity = quantity - 1
WHERE store_id = 1 AND product_id = 13 AND quantity >= 1;

COMMIT;
```

### Orders

`/app/orders`

**Your orders, newest first** (query · 1 row)

```sql
SELECT o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
       o.sale_id, s.sale_time AS completed_at,
       st.store_name, o.delivery_fee,
       SUM(oi.quantity)                                  AS items,
       SUM(oi.quantity * oi.unit_price)                  AS paid_for_items,
       SUM(oi.quantity * (p.unit_price - oi.unit_price)) AS member_discount,
       SUM(oi.quantity * oi.unit_price) + o.delivery_fee AS total
FROM Online_Order o
JOIN Store             st ON st.store_id  = o.store_id
JOIN Online_Order_Item oi ON oi.order_id  = o.order_id
JOIN Product           p  ON p.product_id = oi.product_id
LEFT JOIN Sale         s  ON s.sale_id    = o.sale_id
WHERE o.customer_id = 87
GROUP BY o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
         o.sale_id, s.sale_time, st.store_name, o.delivery_fee
ORDER BY o.placed_at DESC, o.order_id DESC
```

**Your purchases at the counter, newest first** (query · 5 rows)

```sql
SELECT s.sale_id, s.sale_time, st.store_name,
       SUM(si.quantity * si.unit_price)                                AS total,
       FLOOR(SUM(si.quantity * si.unit_price) / 50)     AS points,
       COUNT(*) OVER ()                                                AS purchases
FROM Sale s
JOIN Store     st ON st.store_id = s.store_id
JOIN Sale_Item si ON si.sale_id  = s.sale_id
WHERE s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
  AND NOT EXISTS (SELECT 1 FROM Online_Order o WHERE o.sale_id = s.sale_id)
GROUP BY s.sale_id, s.sale_time, st.store_name
ORDER BY s.sale_time DESC, s.sale_id DESC
LIMIT 5
```

### Order

`/app/orders/6`

**The order** (query · 1 row)

```sql
SELECT o.order_id, o.status, o.fulfilment, o.delivery_address, o.delivery_fee,
       o.payment_method, o.placed_at, o.ready_at, o.cancelled_at,
       o.sale_id, s.sale_time AS completed_at,
       st.store_id, st.store_name, st.address, st.city, st.open_24h,
       e.name AS handed_over_by
FROM Online_Order o
JOIN Store         st ON st.store_id    = o.store_id
LEFT JOIN Sale     s  ON s.sale_id      = o.sale_id
LEFT JOIN Employee e  ON e.employee_id  = s.employee_id
WHERE o.order_id = 6 AND o.customer_id = 87
```

**What's in the order** (query · 2 rows)

```sql
SELECT p.product_id, p.product_name, p.category_id,
       oi.quantity, oi.unit_price, p.unit_price AS shelf_price,
       oi.quantity * oi.unit_price AS amount
FROM Online_Order_Item oi
JOIN Online_Order o ON o.order_id   = oi.order_id
JOIN Product      p ON p.product_id = oi.product_id
WHERE oi.order_id = 6 AND o.customer_id = 87
ORDER BY p.product_name
```

### Order: Cancel order

`POST /app/orders/7/cancel`

**Cancelling an order** (one transaction)

```sql
START TRANSACTION;

SELECT order_id, customer_id, store_id, status, payment_method
FROM Online_Order
WHERE order_id = 7 AND customer_id = 87
FOR UPDATE;

UPDATE Store_Stock ss
JOIN Online_Order_Item oi ON oi.product_id = ss.product_id
SET ss.quantity = ss.quantity + oi.quantity
WHERE oi.order_id = 7 AND ss.store_id = 1;

UPDATE Online_Order
SET status = 'Cancelled', cancelled_at = '2026-11-30 21:22:19'
WHERE order_id = 7;

COMMIT;
```

### Chat

`/app/chat`

**Marking the new messages as read** (one transaction)

```sql
START TRANSACTION;

UPDATE Chat_Message
SET read_at = '2026-11-30 21:22:19'
WHERE customer_id = 101 AND employee_id IS NOT NULL AND read_at IS NULL;

COMMIT;
```

**The conversation** (query · 1 row)

```sql
SELECT m.message_id, m.employee_id, m.body, m.sent_at, m.read_at,
       e.name AS staff_name, st.store_name AS staff_store
FROM Chat_Message m
LEFT JOIN Employee e  ON e.employee_id = m.employee_id
LEFT JOIN Store    st ON st.store_id   = e.store_id
WHERE m.customer_id = 101
ORDER BY m.message_id
```

### Chat: Send

`POST /app/chat`

**Sending a message** (one transaction)

```sql
START TRANSACTION;

SELECT customer_id FROM Customer WHERE customer_id = 101;

INSERT INTO Chat_Message (customer_id, employee_id, body, sent_at)
VALUES (101, NULL, 'Hi, is the Melon Bun in stock at Dali this afternoon?', '2026-11-30 21:22:19');

UPDATE Chat_Message
SET read_at = '2026-11-30 21:22:19'
WHERE customer_id = 101 AND employee_id IS NOT NULL AND read_at IS NULL;

COMMIT;
```

### Account

`/app/account`

Nothing more than the queries above.

### Membership

`/app/membership`

Nothing more than the queries above.

### Membership: Join

`POST /app/membership`

**Joining: a new member card** (one transaction)

```sql
START TRANSACTION;

SELECT customer_id, name, member_id
FROM Customer
WHERE customer_id = 101
FOR UPDATE;

INSERT INTO Member (name, phone, joined_at)
VALUES ('Kao Ting-Yu', '0912345678', '2026-11-30 21:22:20');

UPDATE Customer
SET member_id = 101
WHERE customer_id = 101 AND member_id IS NULL;

COMMIT;
```

### Member card

`/app/card`

**Your card: points from every purchase** (query · 1 row)

```sql
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / 50)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = 87
GROUP BY m.member_id, m.name, m.phone, m.joined_at
```

**This month and last month** (query · 2 rows)

```sql
WITH my_sales AS (
    SELECT s.sale_id, s.sale_time, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time >= '2026-10-01' AND s.sale_time < '2026-12-01'
    GROUP BY s.sale_id, s.sale_time
)
SELECT YEAR(sale_time)                         AS year,
       MONTH(sale_time)                        AS month,
       COUNT(*)                                AS visits,
       SUM(total)                              AS spent,
       SUM(FLOOR(total / 50))    AS points
FROM my_sales
GROUP BY YEAR(sale_time), MONTH(sale_time)
ORDER BY year, month
```

**Your receipts, newest first** (query · 5 rows)

```sql
SELECT s.sale_id, s.sale_time, st.store_name, s.payment_method,
       SUM(si.quantity)                                                AS items,
       SUM(si.quantity * si.unit_price)                                AS total,
       FLOOR(SUM(si.quantity * si.unit_price) / 50)     AS points
FROM Sale s
JOIN Store     st ON st.store_id = s.store_id
JOIN Sale_Item si ON si.sale_id  = s.sale_id
WHERE s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
GROUP BY s.sale_id, s.sale_time, st.store_name, s.payment_method
ORDER BY s.sale_time DESC, s.sale_id DESC
LIMIT 5
```

### Receipts

`/app/receipts`

**Your card: points from every purchase** (query · 1 row)

```sql
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / 50)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = 87
GROUP BY m.member_id, m.name, m.phone, m.joined_at
```

**Your receipts, newest first** (query · 140 rows)

```sql
SELECT s.sale_id, s.sale_time, st.store_name, s.payment_method,
       SUM(si.quantity)                                                AS items,
       SUM(si.quantity * si.unit_price)                                AS total,
       FLOOR(SUM(si.quantity * si.unit_price) / 50)     AS points
FROM Sale s
JOIN Store     st ON st.store_id = s.store_id
JOIN Sale_Item si ON si.sale_id  = s.sale_id
WHERE s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
GROUP BY s.sale_id, s.sale_time, st.store_name, s.payment_method
ORDER BY s.sale_time DESC, s.sale_id DESC
```

### Receipt

`/app/receipts/3289`

**Your card: points from every purchase** (query · 1 row)

```sql
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / 50)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = 87
GROUP BY m.member_id, m.name, m.phone, m.joined_at
```

**The receipt: store, time and cashier** (query · 1 row)

```sql
SELECT s.sale_id, s.sale_time, s.payment_method,
       st.store_name, st.address, st.city,
       e.name AS cashier
FROM Sale s
JOIN Store    st ON st.store_id   = s.store_id
JOIN Employee e  ON e.employee_id = s.employee_id
WHERE s.sale_id = 3289 AND s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
```

**The receipt: what you bought** (query · 2 rows)

```sql
SELECT p.product_name, si.quantity, si.unit_price,
       si.quantity * si.unit_price AS amount
FROM Sale_Item si
JOIN Sale    s ON s.sale_id    = si.sale_id
JOIN Product p ON p.product_id = si.product_id
WHERE si.sale_id = 3289 AND s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
ORDER BY p.product_name
```

### Insights

`/app/insights`

**Your card: points from every purchase** (query · 1 row)

```sql
WITH my_sales AS (
    SELECT s.member_id, s.sale_id, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time < '2026-12-01 00:00:00'
    GROUP BY s.member_id, s.sale_id
)
SELECT m.member_id, m.name, m.phone, m.joined_at,
       COUNT(ms.sale_id)                                       AS purchases,
       COALESCE(SUM(ms.total), 0)                              AS spent,
       COALESCE(SUM(FLOOR(ms.total / 50)), 0)    AS points
FROM Member m
LEFT JOIN my_sales ms ON ms.member_id = m.member_id
WHERE m.member_id = 87
GROUP BY m.member_id, m.name, m.phone, m.joined_at
```

**This month and last month** (query · 2 rows)

```sql
WITH my_sales AS (
    SELECT s.sale_id, s.sale_time, SUM(si.quantity * si.unit_price) AS total
    FROM Sale s
    JOIN Sale_Item si ON si.sale_id = s.sale_id
    WHERE s.member_id = 87
      AND s.sale_time >= '2026-10-01' AND s.sale_time < '2026-12-01'
    GROUP BY s.sale_id, s.sale_time
)
SELECT YEAR(sale_time)                         AS year,
       MONTH(sale_time)                        AS month,
       COUNT(*)                                AS visits,
       SUM(total)                              AS spent,
       SUM(FLOOR(total / 50))    AS points
FROM my_sales
GROUP BY YEAR(sale_time), MONTH(sale_time)
ORDER BY year, month
```

**Where your money went** (query · 8 rows)

```sql
SELECT c.category_id, c.category_name,
       SUM(si.quantity)                  AS units,
       SUM(si.quantity * si.unit_price)  AS spent
FROM Sale s
JOIN Sale_Item si ON si.sale_id    = s.sale_id
JOIN Product   p  ON p.product_id  = si.product_id
JOIN Category  c  ON c.category_id = p.category_id
WHERE s.member_id = 87
  AND s.sale_time >= '2026-11-01' AND s.sale_time < '2026-12-01'
GROUP BY c.category_id, c.category_name
ORDER BY spent DESC, c.category_name
```

**When you shop** (query · 5 rows)

```sql
SELECT CASE
         WHEN HOUR(s.sale_time) BETWEEN 6 AND 9   THEN '1 Morning (06-10)'
         WHEN HOUR(s.sale_time) BETWEEN 10 AND 13 THEN '2 Lunch (10-14)'
         WHEN HOUR(s.sale_time) BETWEEN 14 AND 16 THEN '3 Afternoon (14-17)'
         WHEN HOUR(s.sale_time) BETWEEN 17 AND 20 THEN '4 Evening (17-21)'
         ELSE '5 Night (21-06)'
       END AS time_band,
       COUNT(*) AS visits
FROM Sale s
WHERE s.member_id = 87
  AND s.sale_time < '2026-12-01 00:00:00'
GROUP BY time_band
ORDER BY time_band
```

### Log in

`/app/sign-in`

**Demo accounts to try** (query · 3 rows)

```sql
(SELECT c.name, c.email, c.member_id, COUNT(s.sale_id) AS purchases
 FROM Customer c
 JOIN Sale s ON s.member_id = c.member_id AND s.sale_time < '2026-12-01 00:00:00'
 GROUP BY c.customer_id, c.name, c.email, c.member_id
 ORDER BY purchases DESC, c.customer_id
 LIMIT 2)
UNION ALL
(SELECT c.name, c.email, c.member_id, 0
 FROM Customer c
 WHERE c.member_id IS NULL
 ORDER BY c.customer_id
 LIMIT 1)
```

### Log in: Log in

`POST /app/sign-in`

**Find the account with this email** (query · 1 row)

```sql
SELECT customer_id, name, email, password_hash, member_id
FROM Customer
WHERE email = 'liu.peiyu@example.com'
```

**Demo accounts to try** (query · 3 rows)

```sql
(SELECT c.name, c.email, c.member_id, COUNT(s.sale_id) AS purchases
 FROM Customer c
 JOIN Sale s ON s.member_id = c.member_id AND s.sale_time < '2026-12-01 00:00:00'
 GROUP BY c.customer_id, c.name, c.email, c.member_id
 ORDER BY purchases DESC, c.customer_id
 LIMIT 2)
UNION ALL
(SELECT c.name, c.email, c.member_id, 0
 FROM Customer c
 WHERE c.member_id IS NULL
 ORDER BY c.customer_id
 LIMIT 1)
```

### Sign up

`/app/sign-up`

Nothing more than the queries above.

### Sign up: Create account

`POST /app/sign-up`

**Creating an account** (one transaction)

```sql
START TRANSACTION;

INSERT INTO Customer (name, email, password_hash, member_id, created_at)
VALUES ('Lin Mei-Hua', 'lin.meihua@example.com', '(the password hash, not shown)', NULL, '2026-11-30 21:22:21');

COMMIT;
```
