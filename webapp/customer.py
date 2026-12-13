"""The customer app at /app: QuickMart's shop for every customer, on a phone or a computer.

Anyone can look around: products, prices, the stock at every store, the stores. Ordering,
the order history and the chat need an account (name, email and password). A member card
is optional (membership.py): members pay 10% less in the app, get free delivery, and earn
points on every purchase.

Screen      Address                         Who can see it
Home        /app/                           everyone
Shop        /app/shop?q=&category=&...      everyone
Product     /app/shop/<id>                  everyone
Stores      /app/stores                     everyone; choosing one sets "your store"
Cart        /app/cart                       everyone; logging in keeps the cart
Check out   /app/checkout                   logged in
Orders      /app/orders, /app/orders/<id>   logged in, own orders only
Chat        /app/chat                       logged in, own conversation only
Account     /app/account                    logged in (a guest goes to Log in)
Log in      /app/sign-in, Sign up /app/sign-up

The screens run the queries in customer_queries.py; every change is one transaction in
customer_actions.py. docs/webapp-sql.md lists the SQL of every screen (made by sql_doc.py).
"""
import json
import re
import secrets
from datetime import timedelta
from decimal import Decimal
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import customer_actions as actions
import customer_queries as cq
import member_queries as mq
import reports
from db import app_now, app_today, get_db, sales_cutoff

bp = Blueprint("customer", __name__, url_prefix="/app")

SEARCH_MAX = 100                  # characters kept from a search box
DEMO_PASSWORD = "quickmart"       # every sample account's password (database/generate_seed.py)


# ---------------------------------------------------------------- who is here

def load_customer():
    """Before every /app screen: the logged-in customer (or None for a guest) in g.customer,
    and how many replies they haven't read in g.unread."""
    g.customer, g.unread = None, 0
    customer_id = session.get("customer_id")
    if type(customer_id) is not int:
        return
    conn = get_db()
    found = cq.account(conn, customer_id)
    if not found["rows"]:          # the account is gone (the database was reset)
        session.pop("customer_id", None)
        return
    unread = cq.unread_replies(conn, customer_id)
    g.customer, g.unread = found["rows"][0], unread["rows"][0]["unread"]


bp.before_request(load_customer)


def is_member():
    return bool(g.get("customer") and g.customer["member_id"])


def current_store():
    """The store the customer shops at: stock, prices and pickup are for this store. A
    guest starts at the first store; choosing one on Stores keeps it for the visit."""
    if "store" not in g:
        found = cq.stores(get_db())
        g.stores = found["rows"]
        if not g.stores:
            abort(503, "There are no stores in the database. Load seed.sql first.")
        chosen = session.get("store_id")
        g.store = next((s for s in g.stores if s["store_id"] == chosen), g.stores[0])
    return g.store


def load_header():
    """Before every /app screen: what its header shows. The store that prices, stock and
    pickup are for, and the categories for the Categories menu. A page asking for itself again
    (live.js), or a form sent by the page's own script, gets no header, so it skips them."""
    if is_live() or from_script():
        return
    current_store()
    found = cq.categories(get_db())
    g.categories = found["rows"]


bp.before_request(load_header)


def login_required(message, back=None):
    """For screens that need an account. A guest goes to log in first, then comes back
    (to `back` after a form was sent, since a form can't be "come back to")."""
    def decorate(view):
        @wraps(view)
        def wrapper(**kwargs):
            if g.customer is None:
                if is_live():   # logged out in another tab: the page stops updating
                    abort(401)
                flash(message)
                target = url_for(back) if back and request.method != "GET" else request.full_path.rstrip("?")
                return redirect(url_for("customer.sign_in", next=target))
            return view(**kwargs)
        return wrapper
    return decorate


def safe_next(target, default="customer.home"):
    """Where to go after logging in: a screen of this app, never another site."""
    if (target and (target == "/app" or target.startswith(("/app/", "/app?")))
            and "\\" not in target and target.isprintable()):
        parts = urlsplit(target)
        if not parts.scheme and not parts.netloc:
            return target
    return url_for(default)


def start_session(customer_id):
    """Log in. A fresh session (so an old session id can't be reused), keeping the cart
    and the chosen store from before logging in."""
    keep = {key: session[key] for key in ("cart", "store_id") if key in session}
    session.clear()
    session.update(keep)
    session["customer_id"] = customer_id
    session.permanent = True  # stay logged in, like an app on a phone


# ---------------------------------------------------------------- forms: CSRF and fetch

def csrf_token():
    """A secret per session that every form sends back. Another site can't know it, so it
    can't make your browser order or send a message without you."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@bp.before_app_request
def check_csrf():
    # Every form: the customer app's and the staff pages'. Not the JSON API (POST /api/checkout):
    # another site's page can't send it JSON.
    if request.method == "POST" and request.endpoint is not None and not request.path.startswith("/api/"):
        sent = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token") or ""
        expected = session.get("csrf_token", "")
        if not expected or not secrets.compare_digest(sent, expected):  # no secret yet: none can match
            abort(400, "This form was open too long, or came from another site, so it wasn't sent. "
                       "Reload the page and try again.")


def from_script():
    """True when the page's own JavaScript sent the form (it then wants JSON, not a page)."""
    return request.headers.get("X-Requested-With") == "fetch"


def is_live():
    """True when a page is asking for itself again to stay up to date (static/live.js).
    Such a request must not use anything up that is meant for the next real screen."""
    return bool(request.headers.get("X-Live"))


@bp.after_app_request
def no_store(response):
    """App screens can show someone's orders and messages: don't keep them in the browser's
    cache, so pressing Back after logging out can't bring them back."""
    if request.path == "/app" or request.path.startswith("/app/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------------------------------------------------------------- the cart (in the session)

def get_cart():
    """{product_id: quantity}. The cart lives in the session cookie, so a guest has one too."""
    cart = {}
    raw = session.get("cart")
    if isinstance(raw, dict):
        for key, value in raw.items():
            try:
                product_id, quantity = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if product_id > 0 and 1 <= quantity <= actions.MAX_PER_PRODUCT:
                cart[product_id] = quantity
    return cart


def save_cart(cart):
    if cart:
        session["cart"] = {str(k): v for k, v in cart.items()}
    else:
        session.pop("cart", None)


def cart_count():
    return sum(get_cart().values())


def cart_quantity(product_id):
    """How many of one product are in the cart: 0 if none."""
    return get_cart().get(product_id, 0)


def cart_lines(conn, cart, store):
    """The cart's products with what this customer pays, and the totals."""
    found = cq.cart_products(conn, list(cart), store["store_id"]) if cart else None
    lines = []
    for row in found["rows"] if found else []:
        quantity = cart[row["product_id"]]
        price = row["member_price"] if is_member() else row["unit_price"]
        enough = row["in_stock"] is not None and row["in_stock"] >= quantity
        lines.append({**row, "quantity": quantity, "price": price, "amount": price * quantity,
                      "shelf_amount": row["unit_price"] * quantity, "enough": enough})
    return found, lines, totals(lines)


def totals(lines, fulfilment=None):
    shelf = sum((line["shelf_amount"] for line in lines), Decimal(0))
    items = sum((line["amount"] for line in lines), Decimal(0))
    fee = cq.DELIVERY_FEE if fulfilment == "Delivery" and not is_member() else Decimal(0)
    return {"units": sum(line["quantity"] for line in lines), "shelf": shelf, "subtotal": items,
            "discount": shelf - items, "fee": fee, "total": items + fee,
            "member_saving": shelf - sum((cq.member_price(line["unit_price"]) * line["quantity"]
                                          for line in lines), Decimal(0)),
            "points": mq.points_for(items) if is_member() else 0}


# ---------------------------------------------------------------- home, shop, product, stores

TIME_BANDS = [(6, 10, "Morning"), (10, 14, "Lunch"), (14, 17, "Afternoon"), (17, 21, "Evening")]


def time_band(hour):
    """The part of the day an hour falls in, numbered as Q2 numbers them: (3, "Afternoon")."""
    for number, (start, end, name) in enumerate(TIME_BANDS, start=1):
        if start <= hour < end:
            return number, name
    return 5, "Night"


@bp.get("/")
def home():
    conn, store, today = get_db(), current_store(), app_today()
    store_id, since = store["store_id"], today - timedelta(days=cq.POPULAR_DAYS - 1)
    popular = cq.products(conn, store_id, today, in_stock=True, limit=10,
                          title="Popular: most units sold at your store in the last 30 days")

    # Q2 picks the "Right now" shelf: the category that sells best at this store at this
    # time of day (over the last 30 days), and its products that are in stock.
    band_number, band_name = time_band(app_now().hour)
    bands = reports.best_category_by_time(conn, since, today, store_id=store_id)
    bands["title"] = "Q2. " + bands["title"]
    winner = next((r for r in bands["rows"] if r["time_band"].startswith(str(band_number))), None)
    now_category = winner and next(
        (c for c in g.categories if c["category_name"] == winner["top_category"]), None)
    right_now = now_category and cq.products(
        conn, store_id, today, category_id=now_category["category_id"], in_stock=True, limit=10,
        title=f"Right now: {now_category['category_name']}, in stock at your store")

    # Q4 fills "Often bought together": the pairs come back as names, so find the products.
    pairs = reports.bought_together(conn, since, today, limit=3)
    pairs["title"] = "Q4. " + pairs["title"]
    names = {r[side] for r in pairs["rows"] for side in ("product_a", "product_b")}
    paired = cq.products_named(conn, names, store_id) if names else None
    by_name = {p["product_name"]: p for p in paired["rows"]} if paired else {}
    bundles = [{"a": by_name[r["product_a"]], "b": by_name[r["product_b"]], "times": r["times_together"]}
               for r in pairs["rows"] if r["product_a"] in by_name and r["product_b"] in by_name]

    deals = cq.products(conn, store_id, today, in_stock=True, sort="price_desc", limit=10,
                        title="Member prices: the biggest savings first")
    open_orders = cq.my_orders(conn, g.customer["customer_id"], open_only=True) if g.customer else None
    card = picks = None
    if is_member():
        card = mq.member_card(conn, g.customer["member_id"])
        picks = mq.picks_for_you(conn, g.customer["member_id"], store_id, limit=4)
    return render_template("app/home.html", store=store, popular=popular["rows"],
                           categories=g.categories, open_orders=open_orders,
                           card=card["rows"][0] if card else None, picks=picks,
                           band_name=band_name, now_category=now_category,
                           right_now=right_now["rows"] if right_now else [],
                           bundles=bundles, deals=deals["rows"])


@bp.get("/shop")
def shop():
    conn, store = get_db(), current_store()
    q = request.args.get("q", "").strip()[:SEARCH_MAX]
    category_id = _arg_int("category")
    category = next((c for c in g.categories if c["category_id"] == category_id), None)
    if category_id is not None and category is None:
        abort(404, f"There's no category {category_id} in the shop.")
    # The price: a range typed in (?min=20&max=60, whole NT$) or else one of the ranges to pick.
    low, high = _arg_int("min"), _arg_int("max")
    if low is not None and high is not None and low > high:
        low, high = high, low
    price = request.args.get("price", "")
    if price not in cq.PRICE_BANDS or low is not None or high is not None:
        price = ""
    sort = request.args.get("sort", "popular")
    if sort not in cq.SORTS:
        sort = "popular"
    in_stock = request.args.get("in_stock") == "1"
    found = cq.products(conn, store["store_id"], app_today(), q=q, category_id=category_id,
                        price_band=price or None, price_from=low, price_to=high,
                        in_stock=in_stock, sort=sort)
    products, elsewhere = found["rows"], False
    if not products and q and category:
        # Nothing in this category: the same search in every category, as a shop does.
        products = cq.products(conn, store["store_id"], app_today(), q=q,
                               price_band=price or None, price_from=low, price_to=high,
                               in_stock=in_stock, sort=sort,
                               title="The same search in every category")["rows"]
        elsewhere = bool(products)
    price_label = (cq.PRICE_BANDS[price][0] if price
                   else f"NT${low} to {high}" if low is not None and high is not None
                   else f"NT${low} and up" if low is not None
                   else f"Up to NT${high}" if high is not None else "")
    return render_template("app/shop.html", store=store, q=q, category=category,
                           categories=g.categories, price=price, price_bands=cq.PRICE_BANDS,
                           low=low, high=high, price_label=price_label, sort=sort,
                           in_stock=in_stock, products=products, elsewhere=elsewhere,
                           filter_count=int(in_stock) + int(bool(price_label)))


@bp.get("/shop/<int:product_id>")
def product(product_id):
    conn, store = get_db(), current_store()
    found = cq.product(conn, product_id)
    if not found["rows"]:
        abort(404, f"There's no product {product_id} in the shop.")
    stock = cq.product_stock(conn, product_id)
    with_it = cq.bought_with(conn, product_id, store["store_id"])
    here = next((s for s in stock["rows"] if s["store_id"] == store["store_id"]), None)
    return render_template("app/product.html", store=store, p=found["rows"][0],
                           stock=stock["rows"], here=here, with_it=with_it["rows"],
                           in_cart=get_cart().get(product_id, 0))


@bp.route("/stores", methods=["GET", "POST"])
def stores():
    conn = get_db()
    store = current_store()
    if request.method == "POST":
        chosen = next((s for s in g.stores if str(s["store_id"]) == request.form.get("store_id")), None)
        if chosen is None:
            abort(400, "Choose one of the stores.")
        session["store_id"] = chosen["store_id"]
        flash(f"Your store is now {chosen['store_name']}.")
        return redirect(safe_next(request.form.get("next"), "customer.stores"))
    visits = mq.my_stores(conn, g.customer["member_id"]) if is_member() else None
    by_store = {r["store_id"]: r for r in visits["rows"]} if visits else {}
    return render_template("app/stores.html", store=store, stores=g.stores, visits=by_store,
                           next_page=safe_next(request.args.get("next"), "customer.stores"))


SHOP_ARGS = ("q", "category", "in_stock", "price", "min", "max", "sort")


@bp.app_template_global()
def shop_url(**changes):
    """The Shop's address with the current filters, some of them changed:
    shop_url(category=3) keeps the search, filters and sort, and picks Snacks;
    shop_url(price=None) drops the price. A value can also be a list (it repeats in the address)."""
    args = {key: values for key, values in request.args.lists() if key in SHOP_ARGS}
    args.update(changes)
    kept = {}
    for key, value in args.items():
        values = [v for v in (value if isinstance(value, list) else [value]) if v not in (None, "", False)]
        if values:
            kept[key] = values
    return url_for("customer.shop", **kept)


def _arg_int(name):
    raw = request.args.get(name, "").strip()
    return int(raw) if raw.isdigit() and len(raw) < 7 else None


# ---------------------------------------------------------------- cart and checkout

@bp.route("/cart", methods=["GET", "POST"])
def cart():
    conn, store = get_db(), current_store()
    if request.method == "POST":
        return change_cart(conn)
    _, lines, sums = cart_lines(conn, get_cart(), store)
    return render_template("app/cart.html", store=store, lines=lines, sums=sums)


def change_cart(conn):
    """Add a product (action=add), set its quantity (set), or take it out (remove)."""
    cart = get_cart()
    action = request.form.get("action", "add")
    try:
        product_id = int(request.form.get("product_id", ""))
        quantity = int(request.form.get("quantity", "1"))
    except ValueError:
        abort(400, "Choose a product and a quantity.")
    found = cq.product(conn, product_id)
    if not found["rows"]:
        abort(404, f"There's no product {product_id} in the shop.")
    name = found["rows"][0]["product_name"]
    limit = actions.MAX_PER_PRODUCT
    adding = action == "add" or (action == "set" and quantity > 0)
    if adding and product_id not in cart and len(cart) >= actions.MAX_LINES:
        abort(400, f"Your cart can hold {actions.MAX_LINES} different products. Check out first.")
    if action == "add":
        new = min(cart.get(product_id, 0) + max(quantity, 1), limit)
        message = (f"Added {name}. You have the most you can order of it: {limit}."
                   if new == limit else f"Added {name} to your cart.")
        cart[product_id] = new
    elif action == "set" and 1 <= quantity <= limit:
        cart[product_id] = quantity
        message = f"{name}: {quantity} in your cart."
    elif action == "remove" or (action == "set" and quantity == 0):
        cart.pop(product_id, None)
        message = f"Took {name} out of your cart."
    else:
        abort(400, f"Choose a quantity from 1 to {limit}.")
    save_cart(cart)
    if from_script():
        count = cart_count()
        return jsonify(ok=True, message=message, count=count, quantity=cart.get(product_id, 0))
    flash(message)
    return redirect(safe_next(request.form.get("next"), "customer.cart"))


@bp.route("/checkout", methods=["GET", "POST"])
@login_required("Log in or create an account to place your order. Your cart stays as it is.")
def checkout():
    conn, store = get_db(), current_store()
    cart = get_cart()
    if not cart:
        flash("Your cart is empty. Add something from the shop first.")
        return redirect(url_for("customer.cart"))
    form = {"fulfilment": "Pickup", "address": "", "payment": "LINE Pay"}
    error = None
    if request.method == "POST":
        form = {key: request.form.get(key, "").strip() for key in form}
        try:
            placed = actions.place_order(conn, g.customer["customer_id"], store["store_id"],
                                         form["fulfilment"], form["address"], form["payment"],
                                         cart, app_now())
        except actions.ActionError as e:
            error = e
        else:
            save_cart({})
            flash(f"Order {placed['order_id']} is placed. {store['store_name']} will pack it now.")
            return redirect(url_for("customer.order", order_id=placed["order_id"]))
    _, lines, _ = cart_lines(conn, cart, store)
    sums = {how: totals(lines, how) for how in actions.FULFILMENTS}
    return render_template("app/checkout.html", store=store, lines=lines, sums=sums, form=form,
                           error=error, payment_methods=actions.PAYMENT_METHODS
                           ), (error.status if error else 200)


# ---------------------------------------------------------------- orders

@bp.get("/orders")
@login_required("Log in to see your orders.")
def orders():
    conn = get_db()
    rows = cq.my_orders(conn, g.customer["customer_id"])["rows"]
    # A member's purchases at the counter are on their card, not app orders: the newest here too.
    counter = mq.counter_purchases(conn, g.customer["member_id"])["rows"] if is_member() else []
    return render_template("app/orders.html",
                           open=[o for o in rows if o["status"] in ("Placed", "Ready")],
                           done=[o for o in rows if o["status"] not in ("Placed", "Ready")],
                           counter=counter)


@bp.get("/orders/<int:order_id>")
@login_required("Log in to see your orders.")
def order(order_id):
    head, items = cq.my_order(get_db(), g.customer["customer_id"], order_id)
    if not head["rows"]:
        # The same answer whether the order doesn't exist or is someone else's.
        abort(404, f"You have no order {order_id}.")
    o = head["rows"][0]
    lines = items["rows"]
    paid = sum((i["amount"] for i in lines), Decimal(0))
    shelf = sum((i["shelf_price"] * i["quantity"] for i in lines), Decimal(0))
    return render_template("app/order.html", o=o, items=lines, paid=paid, discount=shelf - paid,
                           total=paid + o["delivery_fee"], units=sum(i["quantity"] for i in lines),
                           points=mq.points_for(paid) if g.customer["member_id"] else 0)


@bp.post("/orders/<int:order_id>/cancel")
@login_required("Log in to see your orders.", back="customer.orders")
def cancel_order(order_id):
    try:
        actions.cancel_order(get_db(), order_id, app_now(), customer_id=g.customer["customer_id"])
    except actions.ActionError as e:
        if e.status == 404:
            abort(404, f"You have no order {order_id}.")
        flash(e.message, "error")
    else:
        flash(f"Order {order_id} is cancelled.")
    return redirect(url_for("customer.order", order_id=order_id))


# ---------------------------------------------------------------- chat

@bp.route("/chat", methods=["GET", "POST"])
@login_required("Log in to chat with customer service.")
def chat():
    conn, customer_id = get_db(), g.customer["customer_id"]
    draft, error = "", None
    if request.method == "POST":
        draft = request.form.get("body", "")
        try:
            sent = actions.send_message(conn, customer_id, draft, app_now())
        except actions.ActionError as e:
            if from_script():
                return jsonify(ok=False, error=e.message), e.status
            error = e.message
        else:
            if from_script():  # the page then reloads its messages, and this SQL with them
                return jsonify(ok=True, message_id=sent["message_id"])
            return redirect(url_for("customer.chat"))
    else:
        about = _arg_int("order")
        if about:
            draft = f"About order {about}: "
    marked = actions.mark_read(conn, customer_id, app_now(), by_staff=False)
    if marked:
        g.unread = 0
    found = cq.messages(conn, customer_id)
    return render_template("app/chat.html", messages=found["rows"], draft=draft,
                           error=error), (400 if error else 200)


# ---------------------------------------------------------------- account: log in, sign up

@bp.get("/account")
def account():
    if g.customer is None:
        return redirect(url_for("customer.sign_in"))
    return render_template("app/account.html")


@bp.route("/sign-in", methods=["GET", "POST"])
def sign_in():
    conn = get_db()
    next_page = safe_next(request.values.get("next"))
    email, error, lookup = "", None, None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not email or not password:
            error = "Enter your email and your password."
        else:
            lookup = cq.account_by_email(conn, email)
            row = lookup["rows"][0] if lookup["rows"] else None
            # The same message for a wrong email and a wrong password: nobody can use this
            # form to find out who has an account.
            if row and check_password_hash(row["password_hash"], password):
                start_session(row["customer_id"])
                flash(f"Welcome back, {row['name']}.")
                return redirect(next_page)
            error = "That email and password don't match an account. Check both, or sign up."
    elif g.customer:
        return redirect(next_page)
    demos = demo_accounts(conn)
    return render_template("app/sign_in.html", email=email, error=error, demos=demos["rows"],
                           demo_password=DEMO_PASSWORD,
                           next_page=request.values.get("next") and next_page), (400 if error else 200)


@bp.route("/sign-up", methods=["GET", "POST"])
def sign_up():
    next_page = safe_next(request.values.get("next"))
    form, error, created = {"name": "", "email": ""}, None, None
    if request.method == "POST":
        form = {"name": request.form.get("name", ""), "email": request.form.get("email", "")}
        password = request.form.get("password", "")
        try:
            name, email = actions.check_new_account(form["name"], form["email"], password)
            created = actions.create_account(get_db(), name, email,
                                             generate_password_hash(password), app_now())
        except actions.ActionError as e:
            error = e
        else:
            start_session(created["customer_id"])
            flash(f"Welcome to QuickMart, {name}. Your account is ready.")
            return redirect(next_page)
    elif g.customer:
        return redirect(next_page)
    return render_template("app/sign_up.html", form=form, error=error,
                           next_page=request.values.get("next") and next_page
                           ), (error.status if error else 200)


@bp.post("/sign-out")
def sign_out():
    session.clear()
    flash("You're logged out. Your cart was emptied too.")
    return redirect(url_for("customer.home"))


def demo_accounts(conn):
    """The sample accounts to try: the two members who shop most, and one without a card."""
    return cq._query(conn, "Demo accounts to try", """
(SELECT c.name, c.email, c.member_id, COUNT(s.sale_id) AS purchases
 FROM Customer c
 JOIN Sale s ON s.member_id = c.member_id AND s.sale_time < %(cutoff)s
 GROUP BY c.customer_id, c.name, c.email, c.member_id
 ORDER BY purchases DESC, c.customer_id
 LIMIT 2)
UNION ALL
(SELECT c.name, c.email, c.member_id, 0
 FROM Customer c
 WHERE c.member_id IS NULL
 ORDER BY c.customer_id
 LIMIT 1)""", {"cutoff": sales_cutoff()})


# ---------------------------------------------------------------- formats for the templates

@bp.app_template_global()
def stock_status(in_stock, reorder_level):
    """How a product stands at one store, for a shopper: (status, words)."""
    if in_stock is None:
        return "none", "Not sold here"
    if in_stock <= 0:
        return "out", "Out of stock"
    if reorder_level is not None and in_stock <= reorder_level:
        return "low", f"Only {in_stock} left"
    return "in", f"{in_stock} in stock"


ORDER_STEPS = {
    # status -> (words for a pickup, words for a delivery)
    "Placed": ("Order placed: the store is packing it", "Order placed: the store is packing it"),
    "Ready": ("Ready for pickup", "On its way to you"),
    "Completed": ("Picked up", "Delivered"),
    "Cancelled": ("Cancelled", "Cancelled"),
}


@bp.app_template_global()
def order_status(o):
    """An order's status in words: 'Ready for pickup', 'On its way to you', ..."""
    pickup, delivery = ORDER_STEPS[o["status"]]
    return delivery if o["fulfilment"] == "Delivery" else pickup


ART_KINDS = [   # words in a product's name -> its drawing (_ui.html, product_art). First match wins.
    (("iced",), "iced"), (("americano", "latte", "cappuccino"), "hot"),
    (("fresh milk",), "carton"), (("chocolate milk", "lemon tea", "soy milk"), "drinkbox"),
    (("yogurt drink",), "shot"), (("pudding", "greek yogurt"), "dessert"),
    (("tea 6", "water", "cola 6", "sports drink", "juice"), "bottle"),
    (("chips", "crackers", "gummy"), "bag"), (("chocolate bar", "candy"), "bar"),
    (("pineapple cake", "cookies"), "giftbox"), (("noodles",), "noodles"),
    (("bento", "pork chop", "fried rice", "curry rice"), "bento"), (("rice ball",), "riceball"),
    (("tea egg",), "egg"), (("sandwich",), "sandwich"), (("oden",), "oden"),
    (("sweet potato",), "potato"), (("croissant",), "croissant"), (("bun", "bread"), "bun"),
    (("toast",), "loaf"), (("cake slice",), "cake"),
    (("tissue", "masks", "bandages", "hand warmer"), "pack"), (("toothbrush",), "toothbrush"),
    (("razor",), "razor"), (("umbrella",), "umbrella"), (("cable",), "cable"),
    (("batteries",), "battery"), (("sanitizer", "shampoo"), "pump"),
]


@bp.app_template_global()
def art_kind(product_name):
    """Which drawing a product gets, from its name. A product no rule knows gets its
    category's drawing."""
    name = (product_name or "").lower()
    return next((kind for words, kind in ART_KINDS if any(w in name for w in words)), None)


SIZE = re.compile(r"(?:\b(\d+(?:\.\d+)?)\s?(ml|l|g|kg|pc)|\bx(\d+)|\(([SML])\))$", re.I)


@bp.app_template_filter("size_tag")
def size_tag(product_name):
    """The size printed on a product's tag: 'Oolong Tea 600ml' -> '600 ml', 'Latte (M)' ->
    'Size M', 'Tissue Pack x10' -> '10 pack'. None when the name has no size."""
    found = SIZE.search(product_name or "")
    if not found:
        return None
    amount, unit, count, cup = found.groups()
    if cup:
        return f"Size {cup.upper()}"
    if count:
        return f"{count} pack"
    return f"{amount} {unit.lower() if unit.lower() != 'l' else 'L'}"


# ---------------------------------------------------------------- photos (fetch_photos.py)

HERE = Path(__file__).resolve().parent
PHOTO_DIR = HERE / "static" / "img" / "photos"
_photos = {"mtime": None, "by_key": {}, "by_name": {}}


def photo_credits():
    """The photos fetch_photos.py saved, by key ('product-30', 'category-5', 'banner-store'),
    from static/img/photos/credits.json. Read again when the file changes, so new photos
    show up without restarting the app. No file: no photos, and every picture is drawn."""
    path = PHOTO_DIR / "credits.json"
    try:
        mtime = path.stat().st_mtime
    except FileNotFoundError:
        return {}
    if mtime != _photos["mtime"]:
        by_key = json.loads(path.read_text(encoding="utf-8"))
        by_name = {c["name"]: key for key, c in by_key.items() if c["kind"] == "product"}
        _photos.update(mtime=mtime, by_key=by_key, by_name=by_name)
    return _photos["by_key"]


@bp.app_template_global()
def photo_url(key):
    """The address of a saved photo, or None when it has none (then it is drawn)."""
    found = photo_credits().get(key)
    if not found or not (PHOTO_DIR / found["file"]).exists():
        return None
    return url_for("static", filename=f"img/photos/{found['file']}", v=found["saved"])


@bp.app_template_global()
def product_photo(category_id, name=None):
    """The photo of a product (by its name), or of a category when there is no name."""
    photo_credits()
    return photo_url(_photos["by_name"].get(name) if name else f"category-{category_id}")


@bp.get("/photos")
def photos():
    """Every photo the app can show, with what fetch_photos.py searched for: to check them,
    and to credit the photographers."""
    credits = photo_credits()
    wanted = json.loads((HERE / "photo_search.json").read_text(encoding="utf-8"))
    groups = [(title, [dict(entry, key=f"{prefix}-{entry.get('id', entry.get('key'))}") for entry in wanted[part]])
              for title, part, prefix in [("Banners", "banners", "banner"), ("Categories", "categories", "category"),
                                          ("Products", "products", "product")]]
    for _, entries in groups:
        for entry in entries:
            entry["photo"], entry["credit"] = photo_url(entry["key"]), credits.get(entry["key"])
    return render_template("app/photos.html", groups=groups)


@bp.app_template_filter("store_short")
def store_short(name):
    """QuickMart Taichung Station -> Taichung Station (inside the app, the brand is a given)."""
    return name.removeprefix("QuickMart ") or name


# For the templates. Globals, not a context processor, so imported macros can use them too.
for _name, _value in {"csrf_token": csrf_token, "cart_count": cart_count, "cart_quantity": cart_quantity,
                      "max_per_product": actions.MAX_PER_PRODUCT, "is_member": is_member,
                      "member_price": cq.member_price, "delivery_fee": cq.DELIVERY_FEE}.items():
    bp.add_app_template_global(_value, _name)
