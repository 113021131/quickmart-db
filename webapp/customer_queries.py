"""The SELECTs behind the customer app (/app) and the staff's Online orders and Customer
service pages. Everything that changes data is in customer_actions.py.

Anyone can see the shop: products, prices, stock and stores. The queries about one person
(their account, orders, messages) always filter on that person's customer_id, so changing
a number in the address never shows someone else's order or chat.

Member prices are not stored: a member pays 90% of the shelf price, rounded down to a whole
dollar, FLOOR(p.unit_price * 0.9). The order keeps the price that was actually paid
(Online_Order_Item.unit_price), the way Sale_Item does.

Each function returns db.run_query()'s result plus a title, so a screen can show its SQL.
"""
from datetime import timedelta
from decimal import Decimal

from db import run_query, sales_end

MEMBER_RATE = Decimal("0.9")      # members pay 90%: 10% off every item in an app order
DELIVERY_FEE = Decimal(60)        # NT$ per delivery; free for members
POPULAR_DAYS = 30                 # "Popular" = most units sold at the store in the last 30 days

SORTS = {                         # the Sort menu: its value -> ORDER BY
    "popular": "sold_30_days DESC, p.product_name",
    "price": "p.unit_price, p.product_name",
    "price_desc": "p.unit_price DESC, p.product_name",
    "name": "p.product_name",
}

PRICE_BANDS = {                   # the Price filter: its value -> (label, more than, up to) in NT$
    "up-to-30": ("NT$30 or less", None, 30),
    "30-to-50": ("NT$31 to 50", 30, 50),
    "50-to-100": ("NT$51 to 100", 50, 100),
    "over-100": ("Over NT$100", 100, None),
}


def _query(conn, title, sql, params):
    return {"title": title, **run_query(conn, sql, params)}


def member_price(price):
    """The same rule as the SQL: 35 -> 31 (31.5 rounded down)."""
    return (Decimal(price) * MEMBER_RATE).to_integral_value(rounding="ROUND_FLOOR")


def like_pattern(text):
    """'100%' -> '%100\\%%': LIKE's wildcards in the search text are taken literally."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# ---------------------------------------------------------------- stores and categories

def stores(conn):
    return _query(conn, "Stores", """
SELECT store_id, store_name, city, district, address, open_24h
FROM Store
ORDER BY store_id""", {})


def categories(conn):
    return _query(conn, "Categories, with how many products each has", """
SELECT c.category_id, c.category_name, COUNT(p.product_id) AS products
FROM Category c
LEFT JOIN Product p ON p.category_id = c.category_id
GROUP BY c.category_id, c.category_name
ORDER BY c.category_id""", {})


# ---------------------------------------------------------------- products

def products(conn, store_id, today, q="", category_id=None, price_band=None, price_from=None,
             price_to=None, in_stock=False, sort="popular", limit=None,
             title="Products, with the stock at your store"):
    """The shop: products with their price, member price, stock at the chosen store, and
    units sold there in the last 30 days (for "Popular"). The filters add WHERE lines.
    The price is either one of PRICE_BANDS or a range typed in (price_from, price_to, both included)."""
    if price_band in PRICE_BANDS:
        _, price_over, price_to = PRICE_BANDS[price_band]
        price_from = None
    else:
        price_over = None
    filters = "\n".join(line for line, used in [
        ("  AND p.product_name LIKE %(pattern)s", bool(q)),
        ("  AND p.category_id = %(category_id)s", category_id is not None),
        ("  AND p.unit_price > %(price_over)s", price_over is not None),
        ("  AND p.unit_price >= %(price_from)s", price_from is not None),
        ("  AND p.unit_price <= %(price_to)s", price_to is not None),
        ("  AND ss.quantity > 0", in_stock),
    ] if used)
    limit_line = "LIMIT %(limit)s" if limit else ""
    return _query(conn, title, f"""
SELECT p.product_id, p.product_name, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level,
       COALESCE(sold.units, 0)                 AS sold_30_days
FROM Product p
JOIN Category c ON c.category_id = p.category_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %(store_id)s
LEFT JOIN (SELECT si.product_id, SUM(si.quantity) AS units
           FROM Sale s
           JOIN Sale_Item si ON si.sale_id = s.sale_id
           WHERE s.store_id = %(store_id)s
             AND s.sale_time >= %(since)s AND s.sale_time < %(until)s
           GROUP BY si.product_id) sold ON sold.product_id = p.product_id
WHERE TRUE
{filters}
ORDER BY {SORTS[sort]}
{limit_line}""", {
        "member_rate": MEMBER_RATE, "store_id": store_id,
        "since": today - timedelta(days=POPULAR_DAYS - 1), "until": sales_end(today),
        "pattern": like_pattern(q), "category_id": category_id,
        "price_over": price_over, "price_from": price_from, "price_to": price_to,
        "limit": limit})


def products_named(conn, names, store_id):
    """Products found by their names, with the stock at a store. Home uses it for the pairs
    from Q4 (products bought together), which come back as names."""
    return _query(conn, "The products in those pairs, with the stock at your store", """
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s)  AS member_price,
       ss.quantity                             AS in_stock,
       ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %(store_id)s
WHERE p.product_name IN %(names)s
ORDER BY p.product_name""", {"member_rate": MEMBER_RATE, "store_id": store_id, "names": tuple(sorted(names))})


def product(conn, product_id):
    return _query(conn, "The product", """
SELECT p.product_id, p.product_name, p.barcode, p.category_id, c.category_name,
       p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s) AS member_price
FROM Product p
JOIN Category c ON c.category_id = p.category_id
WHERE p.product_id = %(product_id)s""", {"member_rate": MEMBER_RATE, "product_id": product_id})


def product_stock(conn, product_id):
    """The product's stock at every store (NULL where a store doesn't sell it)."""
    return _query(conn, "Its stock at every store", """
SELECT st.store_id, st.store_name, st.district, st.open_24h,
       ss.quantity AS in_stock, ss.reorder_level
FROM Store st
LEFT JOIN Store_Stock ss ON ss.store_id = st.store_id AND ss.product_id = %(product_id)s
ORDER BY st.store_id""", {"product_id": product_id})


def bought_with(conn, product_id, store_id, limit=4):
    """What other shoppers most often buy in the same purchase (Q4's idea, for one product)."""
    return _query(conn, "Often bought with it", """
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level,
       COUNT(*)    AS times_together
FROM Sale_Item a
JOIN Sale_Item b ON b.sale_id = a.sale_id AND b.product_id <> a.product_id
JOIN Product   p ON p.product_id = b.product_id
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %(store_id)s
WHERE a.product_id = %(product_id)s
GROUP BY p.product_id, p.product_name, p.category_id, p.unit_price, ss.quantity, ss.reorder_level
ORDER BY times_together DESC, p.product_name
LIMIT %(limit)s""", {"member_rate": MEMBER_RATE, "product_id": product_id,
                     "store_id": store_id, "limit": limit})


def cart_products(conn, product_ids, store_id):
    """The products in the cart, with their prices and the stock at the chosen store."""
    return _query(conn, "Your cart: prices, and the stock at your store", """
SELECT p.product_id, p.product_name, p.category_id,
       p.unit_price,
       FLOOR(p.unit_price * %(member_rate)s) AS member_price,
       ss.quantity AS in_stock, ss.reorder_level
FROM Product p
LEFT JOIN Store_Stock ss ON ss.product_id = p.product_id AND ss.store_id = %(store_id)s
WHERE p.product_id IN %(product_ids)s
ORDER BY p.product_name""", {"member_rate": MEMBER_RATE, "store_id": store_id,
                             "product_ids": tuple(product_ids)})


# ---------------------------------------------------------------- accounts

def account_by_email(conn, email):
    """Logging in: the account with this email. The password is checked in Python against
    the stored hash; MySQL never sees the password."""
    return _query(conn, "Find the account with this email", """
SELECT customer_id, name, email, password_hash, member_id
FROM Customer
WHERE email = %(email)s""", {"email": email})


def account(conn, customer_id):
    """Who is logged in, and their member card if they have one."""
    return _query(conn, "Who is logged in", """
SELECT c.customer_id, c.name, c.email, c.created_at, c.member_id,
       m.phone, m.joined_at
FROM Customer c
LEFT JOIN Member m ON m.member_id = c.member_id
WHERE c.customer_id = %(customer_id)s""", {"customer_id": customer_id})


# ---------------------------------------------------------------- online orders: one customer

ORDER_TOTALS = """SUM(oi.quantity)                                  AS items,
       SUM(oi.quantity * oi.unit_price)                  AS paid_for_items,
       SUM(oi.quantity * (p.unit_price - oi.unit_price)) AS member_discount,
       SUM(oi.quantity * oi.unit_price) + o.delivery_fee AS total"""


def my_orders(conn, customer_id, open_only=False, limit=None):
    """This customer's orders, newest first. Open = not completed or cancelled yet."""
    open_line = "  AND o.status IN ('Placed', 'Ready')" if open_only else ""
    limit_line = "LIMIT %(limit)s" if limit else ""
    return _query(conn, "Your open orders" if open_only else "Your orders, newest first", f"""
SELECT o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
       o.sale_id, s.sale_time AS completed_at,
       st.store_name, o.delivery_fee,
       {ORDER_TOTALS}
FROM Online_Order o
JOIN Store             st ON st.store_id  = o.store_id
JOIN Online_Order_Item oi ON oi.order_id  = o.order_id
JOIN Product           p  ON p.product_id = oi.product_id
LEFT JOIN Sale         s  ON s.sale_id    = o.sale_id
WHERE o.customer_id = %(customer_id)s
{open_line}
GROUP BY o.order_id, o.status, o.fulfilment, o.placed_at, o.ready_at, o.cancelled_at,
         o.sale_id, s.sale_time, st.store_name, o.delivery_fee
ORDER BY o.placed_at DESC, o.order_id DESC
{limit_line}""", {"customer_id": customer_id, "limit": limit})


def my_order(conn, customer_id, order_id):
    """One order of this customer: the order, and its items. Both check the customer, so
    someone else's order number shows nothing."""
    head = _query(conn, "The order", """
SELECT o.order_id, o.status, o.fulfilment, o.delivery_address, o.delivery_fee,
       o.payment_method, o.placed_at, o.ready_at, o.cancelled_at,
       o.sale_id, s.sale_time AS completed_at,
       st.store_id, st.store_name, st.address, st.city, st.open_24h,
       e.name AS handed_over_by
FROM Online_Order o
JOIN Store         st ON st.store_id    = o.store_id
LEFT JOIN Sale     s  ON s.sale_id      = o.sale_id
LEFT JOIN Employee e  ON e.employee_id  = s.employee_id
WHERE o.order_id = %(order_id)s AND o.customer_id = %(customer_id)s""",
                  {"order_id": order_id, "customer_id": customer_id})
    items = _query(conn, "What's in the order", """
SELECT p.product_id, p.product_name, p.category_id,
       oi.quantity, oi.unit_price, p.unit_price AS shelf_price,
       oi.quantity * oi.unit_price AS amount
FROM Online_Order_Item oi
JOIN Online_Order o ON o.order_id   = oi.order_id
JOIN Product      p ON p.product_id = oi.product_id
WHERE oi.order_id = %(order_id)s AND o.customer_id = %(customer_id)s
ORDER BY p.product_name""", {"order_id": order_id, "customer_id": customer_id})
    return head, items


# ---------------------------------------------------------------- online orders: the staff board

def order_board(conn, store_id, today):
    """Every open order, and the ones finished today, for the staff's Online orders page."""
    store_line = "  AND o.store_id = %(store_id)s" if store_id else ""
    return _query(conn, "Open orders, and orders finished today", f"""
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
       OR s.sale_time >= %(today)s
       OR o.cancelled_at >= %(today)s)
{store_line}
GROUP BY o.order_id, o.status, o.fulfilment, o.delivery_address, o.delivery_fee,
         o.payment_method, o.placed_at, o.ready_at, o.cancelled_at, o.sale_id,
         s.sale_time, e.name, o.store_id, st.store_name, c.customer_id, c.name, c.member_id
ORDER BY o.placed_at, o.order_id""", {"store_id": store_id, "today": today})


def order_board_items(conn, order_ids):
    return _query(conn, "What's in those orders", """
SELECT oi.order_id, p.product_name, oi.quantity
FROM Online_Order_Item oi
JOIN Product p ON p.product_id = oi.product_id
WHERE oi.order_id IN %(order_ids)s
ORDER BY oi.order_id, p.product_name""", {"order_ids": tuple(order_ids) or (0,)})


def store_employees(conn, store_id=None):
    """Who can hand over an order (staff of its store) or answer the chat (anyone)."""
    store_line = "WHERE e.store_id = %(store_id)s" if store_id else ""
    return _query(conn, "Staff", f"""
SELECT e.employee_id, e.name, e.position, e.store_id, st.store_name
FROM Employee e
JOIN Store st ON st.store_id = e.store_id
{store_line}
ORDER BY e.store_id, FIELD(e.position, 'Store Manager', 'Shift Lead', 'Cashier'), e.employee_id""",
                  {"store_id": store_id})


# ---------------------------------------------------------------- chat

def messages(conn, customer_id):
    """One customer's conversation with customer service, oldest first."""
    return _query(conn, "The conversation", """
SELECT m.message_id, m.employee_id, m.body, m.sent_at, m.read_at,
       e.name AS staff_name, st.store_name AS staff_store
FROM Chat_Message m
LEFT JOIN Employee e  ON e.employee_id = m.employee_id
LEFT JOIN Store    st ON st.store_id   = e.store_id
WHERE m.customer_id = %(customer_id)s
ORDER BY m.message_id""", {"customer_id": customer_id})


def unread_replies(conn, customer_id):
    """Replies from staff this customer hasn't seen yet (the number on the chat icon)."""
    return _query(conn, "Replies you haven't read", """
SELECT COUNT(*) AS unread
FROM Chat_Message
WHERE customer_id = %(customer_id)s
  AND employee_id IS NOT NULL
  AND read_at IS NULL""", {"customer_id": customer_id})


def conversations(conn):
    """The staff inbox: one row per customer who has written, waiting ones first. A
    conversation is waiting when its latest message is from the customer."""
    return _query(conn, "Conversations, waiting for a reply first", """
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
ORDER BY waiting DESC, m.sent_at DESC""", {})


def customer_for_staff(conn, customer_id):
    """The customer at the top of a conversation: who they are, their open orders."""
    head = _query(conn, "The customer", """
SELECT c.customer_id, c.name, c.email, c.member_id, c.created_at
FROM Customer c
WHERE c.customer_id = %(customer_id)s""", {"customer_id": customer_id})
    orders = _query(conn, "Their open orders", """
SELECT o.order_id, o.status, o.fulfilment, o.placed_at, st.store_name
FROM Online_Order o
JOIN Store st ON st.store_id = o.store_id
WHERE o.customer_id = %(customer_id)s AND o.status IN ('Placed', 'Ready')
ORDER BY o.placed_at""", {"customer_id": customer_id})
    return head, orders
