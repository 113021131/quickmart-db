# Webpage (Stage 2, optional, extra points)

A Flask + MySQL webpage that runs on localhost: the six staff pages from the [project plan](../docs/project-plan.md), the JSON API behind them, and the **customer app** at `/app`: QuickMart's shop for customers, on a phone or a laptop (see [Customer app](#customer-app)). Two more staff pages, **Online orders** and **Customer service**, are the store's side of the app, and **Inventory** shows each product's cost, price and stock, and changes the stock.

The pages don't show their SQL. Every query and transaction they run is in [docs/webapp-sql.md](../docs/webapp-sql.md), screen by screen, ready to paste into MySQL Workbench. After changing a query, run `python sql_doc.py` in this folder to write it again.

The plan says to build on the 11/24 tutorial template. That template isn't in the repo yet, so these pages are plain Flask templates: the HTML is in `templates/`, the look in `static/style.css`. If the template is uploaded later, the pages can be moved onto it.

| File | What it does |
|---|---|
| `app.py` | The Flask app: the JSON API under `/api`, error pages, and the `reset-db` command |
| `pages.py` | The six staff page routes and Inventory, and the number formats (NT$1,234 · 69.7%) |
| `stock.py` | Inventory's **+** and **−**: adds to or takes away from one product's stock in one transaction, never below 0 |
| `service.py` | The staff side of the customer app: the **Online orders** and **Customer service** pages |
| `customer.py` | The customer app under `/app`: shop, cart, checkout, orders, chat, logging in and signing up |
| `membership.py` | Joining as a member, and the member's screens: card, receipts, *Your shopping* |
| `customer_queries.py` | The customer app's SELECTs: products and stock, the cart, orders, messages, and the staff's order board and inbox |
| `customer_actions.py` | The customer app's transactions: sign up, join, place, cancel, mark ready and hand over an order, send a message. Each one returns the SQL it ran |
| `sql_doc.py` | Opens every screen on the `quickmart_test` database, presses every button, and writes the SQL MySQL ran to `docs/webapp-sql.md` |
| `member_queries.py` | One member's card, points, receipts, stores and shopping habits |
| `barcode.py` | Draws the member card's Code 128 barcode as an SVG |
| `templates/` | The HTML of each page. `base.html` is the layout around every staff page; `_macros.html` has the tables, filters and the restock flags. `app/` holds the customer app's screens; `online_orders.html` and `customer_service.html` are the staff pages that go with it |
| `static/` | `style.css`; `app.js` (filters, chart tooltips); `checkout.js` (the cart and the sale); `customer.css` (the customer app's look, phone and laptop); `customer.js` (adding to the cart and sending a message without reloading); `live.js` (pages that update themselves); `fonts/` (M PLUS Rounded 1c, under the SIL Open Font License in `OFL.txt`) |
| `charts.py` | The geometry of the dashboard's revenue-by-hour chart (an SVG drawn by the template) |
| `reports.py` | The SQL: Q1–Q8 from `queries/queries.sql` with their dates and store turned into parameters, plus the dashboard queries |
| `checkout.py` | The checkout transaction: saves the sale and lowers the stock together, or does nothing |
| `params.py` | Reads and checks the URL parameters (dates, store, limits) |
| `db.py` | Reads `.env`, opens the MySQL connection, runs a query and keeps the SQL it ran (for the API and the SQL doc) |
| `tests/` | 342 tests of the pages, the API, the checkout, Inventory and the customer app. They use a separate `quickmart_test` database, so your own data is never touched |

## Setup

1. Load the database first (README "Quick start": `schema.sql`, then `seed.sql`).
2. In a terminal, inside the `webapp` folder:
   ```
   python -m venv .venv
   ```
   Activate it: `.venv\Scripts\activate` on Windows, `source .venv/bin/activate` on Mac.
   ```
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and put your MySQL password in it. `.env` is in `.gitignore`, so it is never uploaded.
4. Start the server:
   ```
   python app.py
   ```
   Open <http://127.0.0.1:5000>. You should see today's dashboard. If the password is wrong or MySQL isn't running, the page says so. The customer app is at <http://127.0.0.1:5000/app>.

   If port 5000 is taken (on a Mac, AirPlay Receiver uses it), add `PORT=5001` to `.env` and open <http://127.0.0.1:5001> instead.

### Opening the app on a phone

1. Connect the phone and the laptop to the same Wi-Fi.
2. Add `HOST=0.0.0.0` to `.env` and start `python app.py` again. It prints the address to type on the phone, like `http://192.168.1.23:5000/app`. The laptop can keep using <http://127.0.0.1:5000>.
3. On Windows, if a window asks whether Python may use the network, allow it on private networks.
4. If the phone can't open the page, the Wi-Fi may stop devices from reaching each other (school and café networks often do). Turn on the phone's hotspot, connect the laptop to it, start `python app.py` again and use the new address it prints.

While `HOST` is set, Flask's debugger is off: through it, anyone on the same Wi-Fi could run code on the laptop. Remove `HOST` from `.env` after the demo.

To see the phone layout without a phone, open the app in Chrome on the laptop, press F12, then Ctrl+Shift+M (Cmd+Shift+M on a Mac) and pick a phone.

**Before the demo**, put the original sample data back (this deletes every sale made through the webpage):
```
flask --app app reset-db
```

**Run the tests** (the MySQL user in `.env` must be allowed to create the `quickmart_test` database; root is):
```
python -m pytest
```

## Pages

| Page | URL | What it shows | Query | Filters |
|---|---|---|---|---|
| Dashboard | `/` | Checkouts, units, revenue and profit for one day; revenue by hour; sales per store | dashboard | day, store |
| Checkout | `/checkout` | The point of sale: scan products (or press **+**), pick the cashier, the member (or scan their member card) and payment, then **Complete sale** | INSERT + UPDATE | store |
| Restock alerts | `/restock` | Products at or below their reorder level, with the supplier to call; slow-moving stock | Q1, Q8 | store, as of |
| Inventory | `/inventory` | Each product's cost, price, profit per unit, margin and stock; the stock's value at cost and at price. **−** and **+** take stock away or add it | inventory + UPDATE | store, find a product |
| Reports | `/reports` | Profit by category; best-selling category in each time of day; employee ranking | Q3, Q2, Q7 | store, dates |
| Bought together | `/bought-together` | Product pairs bought in the same checkout most often | Q4 | dates, at least, top |
| Suppliers & members | `/suppliers-members` | Late and short deliveries per supplier; top members | Q5, Q6 | dates, top (members) |
| Online orders | `/online-orders` | The customer app's orders by stage: **New**, **Ready**, **Done today**. **Mark ready**, then **Hand over**, which saves the order as a sale | order board + UPDATE, INSERT | store |
| Customer service | `/customer-service` | The customers' conversations, the ones waiting for a reply first, and a reply box | conversations + INSERT | customer |

The header stays at the top while a page scrolls, so the other pages are always one click away.

On **Restock alerts**, each product gets a flag for how urgent it is: a red circle with a cross for *Out of stock*, a red triangle for *Very low* (half the reorder level or less), an amber triangle for *Low* (at or below the reorder level). **Checkout** shows the same flags next to the stock.

The filters are in the URL (`/restock?store_id=3`), so a filtered page can be bookmarked or reloaded. The chart also works with the keyboard: Tab to it, then use the arrow keys.

Online orders and Customer service update themselves every few seconds, so a new order or message from a phone appears without reloading.

### Inventory

One store at a time (the first one until you choose another). Each row has a box with **1** in it between **−** and **+**: type how many, then press **+** to add them to the stock (a delivery came in, a recount found more) or **−** to take them away (broken, expired, a recount found fewer). The page opens again at that row with what changed, such as *Added 24 Green Tea 600ml: 32 → 56 in stock*, and says when the product goes onto or off Restock alerts.

- **One transaction** (`stock.py`): it locks the product's `Store_Stock` row (`SELECT ... FOR UPDATE`), checks, and changes `quantity`. A checkout of the same product at the same moment waits for it, so neither change is lost.
- **Never below 0.** Taking away more than is left is refused (*Only 32 Green Tea 600ml in stock, so 33 can't be taken away. Nothing changed.*), and **−** is greyed out at 0. One press adds or takes away at most 1,000.
- **Enter does nothing** in the box: only **+** and **−** change the stock, so a stray Enter can't.
- **No history.** The schema has no table for these changes, so the page shows the stock as it is now, not who changed it or why. Logging them would need a new table (a change to `schema.sql` for the whole team).
- The totals at the top (products, units, the stock's value at cost and at price) follow the search: with *tea* in **Find a product**, they are the totals of the teas.

## Demo

The demo story from the project plan, step by step:

1. `flask --app app reset-db --december` (the sample data, plus made-up sales for 1 to 15 December: see [Sales for 1 to 15 December](#sales-for-1-to-15-december)), then `python app.py`.
2. Open **Restock alerts** and pick *QuickMart Asia University*: Green Tea 600ml is not on the list.
3. Open **Checkout**. Type `green` in *Find a product*, press **+** next to Green Tea 600ml ten times (or type 10). The total is NT$250.
4. Press **Complete sale**. The receipt shows the stock going from 32 to 22 (the reorder level is 24) and says Green Tea is now on Restock alerts. The transaction behind it, from `START TRANSACTION` to `COMMIT`, is under *Checkout: Complete sale* in [docs/webapp-sql.md](../docs/webapp-sql.md).
5. Press **See Restock alerts**: Green Tea 600ml is there, flagged *Low*, with 22 in stock.
6. Back on the **Dashboard**, today's revenue is NT$250 higher.

To show that nothing half-saves, try selling more than is left (for example 50 Green Tea): the sale is refused with "Not enough stock", and no stock changes.

## Customer app

QuickMart's shop for customers, at <http://127.0.0.1:5000/app>. On a phone it has a tab bar at the bottom; on a laptop (900 px and wider) a bar at the top that stays while the page scrolls, and the shop's filters down the side. Every screen ends with a footer: the categories, your orders and card, the stores, and the photo credits. The SQL of every screen is in [docs/webapp-sql.md](../docs/webapp-sql.md).

**Who can do what**

- **Anyone**, without an account: look around the shop, search and filter, see a product's stock at every store, choose a store, and fill a cart.
- **With an account**: order, follow and cancel orders, and chat with the store. Sign up with name, email and password; log in with email and password. Logging in keeps the cart.
- **Members**: joining is optional and free, on **Membership**, with a mobile number. Members get 10% off everything in app orders (rounded down to a whole NT$), free delivery, 1 point for every full NT$50 in one purchase (at the counter or in the app), the member card with its barcode, their receipts, and *Your shopping*. The 10% is for app orders only: prices at the staff **Checkout** don't change.

| Screen | URL | Who | What it shows |
|---|---|---|---|
| Home | `/app/` | everyone | Your store, the categories, what sells most at your store; for members the card and *Picked for you*; your open orders |
| Shop | `/app/shop` | everyone | Search, category, highest price, *In stock at your store*, and sorting by popularity, price or name. A search with nothing in the chosen category shows what it finds in the other categories. Once a product is in the cart, its **Add** turns into **− 1 +** |
| Product | `/app/shop/<id>` | everyone | The price (and the member price), **− 1 +** for how many to add, the stock at every store, *Often bought with it* |
| Stores | `/app/stores` | everyone | The 5 stores. The one you choose packs your orders and decides the stock shown |
| Cart | `/app/cart` | everyone | Quantities and the total; **Log in to order**, or **Check out** |
| Check out | `/app/checkout` | account | Pickup (free) or delivery (NT$60, free for members), how you'll pay (simulated: nothing is charged), the total |
| Orders | `/app/orders`, `/app/orders/<id>` | account | Each order's progress (placed, ready, picked up or delivered) and what's in it. **Cancel order** works until the store has packed it. For members, also the newest **In-store purchases** (with the card at the counter), linked to their receipts |
| Chat | `/app/chat` | account | Messages with the store staff; replies appear by themselves |
| Account | `/app/account` | account | Your account and membership; a guest goes to **Log in** |
| Log in, Sign up | `/app/sign-in`, `/app/sign-up` | everyone | The form, with the demo accounts under **Demo accounts** |
| Membership | `/app/membership` | everyone | What members get, and joining |
| Card | `/app/card` | members | The barcode to scan at the counter, points per month, the latest purchases |
| Receipts | `/app/receipts`, `/app/receipts/<id>` | members | Every purchase, at the counter and in the app, by month, with its points |
| Your shopping | `/app/insights` | members | This month's spending by kind of product, and when you shop |

### Sample accounts

Every member in the sample data has an account, and five customers have an account without a member card. They all use the password **`quickmart`**. The log-in screen offers three of them, each with a **Fill in** button:

| Name | Email | |
|---|---|---|
| Liu Pei-Yu | `liu.peiyu@example.com` | Member with the most purchases: 164 points |
| Chiu Wei-Ting | `chiu.weiting@example.com` | Member; two orders handed over on 30 Nov (order 4, a delivery, and order 5, a pickup) and a chat with the store |
| Kao Ting-Yu | `kao.tingyu@example.com` | No member card; wrote a message nobody has answered yet |

The other emails follow the same pattern: family name, a dot, given name, as in `hung.yuting@example.com`.

### How it works

**Orders.** Placing an order takes its items off the store's shelf at once (`Store_Stock`), so two customers can't both get the last one; cancelling puts them back. Staff see the order on **Online orders**: **Mark ready** once it's packed (or out for delivery), then **Hand over** once the customer has it. Handing over saves it as a sale (`Sale` and `Sale_Item`, at the prices the customer paid), so it counts on the dashboard and in the reports, and a member gets the points.

**Pages that update themselves.** Orders, the chat and the two staff pages ask the server every 4 seconds whether anything changed (`static/live.js`) and swap in only the parts that did. A screen reader announces the change. Nothing is swapped while you're typing in it or have it open.

**Accounts.** Passwords are kept as salted scrypt hashes (from Werkzeug), never as the password. A wrong email and a wrong password get the same message, so nobody can use the log-in form to find out who has an account. Every form under `/app` carries a secret token, so another website can't send forms to the app in someone's name. Logging in is kept in a signed cookie: set `SECRET_KEY` in `.env` to stay logged in when the server restarts.

**Only your own data.** Every query that reads an order, a message or a receipt has `WHERE ... customer_id = <you>` (or `member_id`). Someone else's order number gives the same answer as one that doesn't exist: "You have no order 2."

**Points.** Points aren't stored anywhere. They are counted from the receipts: every full NT$50 in one purchase earns 1 point (`FLOOR(total / 50)`), so NT$99 earns 1 and NT$100 earns 2.

**The card's barcode.** The card number is `QM` and the member ID in 6 digits (member 87 is `QM000087`). `barcode.py` draws it as a Code 128 barcode, which any barcode scanner or phone barcode app reads. The staff **Checkout** page has a **Member card** box: a USB barcode scanner types the number and presses Enter (like a keyboard), and the member is chosen.

**Scanning products.** Each product has a 13-digit barcode (`Product.barcode`, printed under its name on **Checkout**). A scanner types it into the **Find a product or barcode** box and presses Enter: one of that product goes into the sale, and the box empties for the next scan. Scanning it again adds another. Typing all 13 digits and pressing Enter does the same, without a scanner. A digit typed while the cursor is on a button or a payment choice starts a new scan in that box, so no scan is lost. A scan while the cursor is still in a quantity box or the **Member card** box also adds the product, and that box keeps what it had. A barcode no product has gets a red message, and nothing is added.

### Demo: phone and laptop

1. `flask --app app reset-db --december`, then `python app.py`. For a real phone, see [Opening the app on a phone](#opening-the-app-on-a-phone).
2. **Laptop:** open **Online orders**, and **Customer service** in a second tab.
3. **Phone:** open `/app` without logging in. Look around the **Shop**, open a product to see its stock at every store, and add two products to the cart. In the cart, press **Log in to order**.
4. Press **Fill in** next to Chiu Wei-Ting, then **Log in**. The cart is still there. Choose **Delivery** (free: Chiu Wei-Ting is a member), type an address and press **Place order**. The transaction is under *Checkout: Place order* in [docs/webapp-sql.md](../docs/webapp-sql.md).
5. **Laptop:** the order appears under **New** by itself. Press **Mark ready**.
6. **Phone:** within a few seconds the order says *On its way to you*. Press **Ask about this order**, write a question and send it.
7. **Laptop:** in **Customer service** the conversation is at the top, *Waiting for a reply*. Answer it: the reply appears on the phone, and the laptop shows *Seen*.
8. **Laptop:** on **Online orders**, choose who hands it over and press **Hand over**. The order is now a sale.
9. **Phone:** the order says *Delivered*. **Card** has the new points and **Receipts** the purchase. On the laptop, the **Dashboard** counts it.

### Demo: the member card at the counter

1. **Phone:** log in as Liu Pei-Yu. **Card** shows **164 points** and the barcode.
2. **Laptop:** open **Checkout** and pick the store *QuickMart Taichung Station*. In **Member card**, type `QM000087` and press Enter (or scan the phone screen with a barcode scanner): the member becomes Liu Pei-Yu.
3. Scan Pork Chop Rice twice, or type its barcode and press Enter twice, or press **+** twice (NT$198 in all), then **Complete sale**.
4. **Phone:** reload **Card**: **167 points** (NT$198 earns 3). **Receipts** has the new purchase, with *+3 points*.

The new receipt is in time order among today's receipts. The sample data runs until 23:14 on 30 Nov, so a sale made at 14:05 sits between the 16:06 and 11:11 receipts, not always at the top.

## "Today"

"Today" is the real date. A checkout or an online order is saved with the real date and time, so it shows up on today's dashboard and in Q1's "sold in the last 7 days" right away, and the older sales stay on their own days. When the Dashboard shows today, and when Restock alerts are as of today, the page updates by itself every few seconds, so a sale at any till appears without pressing reload.

To look back: the Dashboard has Previous day, Next day and Today buttons, and a day without sales links to the latest day that has some. Reports, Bought together and Top members have quick dates (Last 7 days, This month, Last month, This year).

### Sales for 1 to 15 December

The sample data ends on 2026-11-30. So that a demo in December still has a busy "today", "Last 7 days" and "This month", `database/add_december_sales.py` adds made-up sales for 1 to 15 December to your database: about 53 checkouts a day, like October and November. In the `webapp` folder:

```
flask --app app reset-db --december                 # reload the sample data and add them
python ..\database\add_december_sales.py            # or add them to the data you have now
python ..\database\add_december_sales.py --remove   # take them away again
```

- **A sale counts once the clock reaches its time.** All 15 days are in the database, but every page counts only the sales up to now (`db.sales_cutoff()`). At 14:00 on 11 December the dashboard shows that morning's sales, and the afternoon's appear one by one as their times come, together with the sales you make in the app.
- **They follow the sample data's patterns**: each store's busy hours and days, its cashiers, what it sells at each time of day, members and payment methods, products bought together. Nothing is sold from an empty shelf.
- **Stock stays as it is.** December deliveries (two per store and supplier, all arrived by 10 December) bring back exactly what December sells, so `Store_Stock` doesn't change: Restock alerts and the checkout demo above work the same.
- **October and November don't change**, so Q1-Q4 and Q6-Q8 in `queries.sql` give the same rows. Q5 (supplier performance) counts every delivery, so it includes December's.
- `--remove` takes away only the rows the script added (their numbers are in `database/december_sales_added_<database>.json`, which git ignores): sales made in the app stay. If the database was reloaded since, they are gone already, and adding them again just works. The tests use their own database, without the December sales.

`APP_TODAY=2026-11-30` in `.env` pins "today" to that day instead: a new sale is then saved on 2026-11-30 with the current time. The tests and `sql_doc.py` pin it, so their numbers never change.

## API

Every report answers with the same shape:

```json
{
  "query": "Q1",
  "title": "Restock alert",
  "params": {"start": "2026-11-24", "end": "2026-12-01", "store_id": 3},
  "sql": "SELECT st.store_name, ... WHERE s.sale_time >= '2026-11-24' ... AND ss.store_id = 3 ...",
  "columns": ["store_name", "product_name", "in_stock", "..."],
  "rows": [{"store_name": "QuickMart Fengjia", "product_name": "Oolong Tea 600ml", "in_stock": 3, "...": "..."}],
  "row_count": 6
}
```

`sql` is exactly what MySQL ran, with the values filled in, so it can be pasted into MySQL Workbench as it is. Use `columns` for the table header order.

All parameters are optional. Dates look like `2026-11-30`; `start` and `end` are both included.

| Page | Endpoint | Query | Parameters (default) |
|---|---|---|---|
| Dashboard | `GET /api/dashboard` | per store + by hour | `day` (today), `store_id` |
| Checkout | `GET /api/stores` | | |
| | `GET /api/stores/<id>/employees` | | cashiers first |
| | `GET /api/stores/<id>/products` | | with price and stock |
| | `GET /api/members` | | `q`: search by name or phone |
| Inventory | `GET /api/stores/<id>/inventory` | inventory | `q`: part of a name or a barcode |
| | `GET /api/payment-methods` | | |
| | `POST /api/checkout` | INSERT + UPDATE | see below |
| Restock alerts | `GET /api/reports/restock-alerts` | Q1 | `store_id`, `as_of` (today) |
| Reports | `GET /api/reports/best-category-by-time` | Q2 | `start`, `end` (this month), `store_id` |
| | `GET /api/reports/profit-by-category` | Q3 | `start`, `end` (this month), `store_id` |
| | `GET /api/reports/profit-by-product` | Q3, per product | `start`, `end` (this month), `store_id` |
| Bought together | `GET /api/reports/bought-together` | Q4 | `start`, `end` (last month and this month), `min_times` (20), `limit` (10) |
| Suppliers & members | `GET /api/reports/supplier-performance` | Q5 | |
| | `GET /api/reports/top-members` | Q6 | `start`, `end` (this month), `limit` (10) |
| (extra) | `GET /api/reports/employee-ranking` | Q7 | `start`, `end` (this month), `store_id` |
| (extra) | `GET /api/reports/slow-moving-stock` | Q8 | `as_of` (today), `store_id`, `max_units` (2), `limit` (15) |

With the default parameters, every report returns exactly the same rows as `queries/queries.sql`. A test checks this.

A bad parameter gets a 400 with an `error` message (`"as_of" must be a date like 2026-11-30.`). `/api/stores/<id>/...` gives a 404 for a store that doesn't exist; a report filtered by such a store just has no rows.

The dashboard answers with `{"day": ..., "totals": <report>, "by_hour": <report>}`. Hours with no sales are missing from `by_hour`, so the chart should treat them as 0.

### Checkout

```
POST /api/checkout
Content-Type: application/json

{"store_id": 1, "employee_id": 3, "member_id": null, "payment_method": "Cash",
 "items": [{"product_id": 2, "quantity": 10}]}
```

In one transaction it checks the cashier works at that store, locks the stock rows (`SELECT ... FOR UPDATE`), inserts the `Sale` and its `Sale_Item` rows, and lowers `Store_Stock`. Prices come from the `Product` table, not from the browser.

- **201**: saved. The answer has `sale_id`, `total`, each item's `stock_before` and `stock_after`, `now_needs_restock` (products now at or below their reorder level, so on Restock alerts), and `sql` (every statement in the transaction, from `START TRANSACTION` to `COMMIT`).
- **409**: not enough stock. `details.short` lists the products. Nothing was saved, not even the products that had enough.
- **400**: bad input, such as a cashier from another store or an unknown member or product. `error` says what's wrong.

Demo story check: Green Tea 600ml (product 2) at the Asia University store (1) has 32 in stock and a reorder level of 24. Selling 10 leaves 22, and it appears on `/api/reports/restock-alerts?store_id=1` right away.

### Using it from a page

```js
const res = await fetch("/api/reports/profit-by-category?store_id=1");
const report = await res.json();   // report.columns, report.rows, report.sql
```
