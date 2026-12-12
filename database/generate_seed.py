"""
QuickMart sample data generator.

Writes seed.sql with realistic, made-up data for 5 QuickMart stores in Taichung,
covering 1 October to 30 November 2026. A fixed random seed means everyone who
runs this gets exactly the same rows, so query results are reproducible.

Built-in patterns (so the queries have something to find):
- Coffee, bakery and dairy peak in the morning; ready meals at lunch;
  snacks and instant noodles at night (only 24-hour stores sell at night).
- The Asia University store sells the most coffee; Fengjia sells more snacks.
- Some products are often bought together (latte + croissant, chips + cola...).
- Some stock is below its reorder level; some daily goods barely sell.
- DailyNeeds Wholesale delivers late and short more often than other suppliers.

For the customer app (webapp /app) it also writes app accounts, a few online orders and
customer service chats. Every member has an account, email like liu.peiyu@example.com,
and every sample account has the same password: quickmart (see webapp/README.md).
These rows come from a second random generator, so they never change the rows above.

Usage:  python generate_seed.py   ->  seed.sql
"""
import hashlib
import random
import string
from datetime import datetime, timedelta, date

random.seed(2026)

START = datetime(2026, 10, 1)
END = datetime(2026, 11, 30, 23, 59, 59)
DAYS = (END.date() - START.date()).days + 1  # 61

# ---------------------------------------------------------------- stores
stores = [
    # id, name, city, district, address, open_24h, traffic weight
    (1, "QuickMart Asia University", "Taichung", "Wufeng", "No. 512, Liufeng Rd., Wufeng Dist.", True, 1.35),
    (2, "QuickMart Wufeng Center", "Taichung", "Wufeng", "No. 88, Zhongzheng Rd., Wufeng Dist.", True, 0.85),
    (3, "QuickMart Fengjia", "Taichung", "Xitun", "No. 210, Wenhua Rd., Xitun Dist.", True, 1.25),
    (4, "QuickMart Taichung Station", "Taichung", "Central", "No. 35, Jianguo Rd., Central Dist.", True, 1.10),
    (5, "QuickMart Dali", "Taichung", "Dali", "No. 61, Guoguang Rd., Dali Dist.", False, 0.75),
]

# ---------------------------------------------------------------- employees
employee_names = [
    "Chen Yi-Ting", "Lin Wei-Jie", "Huang Shu-Fen", "Chang Chih-Hao",
    "Lee Mei-Ling", "Wang Jun-Hong", "Wu Pei-Shan", "Liu Cheng-Yu",
    "Tsai Hsin-Yi", "Yang Kuan-Ting", "Hsu Ya-Wen", "Cheng Po-Wei",
    "Kuo Hui-Chen", "Hsieh Tsung-Han", "Lai Chia-Ying", "Hung Yu-Hsuan",
    "Tseng Wen-Chi", "Chiu Ming-Hsun", "Lu Shih-Ting", "Su Chun-Kai",
]
positions = ["Store Manager", "Shift Lead", "Cashier", "Cashier"]
employees = []  # (id, store_id, name, position, hired_at)
eid = 1
for s in stores:
    for p in positions:
        hired = date(2021, 1, 1) + timedelta(days=random.randint(0, 5 * 365))
        if p == "Store Manager":
            hired = date(2019, 1, 1) + timedelta(days=random.randint(0, 3 * 365))
        employees.append((eid, s[0], employee_names[eid - 1], p, hired))
        eid += 1

# ---------------------------------------------------------------- categories & suppliers
categories = [
    (1, "Beverages"), (2, "Coffee & Tea"), (3, "Snacks"), (4, "Instant Noodles"),
    (5, "Ready Meals"), (6, "Bakery"), (7, "Dairy"), (8, "Daily Goods"),
]
suppliers = [
    # id, name, phone, email, lead_days, late_prob, max_delay, short_prob
    (1, "Island Beverage Co.", "04-2350-1101", "orders@islandbev.example", 3, 0.10, 2, 0.05),
    (2, "Highland Coffee Supply", "04-2461-2202", "sales@highlandcoffee.example", 3, 0.15, 2, 0.05),
    (3, "FormosaSnack Co.", "04-2252-3303", "orders@formosasnack.example", 4, 0.30, 3, 0.10),
    (4, "Taichung Fresh Kitchen", "04-2339-4404", "kitchen@tcfresh.example", 1, 0.05, 1, 0.02),
    (5, "GoldenGrain Bakery", "04-2471-5505", "bakery@goldengrain.example", 1, 0.10, 1, 0.05),
    (6, "Mountain Dairy Co.", "04-2380-6606", "orders@mountaindairy.example", 2, 0.12, 1, 0.05),
    (7, "DailyNeeds Wholesale", "04-2295-7707", "service@dailyneeds.example", 5, 0.55, 4, 0.35),
]
sup_by_id = {s[0]: s for s in suppliers}

# ---------------------------------------------------------------- products
# name, category_id, supplier_id, price, cost, popularity
raw_products = [
    # Beverages
    ("Oolong Tea 600ml", 1, 1, 25, 15, 1.2), ("Green Tea 600ml", 1, 1, 25, 15, 1.1),
    ("Cola 600ml", 1, 1, 35, 20, 1.0), ("Sports Drink 590ml", 1, 1, 30, 18, 0.9),
    ("Mineral Water 600ml", 1, 1, 20, 10, 1.3), ("Lemon Tea 300ml", 1, 1, 15, 9, 0.8),
    ("Apple Juice 450ml", 1, 1, 39, 24, 0.5), ("Sparkling Water 500ml", 1, 1, 35, 20, 0.5),
    # Coffee & Tea (fresh)
    ("Americano (M)", 2, 2, 45, 12, 1.3), ("Latte (M)", 2, 2, 55, 18, 1.4),
    ("Iced Americano (L)", 2, 2, 55, 14, 1.0), ("Iced Latte (L)", 2, 2, 65, 22, 0.9),
    ("Black Tea Latte (M)", 2, 2, 55, 18, 0.7), ("Cappuccino (M)", 2, 2, 60, 20, 0.5),
    # Snacks
    ("Potato Chips Original", 3, 3, 35, 20, 1.1), ("Seaweed Chips", 3, 3, 39, 22, 0.7),
    ("Chocolate Bar", 3, 3, 30, 16, 0.9), ("Pineapple Cake 2pc", 3, 3, 45, 25, 0.5),
    ("Peanut Candy", 3, 3, 29, 15, 0.4), ("Shrimp Crackers", 3, 3, 25, 13, 0.6),
    ("Gummy Bears", 3, 3, 35, 18, 0.6), ("Butter Cookies Box", 3, 3, 49, 28, 0.4),
    # Instant Noodles
    ("Braised Beef Noodles", 4, 3, 39, 22, 1.0), ("Spicy Seafood Noodles", 4, 3, 35, 20, 0.7),
    ("Sesame Oil Chicken Noodles", 4, 3, 42, 24, 0.6), ("Cup Noodles Original", 4, 3, 29, 16, 0.8),
    ("Mala Hot Pot Noodles", 4, 3, 45, 26, 0.5),
    # Ready Meals
    ("Chicken Bento", 5, 4, 89, 55, 1.1), ("Pork Chop Rice", 5, 4, 99, 60, 1.0),
    ("Rice Ball Tuna", 5, 4, 35, 20, 1.3), ("Rice Ball Salmon", 5, 4, 39, 22, 1.0),
    ("Tea Egg", 5, 4, 13, 6, 1.4), ("Ham & Egg Sandwich", 5, 4, 45, 26, 1.0),
    ("Fried Rice", 5, 4, 79, 48, 0.7), ("Curry Rice", 5, 4, 89, 55, 0.7),
    ("Oden Set", 5, 4, 60, 35, 0.6), ("Roasted Sweet Potato", 5, 4, 35, 18, 0.6),
    # Bakery
    ("Croissant", 6, 5, 35, 18, 1.0), ("Melon Bun", 6, 5, 32, 16, 0.8),
    ("Cheese Bread", 6, 5, 38, 20, 0.7), ("Red Bean Bun", 6, 5, 30, 15, 0.6),
    ("Toast Loaf", 6, 5, 55, 32, 0.4), ("Cake Slice", 6, 5, 65, 38, 0.4),
    # Dairy
    ("Fresh Milk 936ml", 7, 6, 89, 60, 0.5), ("Chocolate Milk 290ml", 7, 6, 25, 14, 0.9),
    ("Yogurt Drink", 7, 6, 25, 13, 0.8), ("Soy Milk 400ml", 7, 6, 25, 13, 1.0),
    ("Pudding", 7, 6, 25, 13, 0.6), ("Greek Yogurt", 7, 6, 45, 27, 0.4),
    # Daily Goods
    ("Tissue Pack x10", 8, 7, 39, 22, 0.6), ("Toothbrush", 8, 7, 49, 25, 0.15),
    ("Folding Umbrella", 8, 7, 199, 110, 0.10), ("USB-C Charging Cable", 8, 7, 299, 150, 0.06),
    ("Face Masks x10", 8, 7, 69, 38, 0.30), ("AA Batteries x4", 8, 7, 99, 55, 0.10),
    ("Hand Sanitizer", 8, 7, 79, 42, 0.12), ("Hand Warmer Pack", 8, 7, 25, 12, 0.20),
    ("Travel Shampoo", 8, 7, 59, 32, 0.06), ("Bandages x20", 8, 7, 49, 25, 0.05),
    ("Disposable Razor", 8, 7, 89, 45, 0.04),
]
assert len(raw_products) == 60


def ean13(n):
    """Make a valid-looking EAN-13 barcode starting with 471 (Taiwan prefix)."""
    body = f"471{n:09d}"
    total = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


products = []  # (id, cat, sup, name, barcode, price, cost, pop)
for i, (name, cat, sup, price, cost, pop) in enumerate(raw_products, start=1):
    products.append((i, cat, sup, name, ean13(100000 + i * 37), price, cost, pop))
prod_by_id = {p[0]: p for p in products}
prod_id_by_name = {p[3]: p[0] for p in products}

# Products often bought together: (first, second, probability the second is added)
pairs = [
    ("Latte (M)", "Croissant", 0.35), ("Americano (M)", "Ham & Egg Sandwich", 0.30),
    ("Potato Chips Original", "Cola 600ml", 0.40), ("Rice Ball Tuna", "Tea Egg", 0.35),
    ("Braised Beef Noodles", "Tea Egg", 0.30), ("Chicken Bento", "Green Tea 600ml", 0.30),
    ("Oden Set", "Oolong Tea 600ml", 0.25), ("Melon Bun", "Soy Milk 400ml", 0.30),
]
pair_map = {}
for a, b, p in pairs:
    pair_map.setdefault(prod_id_by_name[a], []).append((prod_id_by_name[b], p))

# ---------------------------------------------------------------- members
surnames = ["Chen", "Lin", "Huang", "Chang", "Lee", "Wang", "Wu", "Liu", "Tsai", "Yang",
            "Hsu", "Cheng", "Kuo", "Hsieh", "Lai", "Hung", "Tseng", "Chiu", "Lu", "Su",
            "Ko", "Chou", "Yeh", "Chiang", "Fang"]
given = ["Yi-Chen", "Wei-Ting", "Hsin-Yu", "Chia-Hao", "Yu-Ting", "Po-Han", "Shu-Hui",
         "Tzu-Hsuan", "Chun-Wei", "Pei-Yu", "Kai-Wen", "Ya-Ting", "Jia-Hui", "Cheng-Han",
         "Ming-Che", "Hui-Ling", "Yu-Chen", "Tsung-Yu", "An-Ni", "Sheng-Wei"]
members = []
used_phones = set()
for mid in range(1, 101):
    name = f"{random.choice(surnames)} {random.choice(given)}"
    while True:
        phone = "09" + "".join(random.choice("0123456789") for _ in range(8))
        if phone not in used_phones:
            used_phones.add(phone)
            break
    joined = datetime(2024, 1, 1) + timedelta(days=random.randint(0, 640), hours=random.randint(8, 21),
                                              minutes=random.randint(0, 59))
    members.append((mid, name, phone, joined))
# a few loyal members buy much more often (Pareto-like weights)
member_weights = [random.paretovariate(1.6) for _ in members]

# ---------------------------------------------------------------- time-of-day patterns
def band(hour):
    if 6 <= hour < 10:
        return "morning"
    if 10 <= hour < 14:
        return "lunch"
    if 14 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"

# category multipliers by time band
band_mult = {
    "morning":   {1: 0.8, 2: 2.6, 3: 0.4, 4: 0.3, 5: 1.3, 6: 2.2, 7: 1.8, 8: 0.5},
    "lunch":     {1: 1.5, 2: 0.9, 3: 0.6, 4: 0.8, 5: 2.6, 6: 0.6, 7: 0.7, 8: 0.5},
    "afternoon": {1: 1.6, 2: 1.4, 3: 1.4, 4: 0.6, 5: 0.7, 6: 0.9, 7: 0.9, 8: 0.7},
    "evening":   {1: 1.3, 2: 0.6, 3: 1.2, 4: 1.0, 5: 2.0, 6: 0.7, 7: 0.8, 8: 0.8},
    "night":     {1: 1.2, 2: 0.3, 3: 2.4, 4: 2.6, 5: 0.6, 6: 0.3, 7: 0.5, 8: 1.4},
}
# store-specific category boosts
store_mult = {
    1: {2: 1.6, 4: 1.2},   # Asia University: students love coffee and noodles
    3: {3: 1.4, 1: 1.2},   # Fengjia: night market crowd, snacks and drinks
    4: {5: 1.2, 6: 1.3},   # Taichung Station: commuters, meals and bread
}
# traffic by hour (sales per hour, relative)
hour_weight = {0: 0.25, 1: 0.15, 2: 0.10, 3: 0.08, 4: 0.08, 5: 0.15, 6: 0.5, 7: 1.4, 8: 1.6,
               9: 1.0, 10: 0.8, 11: 1.3, 12: 1.8, 13: 1.2, 14: 0.7, 15: 0.7, 16: 0.8,
               17: 1.1, 18: 1.3, 19: 1.0, 20: 0.9, 21: 0.8, 22: 0.7, 23: 0.5}

payment_methods = [("Cash", 35), ("EasyCard", 30), ("LINE Pay", 20), ("Credit Card", 15)]


def pick_weighted(items, weights):
    return random.choices(items, weights=weights, k=1)[0]


# ---------------------------------------------------------------- sales
SALES_PER_STORE_DAY = 10.5
sales, sale_items = [], []
units_sold = {}  # (store, product) -> units, used to shape stock levels
sid = 1
for day in range(DAYS):
    d = START + timedelta(days=day)
    weekend = d.weekday() >= 5
    for s in stores:
        store_id, open24, traffic = s[0], s[5], s[6]
        n_sales = max(1, int(random.gauss(SALES_PER_STORE_DAY * traffic * (1.1 if weekend else 1.0), 2)))
        hours = [h for h in range(24) if open24 or 7 <= h < 23]
        store_emps = [e for e in employees if e[1] == store_id]
        emp_weights = [0.6 if e[3] == "Store Manager" else 1.0 if e[3] == "Shift Lead" else 1.4 for e in store_emps]
        for _ in range(n_sales):
            hour = pick_weighted(hours, [hour_weight[h] for h in hours])
            t = d.replace(hour=hour, minute=random.randint(0, 59), second=random.randint(0, 59))
            b = band(hour)
            emp = pick_weighted(store_emps, emp_weights)
            member = None
            if random.random() < 0.45:
                member = pick_weighted(members, member_weights)[0]
            pay = pick_weighted([p[0] for p in payment_methods], [p[1] for p in payment_methods])
            sales.append((sid, store_id, emp[0], member, t, pay))

            # basket
            weights = []
            for p in products:
                w = p[7] * band_mult[b][p[1]] * store_mult.get(store_id, {}).get(p[1], 1.0)
                weights.append(w)
            n_lines = random.choices([1, 2, 3, 4], weights=[45, 33, 15, 7])[0]
            basket = {}
            while len(basket) < n_lines:
                p = pick_weighted(products, weights)
                if p[0] in basket:
                    continue
                qty = 1
                if p[1] in (1, 7) and random.random() < 0.2:
                    qty = random.choice([2, 2, 3])
                basket[p[0]] = qty
                for other, prob in pair_map.get(p[0], []):
                    if other not in basket and random.random() < prob:
                        basket[other] = 1
            for pid, qty in basket.items():
                prod = prod_by_id[pid]
                price = prod[5]
                # beverages and dairy sometimes on a 10% promotion
                if prod[1] in (1, 7) and random.random() < 0.12:
                    price = round(price * 0.9)
                sale_items.append((sid, pid, qty, price))
                units_sold[(store_id, pid)] = units_sold.get((store_id, pid), 0) + qty
            sid += 1

# ---------------------------------------------------------------- store stock (snapshot on 30 Nov)
reorder_by_cat = {1: 24, 2: 30, 3: 12, 4: 12, 5: 10, 6: 8, 7: 10, 8: 3}
store_stock = []
below = 0
for s in stores:
    for p in products:
        rl = reorder_by_cat[p[1]]
        sold = units_sold.get((s[0], p[0]), 0)
        r = random.random()
        if r < 0.07:                      # about 7% of rows are below reorder level
            qty = random.randint(0, max(0, rl - 1))
            below += 1
        elif p[1] == 8 and sold <= 2:     # slow daily goods pile up on the shelf
            qty = random.randint(8, 20)
        else:
            qty = rl + random.randint(2, rl * 3)
        store_stock.append((s[0], p[0], qty, rl))

# ---------------------------------------------------------------- restock orders
restocks, restock_items = [], []
rid = 1
NOW = datetime(2026, 11, 30, 23, 59, 59)
for s in stores:
    for sup in suppliers:
        sup_id, lead, late_p, max_delay, short_p = sup[0], sup[4], sup[5], sup[6], sup[7]
        sup_products = [p for p in products if p[2] == sup_id]
        # fresh food suppliers deliver more often
        n_orders = {4: 4, 5: 3, 6: 3, 2: 2, 1: 2, 3: 2, 7: 2}[sup_id]
        for k in range(n_orders):
            day_offset = int((k + random.random()) * DAYS / n_orders)
            ordered = START + timedelta(days=min(day_offset, DAYS - 1), hours=random.randint(9, 17),
                                        minutes=random.randint(0, 59))
            expected = ordered + timedelta(days=lead)
            if expected > NOW - timedelta(days=0) and ordered > NOW - timedelta(days=4):
                received = None
            else:
                delay = random.randint(1, max_delay) if random.random() < late_p else 0
                received = expected + timedelta(days=delay, hours=random.randint(-3, 3))
                if received > NOW:
                    received = None
            status = "Received" if received else "Pending"
            restocks.append((rid, s[0], sup_id, ordered, expected, received, status))
            lines = random.sample(sup_products, k=min(len(sup_products), random.randint(3, 6)))
            for p in lines:
                q = random.choice([12, 24, 24, 36, 48, 60]) if p[1] != 8 else random.choice([6, 12, 12, 24])
                if received is None:
                    qr = None
                elif random.random() < short_p:
                    qr = max(0, q - random.choice([2, 4, 6, 12]))
                else:
                    qr = q
                restock_items.append((rid, p[0], q, qr, p[6]))
            rid += 1

# ---------------------------------------------------------------- customer app: accounts
# Its own random generator: adding or changing these rows can't move the sales above.
app_rng = random.Random(20261130)
DEMO_PASSWORD = "quickmart"   # every sample account's password, written in webapp/README.md


def password_hash(password):
    """A hash in the format of werkzeug.security.generate_password_hash (scrypt with a
    16-character salt), so the webpage's check_password_hash() accepts it. The salt comes
    from app_rng, so every run writes the same hash."""
    salt = "".join(app_rng.choice(string.ascii_letters + string.digits) for _ in range(16))
    n, r, p = 2 ** 15, 8, 1
    digest = hashlib.scrypt(password.encode(), salt=salt.encode(), n=n, r=r, p=p,
                            maxmem=132 * n * r * p).hex()
    return f"scrypt:{n}:{r}:{p}${salt}${digest}"


def email_for(name, used):
    """Liu Pei-Yu -> liu.peiyu@example.com. A second Chang Pei-Yu gets chang.peiyu2@..."""
    surname, given = name.lower().split(" ", 1)
    base = f"{surname}.{given.replace('-', '')}"
    email, n = f"{base}@example.com", 1
    while email in used:
        n += 1
        email = f"{base}{n}@example.com"
    used.add(email)
    return email


customers = []  # (customer_id, name, email, password_hash, member_id, created_at)
used_emails = set()
for mid, name, phone, joined in members:          # every member signed up in the app
    customers.append((mid, name, email_for(name, used_emails), password_hash(DEMO_PASSWORD), mid, joined))
non_members = [                                    # app users without a member card
    ("Kao Ting-Yu", datetime(2026, 11, 2, 19, 4, 37)),
    ("Shih Yu-An", datetime(2026, 11, 10, 8, 31, 12)),
    ("Peng Hsiao-Wen", datetime(2026, 11, 18, 21, 47, 5)),
    ("Lo Chien-Hung", datetime(2026, 11, 24, 12, 15, 49)),
    ("Hou Mei-Hua", datetime(2026, 11, 27, 17, 52, 26)),
]
for name, created in non_members:
    customers.append((len(customers) + 1, name, email_for(name, used_emails),
                      password_hash(DEMO_PASSWORD), None, created))
member_of = {c[0]: c[4] for c in customers}

# ---------------------------------------------------------------- customer app: online orders
# An order reserves its items when it is placed: Store_Stock above is the shelf after
# orders 1 to 4 took theirs, and order 5 takes its own below. A completed order was handed
# over at the counter and became a Sale, with the member price paid. These sales come
# after the generated ones (sale_id 3295 on), so the sales above stay exactly as they are.
MEMBER_PRICE_PCT = 90      # members pay 90% of the price, rounded down to a whole dollar
DELIVERY_FEE = 60          # NT$; free for members
order_specs = [
    # customer, store, fulfilment, address, payment, status, placed, ready, cancelled, items,
    # handed over (sale time, cashier) for a completed order
    (102, 1, "Pickup", None, "Cash", "Placed",
     datetime(2026, 11, 30, 7, 52, 10), None, None, [("Latte (M)", 1), ("Croissant", 1)], None),
    (17, 3, "Delivery", "No. 100, Wenhua Rd., Xitun Dist., Taichung", "LINE Pay", "Completed",
     datetime(2026, 11, 30, 8, 5, 42), datetime(2026, 11, 30, 12, 48, 31), None,
     [("Potato Chips Original", 2), ("Cola 600ml", 2)], (datetime(2026, 11, 30, 12, 48, 34), 9)),
    (85, 4, "Pickup", None, "Credit Card", "Completed",
     datetime(2026, 11, 30, 7, 20, 3), datetime(2026, 11, 30, 7, 41, 26), None,
     [("Ham & Egg Sandwich", 1), ("Americano (M)", 1)], (datetime(2026, 11, 30, 12, 45, 40), 13)),
    (103, 2, "Delivery", "No. 18, Lane 5, Shuguang Rd., Wufeng Dist., Taichung", "Cash", "Cancelled",
     datetime(2026, 11, 29, 21, 10, 55), None, datetime(2026, 11, 29, 21, 25, 12),
     [("Braised Beef Noodles", 2), ("Tea Egg", 2)], None),
    (17, 1, "Pickup", None, "Cash", "Completed",
     datetime(2026, 11, 30, 12, 44, 55), datetime(2026, 11, 30, 12, 45, 51), None,
     [("Chicken Bento", 1), ("Face Masks x10", 1)], (datetime(2026, 11, 30, 12, 46, 36), 1)),
]
TAKES_ITS_ITEMS = {5}      # the orders whose items still come off Store_Stock here
online_orders, online_order_items, handed_over = [], [], []
for oid, (cust, store_id, how, address, pay, status, placed, ready, cancelled, items, handover) in \
        enumerate(sorted(order_specs, key=lambda o: o[6]), start=1):
    is_member = member_of[cust] is not None
    fee = DELIVERY_FEE if how == "Delivery" and not is_member else 0
    lines = []
    for name, qty in sorted(items, key=lambda i: prod_id_by_name[i[0]]):
        price = prod_by_id[prod_id_by_name[name]][5]
        paid = price * MEMBER_PRICE_PCT // 100 if is_member else price
        lines.append((prod_id_by_name[name], qty, paid))
        online_order_items.append((oid, prod_id_by_name[name], qty, paid))
    online_orders.append([oid, cust, store_id, how, address, fee, pay, status, placed, ready, cancelled, None])
    if oid in TAKES_ITS_ITEMS:
        for pid, qty, _ in lines:
            i = next(i for i, row in enumerate(store_stock) if row[:2] == (store_id, pid))
            s_id, p_id, q, rl = store_stock[i]
            store_stock[i] = (s_id, p_id, q - qty, rl)
    if handover:
        handed_over.append((handover, oid, cust, store_id, pay, lines))

# The completed orders' sales, numbered in the order they were handed over.
for (sale_time, cashier), oid, cust, store_id, pay, lines in sorted(handed_over):
    assert next(e for e in employees if e[0] == cashier)[1] == store_id   # a cashier of that store
    sales.append((sid, store_id, cashier, member_of[cust], sale_time, pay))
    sale_items += [(sid, pid, qty, paid) for pid, qty, paid in lines]
    online_orders[oid - 1][11] = sid
    sid += 1

# ---------------------------------------------------------------- customer app: chats
warmers = next(q for (s_id, p_id, q, rl) in store_stock
               if s_id == 4 and p_id == prod_id_by_name["Hand Warmer Pack"])
chat_specs = [
    # customer, employee (None = the customer wrote it), text, sent, read
    (87, None, "Hi! Do you have hand warmers at the Taichung Station store?",
     datetime(2026, 11, 29, 19, 12, 4), datetime(2026, 11, 29, 19, 15, 40)),
    (87, 14, f"Hi Pei-Yu! Yes, Taichung Station has {warmers} Hand Warmer Packs right now.",
     datetime(2026, 11, 29, 19, 16, 22), datetime(2026, 11, 29, 19, 20, 9)),
    (87, None, "Great, thank you! I'll pick some up tonight.",
     datetime(2026, 11, 29, 19, 20, 51), datetime(2026, 11, 29, 19, 23, 2)),
    (17, None, "Do online orders earn points too?",
     datetime(2026, 11, 29, 18, 30, 14), datetime(2026, 11, 29, 18, 33, 0)),
    (17, 2, "Yes! When you pick up or receive the order, it earns points like any purchase: "
            "1 point for every full NT$50.",
     datetime(2026, 11, 29, 18, 34, 37), datetime(2026, 11, 29, 18, 40, 11)),
    (101, None, "Hi, can I pay with EasyCard when I pick up an online order?",
     datetime(2026, 11, 30, 7, 58, 31), None),
]
chat_messages = [(mid, *m) for mid, m in enumerate(sorted(chat_specs, key=lambda m: m[3]), start=1)]

# ---------------------------------------------------------------- write SQL
def sql(v):
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, datetime):
        return f"'{v:%Y-%m-%d %H:%M:%S}'"
    if isinstance(v, date):
        return f"'{v:%Y-%m-%d}'"
    return "'" + str(v).replace("'", "''") + "'"


def inserts(table, cols, rows, chunk=500):
    out = []
    for i in range(0, len(rows), chunk):
        part = rows[i:i + chunk]
        values = ",\n".join("(" + ", ".join(sql(v) for v in r) + ")" for r in part)
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n{values};\n")
    return "\n".join(out)


parts = [
    "-- QuickMart sample data, generated by generate_seed.py (random seed 2026)\n",
    "-- Period: 2026-10-01 to 2026-11-30. Run schema.sql first.\n",
    "USE quickmart;\n",
    "SET FOREIGN_KEY_CHECKS = 0;\n",
    inserts("Store", ["store_id", "store_name", "city", "district", "address", "open_24h"],
            [s[:6] for s in stores]),
    inserts("Employee", ["employee_id", "store_id", "name", "position", "hired_at"], employees),
    inserts("Category", ["category_id", "category_name"], categories),
    inserts("Supplier", ["supplier_id", "supplier_name", "phone", "email"], [s[:4] for s in suppliers]),
    inserts("Product", ["product_id", "category_id", "supplier_id", "product_name", "barcode",
                        "unit_price", "unit_cost"], [p[:7] for p in products]),
    inserts("Member", ["member_id", "name", "phone", "joined_at"], members),
    inserts("Store_Stock", ["store_id", "product_id", "quantity", "reorder_level"], store_stock),
    inserts("Sale", ["sale_id", "store_id", "employee_id", "member_id", "sale_time", "payment_method"], sales),
    inserts("Sale_Item", ["sale_id", "product_id", "quantity", "unit_price"], sale_items),
    inserts("Restock_Order", ["restock_id", "store_id", "supplier_id", "ordered_at", "expected_at",
                              "received_at", "status"], restocks),
    inserts("Restock_Item", ["restock_id", "product_id", "quantity_ordered", "quantity_received",
                             "unit_cost"], restock_items),
    "-- The customer app. Every sample account's password is: quickmart\n",
    inserts("Customer", ["customer_id", "name", "email", "password_hash", "member_id", "created_at"],
            customers),
    inserts("Online_Order", ["order_id", "customer_id", "store_id", "fulfilment", "delivery_address",
                             "delivery_fee", "payment_method", "status", "placed_at", "ready_at",
                             "cancelled_at", "sale_id"], online_orders),
    inserts("Online_Order_Item", ["order_id", "product_id", "quantity", "unit_price"], online_order_items),
    inserts("Chat_Message", ["message_id", "customer_id", "employee_id", "body", "sent_at", "read_at"],
            chat_messages),
    "SET FOREIGN_KEY_CHECKS = 1;\n",
]
with open("seed.sql", "w", encoding="utf-8") as f:
    f.write("\n".join(parts))

print(f"stores={len(stores)} employees={len(employees)} products={len(products)} members={len(members)}")
print(f"store_stock={len(store_stock)} (below reorder: {below}) sales={len(sales)} sale_items={len(sale_items)}")
print(f"restock_orders={len(restocks)} restock_items={len(restock_items)}")
print(f"customers={len(customers)} online_orders={len(online_orders)} "
      f"online_order_items={len(online_order_items)} chat_messages={len(chat_messages)}")
