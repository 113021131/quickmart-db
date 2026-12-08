# Webpage (Stage 2, optional, extra points)

A Flask + MySQL webpage that runs on localhost: the six pages from the [project plan](../docs/project-plan.md), each with a **Show SQL** button, and the JSON API behind them.

The plan says to build on the 11/24 tutorial template. That template isn't in the repo yet, so these pages are plain Flask templates: the HTML is in `templates/`, the look in `static/style.css`. If the template is uploaded later, the pages can be moved onto it.

| File | What it does |
|---|---|
| `app.py` | The Flask app: the JSON API under `/api`, error pages, and the `reset-db` command |
| `pages.py` | The six webpage routes, and the number formats (NT$1,234 · 69.7%) |
| `templates/` | The HTML of each page. `base.html` is the layout around every page; `_macros.html` has the tables, filters and the Show SQL box |
| `static/` | `style.css`; `app.js` (Show SQL copy button, chart tooltips); `checkout.js` (the cart and the sale) |
| `charts.py` | The geometry of the dashboard's revenue-by-hour chart (an SVG drawn by the template) |
| `reports.py` | The SQL: Q1–Q8 from `queries/queries.sql` with their dates and store turned into parameters, plus the dashboard queries |
| `checkout.py` | The checkout transaction: saves the sale and lowers the stock together, or does nothing |
| `params.py` | Reads and checks the URL parameters (dates, store, limits) |
| `db.py` | Reads `.env`, opens the MySQL connection, runs a query and keeps its SQL for the **Show SQL** button |
| `tests/` | 104 tests of the pages, the API and the checkout. They use a separate `quickmart_test` database, so your own data is never touched |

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
   Open <http://127.0.0.1:5000>. You should see the dashboard for Mon 30 Nov 2026. If the password is wrong or MySQL isn't running, the page says so.

   If port 5000 is taken (on a Mac, AirPlay Receiver uses it), add `PORT=5001` to `.env` and open <http://127.0.0.1:5001> instead.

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
| Checkout | `/checkout` | The point of sale: pick products, cashier, member and payment, then **Complete sale** | INSERT + UPDATE | store |
| Restock alerts | `/restock` | Products at or below their reorder level, with the supplier to call; slow-moving stock | Q1, Q8 | store, as of |
| Reports | `/reports` | Profit by category; best-selling category in each time of day; employee ranking | Q3, Q2, Q7 | store, dates |
| Bought together | `/bought-together` | Product pairs bought in the same checkout most often | Q4 | dates, at least, top |
| Suppliers & members | `/suppliers-members` | Late and short deliveries per supplier; top members | Q5, Q6 | dates, top (members) |

Every table and chart has a **Show SQL** box underneath: the exact SQL MySQL ran, with the filter values filled in, and a **Copy** button. It can be pasted into MySQL Workbench as it is.

The filters are in the URL (`/restock?store_id=3`), so a filtered page can be bookmarked or reloaded. The chart also works with the keyboard: Tab to it, then use the arrow keys.

## Demo

The demo story from the project plan, step by step:

1. `flask --app app reset-db`, then `python app.py`.
2. Open **Restock alerts** and pick *QuickMart Asia University*: Green Tea 600ml is not on the list.
3. Open **Checkout**. Type `green` in *Find a product*, press **+** next to Green Tea 600ml ten times (or type 10). The total is NT$250.
4. Press **Complete sale**. The receipt shows the stock going from 32 to 22 (the reorder level is 24) and says Green Tea is now on Restock alerts. **Show transaction SQL** shows every statement, from `START TRANSACTION` to `COMMIT`.
5. Press **See Restock alerts**: Green Tea 600ml is there, with 22 in stock.
6. Back on the **Dashboard**, today's revenue is NT$250 higher.

To show that nothing half-saves, try selling more than is left (for example 50 Green Tea): the sale is refused with "Not enough stock", and no stock changes.

## "Today"

The sample data ends on 2026-11-30, so the app treats that day as today (`APP_TODAY` in `.env`). "This month" means November 2026, and a checkout is saved with the date 2026-11-30 and the current time. That way a new sale shows up on the dashboard and in Q1's "sold in the last 7 days" right away. Set `APP_TODAY=` (empty) to use the real date.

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

`sql` is exactly what MySQL ran, with the values filled in. The **Show SQL** button can display it, and it can be pasted into MySQL Workbench as it is. Use `columns` for the table header order.

All parameters are optional. Dates look like `2026-11-30`; `start` and `end` are both included.

| Page | Endpoint | Query | Parameters (default) |
|---|---|---|---|
| Dashboard | `GET /api/dashboard` | per store + by hour | `day` (today), `store_id` |
| Checkout | `GET /api/stores` | | |
| | `GET /api/stores/<id>/employees` | | cashiers first |
| | `GET /api/stores/<id>/products` | | with price and stock |
| | `GET /api/members` | | `q`: search by name or phone |
| | `GET /api/payment-methods` | | |
| | `POST /api/checkout` | INSERT + UPDATE | see below |
| Restock alerts | `GET /api/reports/restock-alerts` | Q1 | `store_id`, `as_of` (today) |
| Reports | `GET /api/reports/best-category-by-time` | Q2 | `start`, `end` (this month), `store_id` |
| | `GET /api/reports/profit-by-category` | Q3 | `start`, `end` (this month), `store_id` |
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
