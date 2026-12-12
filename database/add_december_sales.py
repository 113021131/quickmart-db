r"""
Made-up sales for 1 to 15 December 2026, added to the web app's database (quickmart).

The sample data (generate_seed.py, seed.sql) ends on 30 November. The web app follows the
real date, so in December its "today", "last 7 days" and "this month" would be empty. This
adds 15 more days of checkouts so a demo on any day up to 15 December has data to show.

How the rows are made:
- The patterns come from the October-November sales already in the database: how many
  checkouts each store has on a weekday and at the weekend, at which hours, by which
  cashiers, how often a member buys, how they pay, and which products each store sells in
  each part of the day. On top of that, generate_seed.py's rules: basket sizes, products
  bought together, a second or third drink, a 10% drink promotion.
- Nothing is sold where the shelf is empty (stock 0 in Store_Stock).
- Stock: the suppliers deliver in December exactly what December sells, two deliveries per
  store and supplier, all arrived by 10 December, with each supplier's usual habits (days to
  deliver, sometimes late, sometimes short). So Store_Stock on 15 December is what it is
  now, and nothing in Store_Stock is changed.
- October and November are not touched, so Q1, Q2 and Q4 (queries/queries.sql) give the
  same results as before.
- Sales later than now are in the database already. The web app counts a sale only once the
  clock reaches its time (db.sales_cutoff), so during a demo they keep coming in.

The same random seed gives the same rows every time.

Usage, from the quickmart-db folder, with the web app's Python:
    webapp\.venv\Scripts\python database\add_december_sales.py            add them
    webapp\.venv\Scripts\python database\add_december_sales.py --remove   take them away
Or, from webapp, reload the sample data and add them in one go:
    flask --app app reset-db --december
It writes database/december_sales_added_<database>.json (which rows it added), which --remove reads.
--remove takes away only those rows: sales made through the webpage stay. If the database was
reloaded since (reset-db, or seed.sql in Workbench), the rows are gone already and adding
them again just works.
"""
import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "webapp"))
import db  # noqa: E402  (reads the database settings from webapp/.env)

FIRST_DAY, LAST_DAY = date(2026, 12, 1), date(2026, 12, 15)
DELIVERED_BY = datetime(2026, 12, 10, 20, 0)          # every December delivery has arrived by then
LEARN_FROM, LEARN_UNTIL = datetime(2026, 10, 1), datetime(2026, 12, 1)   # the sample data
SEED = 20261201

# generate_seed.py's rules, which the sample data doesn't show by itself.
BASKET_LINES = ([1, 2, 3, 4], [45, 33, 15, 7])         # products in one checkout
PAIRS = [                                              # bought together: (first, second, chance)
    ("Latte (M)", "Croissant", 0.35), ("Americano (M)", "Ham & Egg Sandwich", 0.30),
    ("Potato Chips Original", "Cola 600ml", 0.40), ("Rice Ball Tuna", "Tea Egg", 0.35),
    ("Braised Beef Noodles", "Tea Egg", 0.30), ("Chicken Bento", "Green Tea 600ml", 0.30),
    ("Oden Set", "Oolong Tea 600ml", 0.25), ("Melon Bun", "Soy Milk 400ml", 0.30),
]
MORE_THAN_ONE = (1, 7)          # Beverages and Dairy: sometimes 2 or 3, sometimes 10% off
SUPPLIER_HABITS = {             # supplier_id: (days to deliver, chance late, most days late, chance short)
    1: (3, 0.10, 2, 0.05), 2: (3, 0.15, 2, 0.05), 3: (4, 0.30, 3, 0.10), 4: (1, 0.05, 1, 0.02),
    5: (1, 0.10, 1, 0.05), 6: (2, 0.12, 1, 0.05), 7: (5, 0.55, 4, 0.35),
}


class AlreadyAdded(Exception):
    pass


def record_for(database):
    """Which rows were added to this database."""
    return HERE / f"december_sales_added_{database}.json"


def band(hour):
    """The time-of-day bands of generate_seed.py and Q2."""
    if 6 <= hour < 10:
        return "morning"
    if 10 <= hour < 14:
        return "lunch"
    if 14 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def rows(conn, sql, params=None):
    with conn.cursor() as cur:
        cur.execute(sql, params or {})
        return cur.fetchall()


# ---------------------------------------------------------------- what the sample data shows

def learn(conn):
    """The patterns of the October-November sales, as weights to pick from.

    The random picks depend on the order of the weights, and without ORDER BY MySQL may return
    the same rows in another order next time. So every list that is picked from has a fixed order:
    the order in which its rows first appear in Sale."""
    span = {"start": LEARN_FROM, "end": LEARN_UNTIL}
    p = {"stores": {}, "employees": defaultdict(dict), "hours": defaultdict(dict),
         "lines": defaultdict(lambda: defaultdict(dict))}

    for r in rows(conn, """
SELECT s.store_id, DAYOFWEEK(s.sale_time) IN (1, 7) AS weekend,
       COUNT(*) / COUNT(DISTINCT DATE(s.sale_time)) AS per_day
FROM Sale s
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY s.store_id, weekend
ORDER BY s.store_id, weekend""", span):
        p["stores"].setdefault(r["store_id"], {})["weekend" if r["weekend"] else "weekday"] = float(r["per_day"])

    for r in rows(conn, """
SELECT s.store_id, HOUR(s.sale_time) AS hour, COUNT(*) AS n
FROM Sale s
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY s.store_id, HOUR(s.sale_time)
ORDER BY MIN(s.sale_id)""", span):
        p["hours"][r["store_id"]][r["hour"]] = r["n"]

    for r in rows(conn, """
SELECT s.store_id, s.employee_id, COUNT(*) AS n
FROM Sale s
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY s.store_id, s.employee_id
ORDER BY MIN(s.sale_id)""", span):
        p["employees"][r["store_id"]][r["employee_id"]] = r["n"]

    # Which products a store sells in each part of the day: how many checkouts had them.
    for r in rows(conn, """
SELECT s.store_id, HOUR(s.sale_time) AS hour, si.product_id, COUNT(*) AS n
FROM Sale s
JOIN Sale_Item si ON si.sale_id = s.sale_id
WHERE s.sale_time >= %(start)s AND s.sale_time < %(end)s
GROUP BY s.store_id, HOUR(s.sale_time), si.product_id
ORDER BY MIN(s.sale_id), si.product_id""", span):
        lines = p["lines"][r["store_id"]][band(r["hour"])]
        lines[r["product_id"]] = lines.get(r["product_id"], 0) + r["n"]

    sales = rows(conn, """
SELECT COUNT(*) AS n, SUM(member_id IS NOT NULL) AS by_members
FROM Sale WHERE sale_time >= %(start)s AND sale_time < %(end)s""", span)[0]
    p["member_share"] = float(sales["by_members"] / sales["n"])
    # Loyal members keep coming back: weight = their checkouts (a little for the others).
    visits = {r["member_id"]: r["n"] for r in rows(conn, """
SELECT member_id, COUNT(*) AS n FROM Sale
WHERE member_id IS NOT NULL AND sale_time >= %(start)s AND sale_time < %(end)s
GROUP BY member_id""", span)}
    p["members"] = {m["member_id"]: visits.get(m["member_id"], 0) + 0.3
                    for m in rows(conn, "SELECT member_id FROM Member ORDER BY member_id")}
    p["payments"] = {r["payment_method"]: r["n"] for r in rows(conn, """
SELECT payment_method, COUNT(*) AS n FROM Sale
WHERE sale_time >= %(start)s AND sale_time < %(end)s
GROUP BY payment_method
ORDER BY MIN(sale_id)""", span)}

    p["products"] = {r["product_id"]: r for r in rows(conn, """
SELECT product_id, product_name, category_id, supplier_id, unit_price, unit_cost FROM Product""")}
    p["stock"] = {(r["store_id"], r["product_id"]): r["quantity"]
                  for r in rows(conn, "SELECT store_id, product_id, quantity FROM Store_Stock")}
    by_name = {pr["product_name"]: pid for pid, pr in p["products"].items()}
    p["pairs"] = defaultdict(list)
    for first, second, chance in PAIRS:
        p["pairs"][by_name[first]].append((by_name[second], chance))
    return p


# ---------------------------------------------------------------- the sales

def make_sales(p, rng):
    """[(store_id, employee_id, member_id, sale_time, payment, [(product_id, qty, price)])]"""
    pick = lambda weights: rng.choices(list(weights), weights=list(weights.values()), k=1)[0]  # noqa: E731
    sales = []
    day = FIRST_DAY
    while day <= LAST_DAY:
        for store_id in sorted(p["stores"]):
            on_shelf = lambda pid: p["stock"].get((store_id, pid), 0) > 0  # noqa: E731
            per_day = p["stores"][store_id]["weekend" if day.weekday() >= 5 else "weekday"]
            for _ in range(max(1, round(rng.gauss(per_day, 2)))):
                hour = pick(p["hours"][store_id])
                when = datetime.combine(day, time(hour, rng.randint(0, 59), rng.randint(0, 59)))
                member = pick(p["members"]) if rng.random() < p["member_share"] else None
                weights = {pid: n for pid, n in p["lines"][store_id][band(hour)].items() if on_shelf(pid)}
                basket = {}
                n_lines = rng.choices(*BASKET_LINES)[0]
                while len(basket) < min(n_lines, len(weights)):
                    pid = pick(weights)
                    if pid in basket:
                        continue
                    more = p["products"][pid]["category_id"] in MORE_THAN_ONE and rng.random() < 0.2
                    basket[pid] = rng.choice([2, 2, 3]) if more else 1
                    for other, chance in p["pairs"].get(pid, []):
                        if other not in basket and on_shelf(other) and rng.random() < chance:
                            basket[other] = 1
                items = []
                for pid, qty in basket.items():
                    product = p["products"][pid]
                    price = product["unit_price"]
                    if product["category_id"] in MORE_THAN_ONE and rng.random() < 0.12:
                        price = (price * Decimal("0.9")).quantize(Decimal("1"), ROUND_HALF_EVEN)
                    items.append((pid, qty, price))
                sales.append((store_id, pick(p["employees"][store_id]), member, when,
                              pick(p["payments"]), items))
        day += timedelta(days=1)
    sales.sort(key=lambda s: (s[3], s[0]))
    return sales


# ---------------------------------------------------------------- the deliveries

def make_deliveries(p, sales, rng):
    """Two deliveries per store and supplier: the first brings what sells on 1-7 December,
    the second what sells on 8-15 December. [(store, supplier, ordered, expected, received,
    [(product_id, ordered, received, unit_cost)])]"""
    sold = defaultdict(Counter)                     # (store, half) -> product -> units
    for store_id, _, _, when, _, items in sales:
        half = 1 if when.date() <= date(2026, 12, 7) else 2
        for pid, qty, _ in items:
            sold[(store_id, half)][pid] += qty
    deliveries = []
    for (store_id, half) in sorted(sold):
        for supplier_id, (lead, late, most_late, short) in SUPPLIER_HABITS.items():
            lines = sorted(pid for pid in sold[(store_id, half)]
                           if p["products"][pid]["supplier_id"] == supplier_id)
            if not lines:
                continue
            first_day = date(2026, 12, 1) if half == 1 else min(date(2026, 12, 5), date(2026, 12, 9) - timedelta(days=lead))
            ordered = datetime.combine(first_day, time(rng.randint(9, 17), rng.randint(0, 59)))
            expected = ordered + timedelta(days=lead)
            delay = rng.randint(1, most_late) if rng.random() < late else 0
            received = expected + timedelta(days=delay, hours=rng.randint(-3, 3))
            received = min(max(received, ordered + timedelta(hours=2)), DELIVERED_BY - timedelta(minutes=rng.randint(0, 90)))
            items = []
            for pid in lines:
                got = sold[(store_id, half)][pid]
                asked = got + (rng.choice([2, 4, 6]) if rng.random() < short else 0)
                items.append((pid, asked, got, p["products"][pid]["unit_cost"]))
            deliveries.append((store_id, supplier_id, ordered, expected, received, items))
    return deliveries


# ---------------------------------------------------------------- add and remove

def still_there(conn, added):
    """Are the rows the record names still the ones this script added? Not after the database
    was reloaded: then those sale numbers are free again, or belong to new checkouts."""
    low, high = added["sales"]
    found = rows(conn, """
SELECT COUNT(*) AS n,
       MAX(CASE WHEN sale_id = %(low)s  THEN sale_time END) AS first_time,
       MAX(CASE WHEN sale_id = %(high)s THEN sale_time END) AS last_time
FROM Sale WHERE sale_id BETWEEN %(low)s AND %(high)s""", {"low": low, "high": high})[0]
    return (found["n"] == high - low + 1
            and str(found["first_time"]) == added["first_sale_time"]
            and str(found["last_time"]) == added["last_sale_time"])


def add(conn, record=None, seed=SEED):
    database = rows(conn, "SELECT DATABASE() AS name")[0]["name"]
    record = record or record_for(database)
    if record.exists():
        if still_there(conn, json.loads(record.read_text(encoding="utf-8"))):
            raise AlreadyAdded(f"The December sales are in already ({record.name}). Run with --remove first.")
        record.unlink()     # the database was reloaded since: they're gone, add them again
    rng = random.Random(seed)
    p = learn(conn)
    sales = make_sales(p, rng)
    deliveries = make_deliveries(p, sales, rng)
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(sale_id), 0) AS n FROM Sale FOR UPDATE")
            first_sale = cur.fetchone()["n"] + 1
            cur.execute("SELECT COALESCE(MAX(restock_id), 0) AS n FROM Restock_Order FOR UPDATE")
            first_restock = cur.fetchone()["n"] + 1
            cur.executemany(
                "INSERT INTO Sale (sale_id, store_id, employee_id, member_id, sale_time, payment_method)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                [(first_sale + i, *s[:5]) for i, s in enumerate(sales)])
            cur.executemany(
                "INSERT INTO Sale_Item (sale_id, product_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
                [(first_sale + i, *item) for i, s in enumerate(sales) for item in s[5]])
            cur.executemany(
                "INSERT INTO Restock_Order (restock_id, store_id, supplier_id, ordered_at, expected_at,"
                " received_at, status) VALUES (%s, %s, %s, %s, %s, %s, 'Received')",
                [(first_restock + i, *d[:5]) for i, d in enumerate(deliveries)])
            cur.executemany(
                "INSERT INTO Restock_Item (restock_id, product_id, quantity_ordered, quantity_received,"
                " unit_cost) VALUES (%s, %s, %s, %s, %s)",
                [(first_restock + i, *line) for i, d in enumerate(deliveries) for line in d[5]])
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    added = {
        "database": database, "days": [FIRST_DAY.isoformat(), LAST_DAY.isoformat()],
        "sales": [first_sale, first_sale + len(sales) - 1],
        "first_sale_time": str(sales[0][3]), "last_sale_time": str(sales[-1][3]),
        "restock_orders": [first_restock, first_restock + len(deliveries) - 1],
        "added_at": datetime.now().isoformat(timespec="seconds"),
    }
    record.write_text(json.dumps(added, indent=2) + "\n", encoding="utf-8")
    units = sum(q for s in sales for _, q, _ in s[5])
    revenue = sum(q * price for s in sales for _, q, price in s[5])
    return {**added, "checkouts": len(sales), "units": units, "revenue": revenue,
            "deliveries": len(deliveries)}


def remove(conn, record=None):
    database = rows(conn, "SELECT DATABASE() AS name")[0]["name"]
    record = record or record_for(database)
    if not record.exists():
        raise FileNotFoundError(f"Nothing to remove: {record.name} isn't there, so no December sales were added.")
    added = json.loads(record.read_text(encoding="utf-8"))
    if added["database"] != database:
        raise ValueError(f"The December sales were added to {added['database']}, not {database}.")
    if not still_there(conn, added):
        record.unlink()     # the database was reloaded since: nothing of them is left
        return {"checkouts": 0, "deliveries": 0}
    sales = {"low": added["sales"][0], "high": added["sales"][1]}
    restocks = {"low": added["restock_orders"][0], "high": added["restock_orders"][1]}
    try:
        conn.begin()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM Sale_Item WHERE sale_id BETWEEN %(low)s AND %(high)s", sales)
            cur.execute("DELETE FROM Sale WHERE sale_id BETWEEN %(low)s AND %(high)s", sales)
            removed_sales = cur.rowcount
            cur.execute("DELETE FROM Restock_Item WHERE restock_id BETWEEN %(low)s AND %(high)s", restocks)
            cur.execute("DELETE FROM Restock_Order WHERE restock_id BETWEEN %(low)s AND %(high)s", restocks)
            removed_restocks = cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    record.unlink()
    return {"checkouts": removed_sales, "deliveries": removed_restocks}


def summary(done):
    return (f"Added to {done['database']}: {done['checkouts']} checkouts on 1-15 December "
            f"({done['units']} units, NT${done['revenue']:,.0f}), sales {done['sales'][0]}-{done['sales'][1]}, "
            f"and {done['deliveries']} deliveries that bring the same units back onto the shelves.")


def main():
    parser = argparse.ArgumentParser(description="Add (or remove) made-up sales for 1-15 December 2026.")
    parser.add_argument("--remove", action="store_true", help="take the added December sales away again")
    args = parser.parse_args()
    conn = db.connect()
    try:
        if args.remove:
            done = remove(conn)
            if done["checkouts"]:
                print(f"Removed {done['checkouts']} checkouts and {done['deliveries']} deliveries.")
            else:
                print("Nothing to remove: the database was reloaded since they were added.")
        else:
            print(summary(add(conn)))
    except (AlreadyAdded, FileNotFoundError, ValueError) as error:
        sys.exit(str(error))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
