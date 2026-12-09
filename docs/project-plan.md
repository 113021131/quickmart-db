# Project plan

## Stage 1: Proposal (12/1 or 12/8)

Deliverable: a slide deck covering outline points 1–3, in the same order as the course example (SOCIALIFY).

Slide outline (about 21 slides):

1. Title: QuickMart, team names and student IDs
2. Project outline (points 1–4 from the spec)
3. Section: 1. Application, data and uses
4. a. Application: QuickMart, like 7-Eleven or FamilyMart
5. What QuickMart does: checkout, stock per store, suppliers, members
6. b. Important data: the 8 entities, one line each
7. b. Relationships: one sentence per relationship ("A store stocks many products")
8. c. Possible uses: the data requests, for store staff, managers and head office
9. Section: 2. ER diagram
10. ER diagram, full
11. ER diagram, zoomed on the M:N relationships (Stocks, Contains, Includes)
12. Section: 3. Relational schemas
13. Mapping rules: 1:N becomes a foreign key on the N side; M:N becomes its own table
14–19. Relational schemas, about 2 relations per slide, with the "PK → attributes" line
20. AI use statement
21. Thank you / questions

## Stage 2: Final project (12/15 or 12/22)

### Database
`database/schema.sql` + `database/seed.sql`: done. 15 tables: the proposal's 11, plus 4 for the customer app (Customer, Online_Order, Online_Order_Item, Chat_Message). Sample data for 5 Taichung stores, Oct–Nov 2026.

### Queries
8 candidates in `queries/queries.sql`. Present at least 3; the suggestion is Q1, Q3, Q4.

### LLM comparison
For each query we present:
1. Save our version and its result (screenshot plus row count).
2. Give an LLM the schema, the goal and our query, and ask it to improve correctness, readability and speed.
3. Run both versions on the same data. Compare the rows returned, EXPLAIN and readability.
4. Write `llm-comparison/q<n>.md`: each change the LLM made, agree or disagree, and why.

Things worth checking:
- LEFT JOIN changed to INNER JOIN, which drops products with no sales
- `MONTH(sale_time) = 11` rewritten as a date range, so an index can be used
- CTEs and window functions, which need MySQL 8
- suggested indexes, and whether EXPLAIN actually changes

### Webpage (optional, extra points)
Flask + MySQL on localhost, built on the 11/24 tutorial template. Every page has a **Show SQL** button.

| Page | What it does | Query |
|---|---|---|
| Dashboard | Today's sales, revenue and profit per store; sales-by-hour chart | Q3 |
| Checkout (POS) | Pick store, cashier, member and products; saves the sale and lowers stock in one transaction | INSERT + UPDATE |
| Restock alerts | Products below reorder level, filtered by store | Q1 |
| Reports | Profit by category; best sellers by time of day | Q2, Q3 |
| Bought together | Top product pairs | Q4 |
| Suppliers & members | Late deliveries; top members | Q5, Q6 |

**Demo story:** sell 10 bottles of a drink on the Checkout page. Its stock drops below the reorder level, and it appears on Restock alerts right away.

**Customer app** (`/app`, added in stage 2): anyone can browse the shop; an account (name, email, password) is needed to order and to chat; joining as a member is optional. Two more staff pages go with it:

| Page | What it does | SQL |
|---|---|---|
| Customer app | Shop, cart, orders for pickup or delivery, chat, member card, receipts | SELECTs, plus INSERT + UPDATE transactions for orders, messages and joining |
| Online orders | Staff mark an order ready, then hand it over: it becomes a Sale | UPDATE; INSERT INTO Sale and Sale_Item |
| Customer service | Staff read and answer the customers' messages | INSERT, UPDATE |

**Second demo story:** a customer orders on a phone; the laptop's Online orders page shows it without reloading; staff mark it ready and the phone says "On its way to you"; staff hand it over and it becomes a sale with member points. Step by step in [webapp/README.md](../webapp/README.md#demo-phone-and-laptop).

### Final deck (about 14 slides)
Title → recap of design and ER diagram (part 1, plus part 2 for the customer app) → relational schemas (the 4 new ones) → implementation (MySQL 8, data sizes) → queries 1–3 (question, SQL, result) → LLM comparison per query → what we learned from the LLM → live webpage demo (staff pages, then the customer app on a phone) → AI use statement → Q&A.

## Open decisions
- [ ] Which 3 queries to present
- [ ] Proposal day: 12/1 or 12/8
- [ ] Upload the Flask template from the 11/24 tutorial into `webapp/`
- [ ] Split tasks between team members (fill in the Team table in the README)
