# QuickMart: Convenience Store Sales and Stock Database

Final project for **Introduction to Database Systems** (Asia University, fall 2026).

QuickMart is the database behind a convenience store chain like 7-Eleven or FamilyMart. It records every checkout, each store's stock, deliveries from suppliers, and loyalty members. The database runs on **MySQL 8.0** and has 11 tables. It comes with 2 months of made-up sample data from 5 stores in Taichung.

![ER diagram](docs/er-diagram.png)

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

You should then have 5 stores, 60 products, 3,294 sales and 6,240 sale items. The data runs from 1 Oct to 30 Nov 2026, so in the queries "today" means 2026-11-30.

## What's in this repository

| Folder | Contents |
|---|---|
| `database/` | `schema.sql` (11 tables), `seed.sql` (sample data), `generate_seed.py` (rebuilds the same seed.sql) |
| `queries/` | `queries.sql`: 8 non-trivial queries (Q1–Q8). We present 3 of them |
| `docs/` | Project plan, ER diagram and relational schemas, query explanations with sample results |
| `llm-comparison/` | Stage 2: our queries vs the LLM's improved versions, with agree/disagree reasons |
| `webapp/` | Stage 2: the Flask webpage (localhost): the staff pages and the member app |
| `slides/` | The proposal and final presentation decks |

## The 11 tables

| Kind | Tables |
|---|---|
| Entities | Store, Employee, Category, Supplier, Product, Member, Sale, Restock_Order |
| Many-to-many relationships | Store_Stock (Store–Product), Sale_Item (Sale–Product), Restock_Item (Restock_Order–Product) |

Full details are in [docs/er-diagram-and-schemas.md](docs/er-diagram-and-schemas.md).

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
| Kenly Nathannael Tandarto | @113021131 | |
| | | |
| | | |

New to the team? Read [CONTRIBUTING.md](CONTRIBUTING.md) first: it explains how to get the code and how to send changes.

## AI use

The course requires us to state how AI was used. Claude (Anthropic) helped with:
- brainstorming the application ideas
- the ER diagram and relational schema drafts
- the sample data generator
- the 8 queries
- the Flask webpage in `webapp/`: the back end (API, checkout transaction), the six staff pages, the member app (`/app`) and their tests

Each of us reviewed and can explain the parts we present. This section is updated as the project goes on.
