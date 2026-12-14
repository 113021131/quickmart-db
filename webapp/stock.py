"""Changing a store's stock by hand, from the Inventory page: add some (a delivery came in,
a recount found more) or take some away (broken, expired, a recount found fewer).

Like checkout.py, it is ONE transaction: read and lock the stock row, check, change it,
COMMIT. Two staff members changing the same product at once can't lose each other's
change, and the stock never goes below 0.

It changes only Store_Stock.quantity: the schema has no table for a history of these
changes, so the page shows the stock as it is now, not who changed it.
"""
from customer_actions import ActionError, Transaction

MAX_CHANGE = 1000  # the most units one press of + or − can add or take away


def adjust_stock(conn, store_id, product_id, change):
    """Add change units (change > 0) or take -change away (change < 0) at one store.
    Returns the product, the stock before and after, and "sql": what MySQL ran."""
    if isinstance(change, bool) or not isinstance(change, int) or change == 0 or abs(change) > MAX_CHANGE:
        raise ActionError(f"Type how many: a whole number from 1 to {MAX_CHANGE:,}.")

    with Transaction(conn) as tx:
        # 1. Read and lock this store's row for the product. Another change (or a checkout)
        #    of the same product at this store now waits until we finish.
        row = tx.run("""
SELECT p.product_name, ss.quantity, ss.reorder_level
FROM Store_Stock ss
JOIN Product p ON p.product_id = ss.product_id
WHERE ss.store_id = %s AND ss.product_id = %s
FOR UPDATE OF ss""", (store_id, product_id)).fetchone()
        if row is None:
            raise ActionError(f"Store {store_id} doesn't sell product {product_id}.", status=404)

        # 2. There must be enough to take away.
        if row["quantity"] + change < 0:
            raise ActionError(f"Only {row['quantity']:,} {row['product_name']} in stock, so {-change:,} "
                              "can't be taken away. Nothing changed.", status=409)

        # 3. Change it. "quantity >= %s" is a second guard against going below 0.
        if change > 0:
            tx.run("""
UPDATE Store_Stock
SET quantity = quantity + %s
WHERE store_id = %s AND product_id = %s""", (change, store_id, product_id))
        else:
            tx.run("""
UPDATE Store_Stock
SET quantity = quantity - %s
WHERE store_id = %s AND product_id = %s AND quantity >= %s""", (-change, store_id, product_id, -change))
        if tx.cur.rowcount != 1:
            raise ActionError("The stock changed in the meantime. Try again.", status=409)

    before = row["quantity"]
    return {
        "store_id": store_id,
        "product_id": product_id,
        "product_name": row["product_name"],
        "change": change,
        "stock_before": before,
        "stock_after": before + change,
        "reorder_level": row["reorder_level"],
        "sql": tx.sql,
    }
