"""Checkout (POS): save a sale and lower the store's stock in ONE transaction.

Either every step happens or none does. If any product is short, nothing is saved:
no Sale row, no Sale_Item rows, no stock change.

Steps:
  1. Check the cashier works at this store, and the member exists (if one is given).
  2. Read and LOCK the stock rows (SELECT ... FOR UPDATE). Another checkout for the same
     products now waits until we finish, so two cashiers can't both sell the last bottle.
  3. Stop if any product isn't sold at this store or there isn't enough stock.
  4. INSERT the Sale, then one Sale_Item per product, at the product's current price.
  5. UPDATE Store_Stock to lower each quantity.
  6. COMMIT. On any error: ROLLBACK.
"""
PAYMENT_METHODS = ("Cash", "EasyCard", "Credit Card", "LINE Pay")
MAX_QUANTITY = 100


class CheckoutError(Exception):
    """A problem with the checkout request. status 400 = bad input, 409 = not enough stock."""

    def __init__(self, message, status=400, details=None):
        super().__init__(message)
        self.message, self.status, self.details = message, status, details


def merge_items(items):
    """[{"product_id": 3, "quantity": 2}, ...] -> {3: 2, ...}. The same product twice is added up,
    because Sale_Item's primary key (sale_id, product_id) allows one row per product."""
    if not isinstance(items, list) or not items:
        raise CheckoutError("Add at least one product.")
    merged = {}
    for item in items:
        try:
            product_id, quantity = int(item["product_id"]), int(item["quantity"])
        except (TypeError, KeyError, ValueError):
            raise CheckoutError('Each item needs a whole-number "product_id" and "quantity".')
        if quantity < 1:
            raise CheckoutError("Each quantity must be at least 1.")
        merged[product_id] = merged.get(product_id, 0) + quantity
        if merged[product_id] > MAX_QUANTITY:
            raise CheckoutError(f"At most {MAX_QUANTITY} of one product per checkout.")
    return merged


def checkout(conn, store_id, employee_id, member_id, payment_method, items, sale_time):
    if payment_method not in PAYMENT_METHODS:
        raise CheckoutError(f"Payment method must be one of: {', '.join(PAYMENT_METHODS)}.")
    quantities = merge_items(items)
    product_ids = sorted(quantities)  # lock rows in the same order every time, to avoid deadlocks

    executed = ["START TRANSACTION;"]  # every statement we run, for the "Show SQL" button

    def run(cur, sql, params):
        executed.append(cur.mogrify(sql, params).strip() + ";")
        cur.execute(sql, params)

    conn.begin()
    try:
        with conn.cursor() as cur:
            # 1. The cashier must work at this store; the member must exist.
            run(cur, "SELECT employee_id FROM Employee WHERE employee_id = %s AND store_id = %s",
                (employee_id, store_id))
            if cur.fetchone() is None:
                raise CheckoutError(f"Employee {employee_id} does not work at store {store_id}.")
            if member_id is not None:
                run(cur, "SELECT member_id FROM Member WHERE member_id = %s", (member_id,))
                if cur.fetchone() is None:
                    raise CheckoutError(f"Member {member_id} does not exist.")

            # 2. Read and lock this store's stock rows for these products.
            #    "FOR UPDATE OF ss" locks only the Store_Stock rows, not the Product rows.
            run(cur, """
SELECT ss.product_id, p.product_name, p.unit_price, ss.quantity, ss.reorder_level
FROM Store_Stock ss
JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = %s AND ss.product_id IN %s
ORDER BY ss.product_id
FOR UPDATE OF ss""", (store_id, product_ids))
            stock = {row["product_id"]: row for row in cur.fetchall()}

            # 3. Every product must be sold here, with enough on the shelf.
            missing = [pid for pid in product_ids if pid not in stock]
            if missing:
                raise CheckoutError(f"Not sold at store {store_id}: product {', '.join(map(str, missing))}.",
                                    details={"product_ids": missing})
            short = [{"product_id": pid, "product_name": stock[pid]["product_name"],
                      "requested": quantities[pid], "in_stock": stock[pid]["quantity"]}
                     for pid in product_ids if quantities[pid] > stock[pid]["quantity"]]
            if short:
                names = ", ".join(f'{s["product_name"]} ({s["in_stock"]} left)' for s in short)
                raise CheckoutError(f"Not enough stock: {names}.", status=409, details={"short": short})

            # 4. The sale, then its items. The price comes from Product, not from the browser.
            run(cur, """
INSERT INTO Sale (store_id, employee_id, member_id, sale_time, payment_method)
VALUES (%s, %s, %s, %s, %s)""", (store_id, employee_id, member_id, sale_time, payment_method))
            sale_id = cur.lastrowid
            for pid in product_ids:
                run(cur, """
INSERT INTO Sale_Item (sale_id, product_id, quantity, unit_price)
VALUES (%s, %s, %s, %s)""", (sale_id, pid, quantities[pid], stock[pid]["unit_price"]))

            # 5. Lower the stock. "quantity >= %s" is a second guard against going below 0.
            for pid in product_ids:
                run(cur, """
UPDATE Store_Stock
SET quantity = quantity - %s
WHERE store_id = %s AND product_id = %s AND quantity >= %s""",
                    (quantities[pid], store_id, pid, quantities[pid]))
                if cur.rowcount != 1:
                    raise CheckoutError(f"Stock changed for product {pid}; try again.", status=409)

        # 6. Everything worked: make it permanent.
        conn.commit()
        executed.append("COMMIT;")
    except Exception:
        conn.rollback()
        raise

    lines = []
    for pid in product_ids:
        row, qty = stock[pid], quantities[pid]
        left = row["quantity"] - qty
        lines.append({
            "product_id": pid,
            "product_name": row["product_name"],
            "quantity": qty,
            "unit_price": row["unit_price"],
            "line_total": row["unit_price"] * qty,
            "stock_before": row["quantity"],
            "stock_after": left,
            "reorder_level": row["reorder_level"],
            # Same test as Q1: at or below the reorder level -> it is now on Restock alerts.
            "needs_restock": left <= row["reorder_level"],
        })
    return {
        "sale_id": sale_id,
        "sale_time": sale_time,
        "store_id": store_id,
        "employee_id": employee_id,
        "member_id": member_id,
        "payment_method": payment_method,
        "items": lines,
        "total": sum(line["line_total"] for line in lines),
        "now_needs_restock": [line["product_name"] for line in lines if line["needs_restock"]],
        "sql": "\n\n".join(executed),
    }
