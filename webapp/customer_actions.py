"""Everything in the customer app that changes data: accounts, membership, online orders
and chat messages. Each function is ONE transaction (like checkout.py): either every
statement happens or none does.

The life of an online order:

    Placed --staff: Mark ready--> Ready --staff: Hand over--> Completed  (it becomes a Sale)
    Placed or Ready --Cancel--> Cancelled          (the customer can cancel only while Placed)

Stock: placing an order takes its items off the store's shelf (Store_Stock goes down), so
two customers can't both order the last one. Cancelling puts them back. Handing it over
doesn't change the stock again: it saves a Sale and its Sale_Items at the prices the
customer paid, so the order counts in the dashboard and the reports and earns points.

Every function returns what it did plus "sql": the statements MySQL ran (sql_doc.py writes
them into docs/webapp-sql.md).
"""
import re

import pymysql

from customer_queries import DELIVERY_FEE, MEMBER_RATE

FULFILMENTS = ("Pickup", "Delivery")
PAYMENT_METHODS = ("LINE Pay", "Credit Card", "Cash")   # Cash: when you pick it up, or on delivery
MAX_PER_PRODUCT = 20      # of one product in one order
MAX_LINES = 30            # different products in one order
MAX_MESSAGE = 1000        # characters, as in Chat_Message.body
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]+")
PHONE = re.compile(r"09\d{8}")                         # a Taiwan mobile number, as Member stores it
DUPLICATE = 1062                                        # MySQL: a UNIQUE value is already taken


class ActionError(Exception):
    """Something the customer or staff member can fix. status: 400 bad input, 404 no such
    order, 409 the data doesn't allow it (not enough stock, already handed over...)."""

    def __init__(self, message, status=400, field=None, details=None):
        super().__init__(message)
        self.message, self.status, self.field, self.details = message, status, field, details


class Transaction:
    """with Transaction(conn) as tx: tx.run(sql, params) ... -> COMMIT, or ROLLBACK on any
    error. tx.sql keeps every statement as MySQL ran it."""

    def __init__(self, conn, hide=None):
        self.conn, self.hide, self.statements = conn, hide, ["START TRANSACTION;"]

    def __enter__(self):
        self.conn.begin()
        self.cur = self.conn.cursor()
        return self

    def run(self, sql, params=None):
        shown = self.cur.mogrify(sql.strip(), params)
        if self.hide:  # a password hash is never written out, not even in the SQL doc
            shown = shown.replace(self.hide, "(the password hash, not shown)")
        self.statements.append(shown + ";")
        self.cur.execute(sql, params)
        return self.cur

    def __exit__(self, kind, error, traceback):
        self.cur.close()
        if kind is None:
            try:
                self.conn.commit()
            except Exception:
                self.conn.rollback()
                raise
            self.statements.append("COMMIT;")
        else:
            self.conn.rollback()
        return False

    @property
    def sql(self):
        return "\n\n".join(self.statements)


# ---------------------------------------------------------------- accounts

def check_new_account(name, email, password):
    """The sign-up form's rules. Returns (name, email) cleaned up, or raises ActionError."""
    name, email = " ".join(name.split()), email.strip().lower()
    if not name:
        raise ActionError("Enter your name.", field="name")
    if len(name) > 60:
        raise ActionError("Use at most 60 characters for your name.", field="name")
    if not email:
        raise ActionError("Enter your email address.", field="email")
    if len(email) > 254 or not EMAIL.fullmatch(email):
        raise ActionError("Enter an email address like name@example.com.", field="email")
    if len(password) < 8:
        raise ActionError("Use at least 8 characters for your password.", field="password")
    if len(password) > 128:
        raise ActionError("Use at most 128 characters for your password.", field="password")
    return name, email


def create_account(conn, name, email, password_hash, now):
    with Transaction(conn, hide=password_hash) as tx:
        try:
            tx.run("""
INSERT INTO Customer (name, email, password_hash, member_id, created_at)
VALUES (%s, %s, %s, NULL, %s)""", (name, email, password_hash, now))
        except pymysql.IntegrityError as e:
            if e.args[0] == DUPLICATE:
                raise ActionError("There's already an account with this email. Log in instead.",
                                  status=409, field="email") from None
            raise
        customer_id = tx.cur.lastrowid
    return {"customer_id": customer_id, "sql": tx.sql}


def normalize_phone(text):
    """'0912-345-678', '0912 345 678', '+886 912 345 678' and '912345678' all become
    '0912345678', the way Member stores phone numbers."""
    digits = "".join(ch for ch in text if ch in "0123456789")
    if digits.startswith("886") and len(digits) in (12, 13):   # +886 912..., +886 0912...
        digits = digits[3:]
    if len(digits) == 9 and digits.startswith("9"):             # the leading 0 left out
        digits = "0" + digits
    return digits


def join_membership(conn, customer_id, phone_text, now):
    """Make a member card for this account: a new Member row, linked to the account."""
    phone = normalize_phone(phone_text)
    if not phone_text.strip():
        raise ActionError("Enter your mobile number.", field="phone")
    if not PHONE.fullmatch(phone):
        raise ActionError("Enter a Taiwan mobile number: 10 digits starting with 09, "
                          "like 0912-345-678.", field="phone")
    with Transaction(conn) as tx:
        account = tx.run("""
SELECT customer_id, name, member_id
FROM Customer
WHERE customer_id = %s
FOR UPDATE""", (customer_id,)).fetchone()
        if account is None:
            raise ActionError("Log in again to join.", status=404)
        if account["member_id"] is not None:
            raise ActionError("You're already a member.", status=409)
        try:
            tx.run("""
INSERT INTO Member (name, phone, joined_at)
VALUES (%s, %s, %s)""", (account["name"], phone, now))
        except pymysql.IntegrityError as e:
            if e.args[0] == DUPLICATE:
                raise ActionError("This phone number is already on a member card. If the card is "
                                  "yours, ask at the counter to add it to your account.",
                                  status=409, field="phone") from None
            raise
        member_id = tx.cur.lastrowid
        tx.run("""
UPDATE Customer
SET member_id = %s
WHERE customer_id = %s AND member_id IS NULL""", (member_id, customer_id))
    return {"member_id": member_id, "sql": tx.sql}


# ---------------------------------------------------------------- online orders

def check_cart(cart):
    """{product_id: quantity} from the session. Raises ActionError if it can't be ordered."""
    if not cart:
        raise ActionError("Your cart is empty.")
    if len(cart) > MAX_LINES:
        raise ActionError(f"An order can have at most {MAX_LINES} different products.")
    for product_id, quantity in cart.items():
        if not isinstance(product_id, int) or not isinstance(quantity, int) or not 1 <= quantity <= MAX_PER_PRODUCT:
            raise ActionError(f"Each product can be ordered 1 to {MAX_PER_PRODUCT} times.")


def place_order(conn, customer_id, store_id, fulfilment, address, payment_method, cart, now):
    """Save the order and take its items off the store's shelf."""
    if fulfilment not in FULFILMENTS:
        raise ActionError("Choose pickup or delivery.", field="fulfilment")
    address = " ".join((address or "").split()) if fulfilment == "Delivery" else None
    if fulfilment == "Delivery" and not address:
        raise ActionError("Enter the address to deliver to.", field="address")
    if address and len(address) > 200:
        raise ActionError("Use at most 200 characters for the address.", field="address")
    if payment_method not in PAYMENT_METHODS:
        raise ActionError("Choose how you'll pay.", field="payment")
    check_cart(cart)
    product_ids = sorted(cart)  # lock rows in the same order every time, to avoid deadlocks

    with Transaction(conn) as tx:
        # 1. Members get member prices and free delivery.
        account = tx.run("""
SELECT customer_id, member_id
FROM Customer
WHERE customer_id = %s""", (customer_id,)).fetchone()
        if account is None:
            raise ActionError("Log in again to place your order.", status=404)
        is_member = account["member_id"] is not None
        store = tx.run("SELECT store_id, store_name FROM Store WHERE store_id = %s", (store_id,)).fetchone()
        if store is None:
            raise ActionError("Choose a store.", field="store")

        # 2. Read and LOCK the store's stock of these products (see checkout.py).
        stock = {row["product_id"]: row for row in tx.run("""
SELECT ss.product_id, p.product_name, p.unit_price,
       FLOOR(p.unit_price * %s) AS member_price,
       ss.quantity
FROM Store_Stock ss
JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = %s AND ss.product_id IN %s
ORDER BY ss.product_id
FOR UPDATE OF ss""", (MEMBER_RATE, store_id, product_ids)).fetchall()}

        # 3. Every product must be on this store's shelf, enough of it.
        short = [{"product_id": pid, "product_name": stock[pid]["product_name"] if pid in stock else None,
                  "wanted": cart[pid], "in_stock": stock[pid]["quantity"] if pid in stock else 0}
                 for pid in product_ids if pid not in stock or cart[pid] > stock[pid]["quantity"]]
        if short:
            raise ActionError(f"{store['store_name']} doesn't have enough of everything in your cart.",
                              status=409, field="cart", details={"short": short})

        # 4. The order and its items, at the price the customer pays.
        fee = DELIVERY_FEE if fulfilment == "Delivery" and not is_member else 0
        tx.run("""
INSERT INTO Online_Order (customer_id, store_id, fulfilment, delivery_address, delivery_fee,
                          payment_method, status, placed_at)
VALUES (%s, %s, %s, %s, %s, %s, 'Placed', %s)""",
               (customer_id, store_id, fulfilment, address, fee, payment_method, now))
        order_id = tx.cur.lastrowid
        for pid in product_ids:
            price = stock[pid]["member_price"] if is_member else stock[pid]["unit_price"]
            tx.run("""
INSERT INTO Online_Order_Item (order_id, product_id, quantity, unit_price)
VALUES (%s, %s, %s, %s)""", (order_id, pid, cart[pid], price))

        # 5. Take the items off the shelf. "quantity >= %s" guards against going below 0.
        for pid in product_ids:
            tx.run("""
UPDATE Store_Stock
SET quantity = quantity - %s
WHERE store_id = %s AND product_id = %s AND quantity >= %s""", (cart[pid], store_id, pid, cart[pid]))
            if tx.cur.rowcount != 1:
                raise ActionError("The stock changed while you were ordering. Try again.", status=409)
    return {"order_id": order_id, "sql": tx.sql}


def _lock_order(tx, order_id, customer_id=None):
    customer_line = " AND customer_id = %s" if customer_id is not None else ""
    params = (order_id, customer_id) if customer_id is not None else (order_id,)
    order = tx.run(f"""
SELECT order_id, customer_id, store_id, status, payment_method
FROM Online_Order
WHERE order_id = %s{customer_line}
FOR UPDATE""", params).fetchone()
    if order is None:
        raise ActionError(f"There's no order {order_id}.", status=404)
    return order


DONE = {"Completed": "has already been handed over", "Cancelled": "is already cancelled"}


def cancel_order(conn, order_id, now, customer_id=None):
    """Cancel, and put the items back on the shelf. With customer_id (the customer cancels):
    only their own order, and only before the store has packed it."""
    with Transaction(conn) as tx:
        order = _lock_order(tx, order_id, customer_id)
        if order["status"] in DONE:
            raise ActionError(f"Order {order_id} {DONE[order['status']]}.", status=409)
        if customer_id is not None and order["status"] != "Placed":
            raise ActionError(f"The store has already packed order {order_id}, so it can't be "
                              "cancelled here. Send us a message and we'll sort it out.", status=409)
        tx.run("""
UPDATE Store_Stock ss
JOIN Online_Order_Item oi ON oi.product_id = ss.product_id
SET ss.quantity = ss.quantity + oi.quantity
WHERE oi.order_id = %s AND ss.store_id = %s""", (order_id, order["store_id"]))
        tx.run("""
UPDATE Online_Order
SET status = 'Cancelled', cancelled_at = %s
WHERE order_id = %s""", (now, order_id))
    return {"order_id": order_id, "sql": tx.sql}


def mark_ready(conn, order_id, now):
    """Staff: the order is packed (and, for a delivery, on its way)."""
    with Transaction(conn) as tx:
        order = _lock_order(tx, order_id)
        if order["status"] != "Placed":
            raise ActionError(f"Order {order_id} {DONE.get(order['status'], 'is already ready')}.", status=409)
        tx.run("""
UPDATE Online_Order
SET status = 'Ready', ready_at = %s
WHERE order_id = %s""", (now, order_id))
    return {"order_id": order_id, "sql": tx.sql}


def complete_order(conn, order_id, employee_id, now):
    """Staff: the customer has the order. It becomes a Sale, with the order's items at the
    prices the customer paid, on their member card if they have one."""
    with Transaction(conn) as tx:
        order = _lock_order(tx, order_id)
        if order["status"] == "Placed":
            raise ActionError(f"Order {order_id} isn't packed yet. Mark it ready first.", status=409)
        if order["status"] in DONE:
            raise ActionError(f"Order {order_id} {DONE[order['status']]}.", status=409)
        employee = tx.run("""
SELECT e.employee_id, e.name
FROM Employee e
WHERE e.employee_id = %s AND e.store_id = %s""", (employee_id, order["store_id"])).fetchone()
        if employee is None:
            raise ActionError("Choose who is handing the order over: someone who works at its store.",
                              field="employee")
        member = tx.run("SELECT member_id FROM Customer WHERE customer_id = %s",
                        (order["customer_id"],)).fetchone()["member_id"]
        tx.run("""
INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method)
VALUES (%s, %s, %s, %s, %s)""", (order["store_id"], employee_id, member, now, order["payment_method"]))
        sale_id = tx.cur.lastrowid
        tx.run("""
INSERT INTO Sale_Item (sale_id, product_id, quantity, unit_price)
SELECT %s, product_id, quantity, unit_price
FROM Online_Order_Item
WHERE order_id = %s""", (sale_id, order_id))
        tx.run("""
UPDATE Online_Order
SET status = 'Completed', sale_id = %s
WHERE order_id = %s""", (sale_id, order_id))
    return {"order_id": order_id, "sale_id": sale_id, "member_id": member,
            "employee": employee["name"], "sql": tx.sql}


# ---------------------------------------------------------------- chat

def check_message(body):
    body = (body or "").strip()
    if not body:
        raise ActionError("Write a message first.", field="body")
    if len(body) > MAX_MESSAGE:
        raise ActionError(f"Keep a message under {MAX_MESSAGE:,} characters.", field="body")
    return body


def send_message(conn, customer_id, body, now, employee_id=None):
    """A message in this customer's conversation: from the customer (employee_id None), or
    a staff reply. Writing also means having read everything before it."""
    body = check_message(body)
    with Transaction(conn) as tx:
        if employee_id is not None and tx.run("SELECT employee_id FROM Employee WHERE employee_id = %s",
                                              (employee_id,)).fetchone() is None:
            raise ActionError("Choose who is replying.", field="employee")
        if tx.run("SELECT customer_id FROM Customer WHERE customer_id = %s", (customer_id,)).fetchone() is None:
            raise ActionError(f"There's no customer {customer_id}.", status=404)
        tx.run("""
INSERT INTO Chat_Message (customer_id, employee_id, body, sent_at)
VALUES (%s, %s, %s, %s)""", (customer_id, employee_id, body, now))
        message_id = tx.cur.lastrowid
        _mark_read(tx, customer_id, now, by_staff=employee_id is not None)
    return {"message_id": message_id, "sql": tx.sql}


def mark_read(conn, customer_id, now, by_staff):
    """The customer opened their chat (staff replies are now read), or staff opened the
    conversation (the customer's messages are now read). Returns the statement, or None
    when there was nothing new to mark."""
    with Transaction(conn) as tx:
        changed = _mark_read(tx, customer_id, now, by_staff)
    return {"title": "Mark the new messages as read", "sql": tx.statements[1],
            "row_count": changed, "rows_label": "changed"} if changed else None


def _mark_read(tx, customer_id, now, by_staff):
    who = "employee_id IS NULL" if by_staff else "employee_id IS NOT NULL"
    tx.run(f"""
UPDATE Chat_Message
SET read_at = %s
WHERE customer_id = %s AND {who} AND read_at IS NULL""", (now, customer_id))
    return tx.cur.rowcount
