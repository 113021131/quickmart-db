# Webpage (Stage 2, optional, extra points)

A Flask + MySQL webpage that runs on localhost. **The back end is done:** a JSON API for every page in the [project plan](../docs/project-plan.md). The front-end pages come next. They will be built on the template from the 11/24 tutorial, which is not added yet.

| File | What it does |
|---|---|
| `app.py` | The Flask app: one route per page or report, and the `reset-db` command |
| `reports.py` | The SQL: Q1–Q8 from `queries/queries.sql` with their dates and store turned into parameters, plus the dashboard query |
| `checkout.py` | The checkout transaction: saves the sale and lowers the stock together, or does nothing |
| `db.py` | Reads `.env`, opens the MySQL connection, runs a query and keeps its SQL for the **Show SQL** button |
| `tests/` | 53 tests. They use a separate `quickmart_test` database, so your own data is never touched |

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
   Open <http://127.0.0.1:5000/api/health>. You should see `"ok": true` and `"sales": 3294`. If the password is wrong or MySQL isn't running, the page says so.

**Before the demo**, put the original sample data back (this deletes every sale made through the webpage):
```
flask --app app reset-db
```

**Run the tests** (the MySQL user in `.env` must be allowed to create the `quickmart_test` database; root is):
```
python -m pytest
```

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
| Dashboard | `GET /api/dashboard` | per store + by hour | `day` (today), `store_id` (for the by-hour chart) |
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
