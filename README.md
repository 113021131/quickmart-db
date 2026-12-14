# QuickMart: Convenience Store Sales and Stock Database

Final project for **Introduction to Database Systems** (Asia University, fall 2026).

QuickMart is the database behind a convenience store chain like 7-Eleven or FamilyMart. It records every checkout, each store's stock, deliveries from suppliers, and loyalty members. Customers can also shop in the QuickMart app: order for pickup or delivery, chat with the store, and join as a member. The database runs on **MySQL 8.0** and has 15 tables. It comes with 2 months of made-up sample data from 5 stores in Taichung.

![ER diagram: 11 entities, 18 relationships, 15 tables](docs/er-diagram-full.png)

## Deadlines

| Date | What |
|---|---|
| 12/1 or 12/8 | **Proposal:** application, data and uses, ER diagram, relational schemas |
| 12/15 or 12/22 | **Final:** 3+ non-trivial queries, LLM comparison, webpage demo (optional, extra points) |

![Timeline](docs/timeline.png)

## Quick start (MySQL Workbench)

1. Install **MySQL 8.0 or newer** and MySQL Workbench. Some queries use CTEs and window functions, which need MySQL 8.
2. In Workbench, open `database/schema.sql` and run it with the lightning-bolt button. This creates the `quickmart` database.
3. Open `database/seed.sql` and run it to load the sample data.
4. Open `queries/queries.sql`. Click inside one query and press **Ctrl+Enter** to run just that one.

You should then have 5 stores, 60 products, 3,297 sales and 6,246 sale items, plus 105 app accounts, 5 online orders and 6 chat messages. The data runs from 1 Oct to 30 Nov 2026, so in the queries "today" means 2026-11-30.

## What's in this repository

| Folder | Contents |
|---|---|
| `database/` | `schema.sql` (15 tables), `seed.sql` (sample data, 1 Oct to 30 Nov 2026), `generate_seed.py` (rebuilds the same seed.sql), `add_december_sales.py` (optional: made-up sales for 1 to 15 Dec, for a live demo; see [webapp/README.md](webapp/README.md#today)) |
| `queries/` | `queries.sql`: 8 non-trivial queries (Q1–Q8). We present 3 of them |
| `docs/` | Project plan, ER diagram and relational schemas, query explanations with sample results |
| `llm-comparison/` | Stage 2: our queries vs the LLM's improved versions, with agree/disagree reasons |
| `webapp/` | Stage 2: the Flask webpage (localhost): the staff pages and the customer app, for a phone or a laptop |
| `slides/` | The proposal and final presentation decks |

## The 15 tables

| Part | Kind | Tables |
|---|---|---|
| 1. The stores | Entities | Store, Employee, Category, Supplier, Product, Member, Sale, Restock_Order |
| | Many-to-many relationships | Store_Stock (Store–Product), Sale_Item (Sale–Product), Restock_Item (Restock_Order–Product) |
| 2. The customer app | Entities | Customer (an app account), Online_Order, Chat_Message |
| | Many-to-many relationships | Online_Order_Item (Online_Order–Product) |

The diagram at the top shows both parts together; the customer-app part is drawn in blue. Part 1 is the proposal's design ([docs/er-diagram.png](docs/er-diagram.png)). Part 2 was added in stage 2 for the customer app ([docs/er-diagram-customer-app.png](docs/er-diagram-customer-app.png)). Full details are in [docs/er-diagram-and-schemas.md](docs/er-diagram-and-schemas.md).

## The 8 queries

| # | Query | Tables |
|---|---|---|
| Q1 | Restock alert, with suggested order quantity | 6 |
| Q2 | Best-selling category per store, by time of day | 5 |
| Q3 | Profit and margin by category and store | 5 |
| Q4 | Products bought together | 3 (2 joined twice) |
| Q5 | Supplier lateness and short deliveries | 3 |
| Q6 | Top 10 members and their favorite category | 5 |
| Q7 | Employee ranking within each store | 4 |
| Q8 | Slow-moving stock and money tied up | 6 |

Explanations and sample results are in [docs/queries.md](docs/queries.md).

## Team

| Name | GitHub | Working on |
|---|---|---|
| Kenly Nathannael Tandarto | @113021131 | ga kerja|
| | | |
| | | |

New to the team? Read [CONTRIBUTING.md](CONTRIBUTING.md) first: it explains how to get the code and how to send changes.

## AI use

The course requires us to state how AI was used. Claude (Anthropic) helped with:
- brainstorming the application ideas
- the ER diagram and relational schema drafts
- the sample data generator
- the 8 queries
- the Flask webpage in `webapp/`: the back end (API, checkout transaction), the six staff pages, the customer app (`/app`: shop, accounts, online orders, chat, membership), the staff's Online orders and Customer service pages, and their tests
- the four customer-app tables in `schema.sql` (part 2 of the design), their sample data and the part 2 ER diagram
- the staff **Inventory** page in `webapp/` (cost, price and stock of each product; adding and taking away stock) and its tests

Each of us reviewed and can explain the parts we present. This section is updated as the project goes on.
