# The 8 non-trivial queries

The full SQL is in [`queries/queries.sql`](../queries/queries.sql). Every query was tested on **MySQL 8.0** (strict mode, ONLY_FULL_GROUP_BY on) against the sample data. Each one joins 3 to 6 tables and combines several operations, which matches the course's definition of non-trivial.

The dates are fixed to the sample data: "today" = 2026-11-30 and "this month" = November 2026.

## Summary

| # | Query | Question it answers | Tables | Main operations | Result highlight |
|---|---|---|---|---|---|
| Q1 | Restock alert | Which products are at or below reorder level, how fast are they selling, and how many should we order? | 6 | LEFT JOIN to a subquery, SUM, COALESCE, GREATEST | 24 rows; Fengjia has 3 Oolong Tea left (reorder level 24) |
| Q2 | Best category by time of day | Which category sells most at each store in each part of the day? | 5 | CASE, CTE, RANK() OVER | Coffee & Tea wins mornings at 3 of 5 stores; Ready Meals win lunch at all 5 |
| Q3 | Profit by category | What profit and margin does each category make at each store? | 5 | SUM of calculated values, ROUND | Coffee margin about 70%; Ready Meals bring the most revenue |
| Q4 | Bought together | Which product pairs appear in the same checkout most often? | 3 (2 joined twice) | Self-join, COUNT, HAVING | Rice Ball Tuna + Tea Egg: 77 times |
| Q5 | Supplier performance | Which suppliers deliver late, or deliver less than ordered? | 3 | Derived table, AVG, DATEDIFF | DailyNeeds Wholesale: 33% of orders late, 12% of units missing |
| Q6 | Top members | Who spent the most this month, and on what? | 5 | Two CTEs, ROW_NUMBER(), COUNT(DISTINCT) | Top member: 65 visits, NT$5,590 |
| Q7 | Employee ranking | Who handled the most revenue in each store? | 4 | COUNT(DISTINCT), RANK() OVER | Cashiers rank first at every store |
| Q8 | Slow-moving stock | What is sitting unsold, and how much money is tied up in it? | 6 | LEFT JOIN to a subquery, COALESCE | USB-C cables at 3 stores: NT$8,250 tied up |

**The 3 we present: Q1, Q2, Q4.** They use three different techniques (a LEFT JOIN to a subquery, a window function over a CTE, a self-join). Q5 is a good swap; see its note below.

## How each one works

**Q1. Restock alert.** A subquery totals each store's sales per product over the last 7 days. It is joined with LEFT JOIN, so a low-stock product that sold nothing still appears, with 0 thanks to COALESCE. The suggested order fills the shelf up to twice the reorder level, plus one more week of sales.

**Q2. Best category by time of day.** CASE puts every sale into a time band (morning, lunch, afternoon, evening, night). A CTE totals units per store, band and category. RANK() then numbers the categories within each store and band, and the final SELECT keeps only number 1.

**Q3. Profit by category.** Revenue uses the price actually paid (`Sale_Item.unit_price`), and cost comes from `Product.unit_cost`. Each line is multiplied by its quantity before summing, and margin = profit ÷ revenue.

**Q4. Bought together.** `Sale_Item` is joined to itself on the same `sale_id`, which pairs every product in a checkout with every other product in it. `a.product_id < b.product_id` keeps each pair once and removes a product paired with itself. HAVING keeps only pairs seen at least 20 times.

**Q5. Supplier performance.** An inner query makes one row per delivered order, with its delivery days, a late flag (1 or 0) and its unit totals. The outer query averages those rows per supplier.
*Note:* the first version joined `Restock_Item` and averaged right away. An order with 6 items then counted 6 times in the averages: Highland Coffee showed 3.4 days instead of 3.3. Grouping per order first fixes this. It's a good thing to check in the LLM comparison.

**Q6. Top members.** The first CTE totals each member's visits and spending. COUNT(DISTINCT sale_id) is needed because one sale has several item rows. The second CTE ranks each member's categories by spending with ROW_NUMBER(), and the final join keeps rank 1, the favorite.

**Q7. Employee ranking.** GROUP BY gives one row per employee. RANK() with PARTITION BY store_id restarts the ranking at 1 for each store. Average basket = revenue ÷ distinct checkouts.

**Q8. Slow-moving stock.** This is the opposite of Q1: it finds products that don't move. The LEFT JOIN matters most here. Products with zero sales have no row in the subquery, so an inner JOIN would silently drop exactly the products we're looking for.

## Sample results

**Q1** (first 4 of 24 rows)

| store_name | product_name | in_stock | reorder_level | sold_last_7_days | supplier_name | suggested_order_qty |
|---|---|---|---|---|---|---|
| QuickMart Asia University | Sparkling Water 500ml | 10 | 24 | 4 | Island Beverage Co. | 42 |
| QuickMart Asia University | Cup Noodles Original | 9 | 12 | 3 | FormosaSnack Co. | 18 |
| QuickMart Asia University | Mala Hot Pot Noodles | 1 | 12 | 1 | FormosaSnack Co. | 24 |
| QuickMart Dali | Fresh Milk 936ml | 2 | 10 | 4 | Mountain Dairy Co. | 22 |

**Q2** (Asia University store, 5 of 25 rows: one per time band)

| store_name | time_band | top_category | units_sold |
|---|---|---|---|
| QuickMart Asia University | 1 Morning (06-10) | Coffee & Tea | 82 |
| QuickMart Asia University | 2 Lunch (10-14) | Ready Meals | 93 |
| QuickMart Asia University | 3 Afternoon (14-17) | Beverages | 30 |
| QuickMart Asia University | 4 Evening (17-21) | Ready Meals | 57 |
| QuickMart Asia University | 5 Night (21-06) | Snacks | 29 |

**Q3** (Asia University store, first 4 of 8 categories)

| category_name | units_sold | revenue | cost | profit | margin_pct |
|---|---|---|---|---|---|
| Coffee & Tea | 153 | 8435.00 | 2556.00 | 5879.00 | 69.7 |
| Ready Meals | 225 | 12045.00 | 7093.00 | 4952.00 | 41.1 |
| Beverages | 182 | 4805.00 | 2820.00 | 1985.00 | 41.3 |
| Bakery | 74 | 2895.00 | 1543.00 | 1352.00 | 46.7 |

**Q4** (top 5 of 10 pairs)

| product_a | product_b | times_together |
|---|---|---|
| Rice Ball Tuna | Tea Egg | 77 |
| Latte (M) | Croissant | 71 |
| Green Tea 600ml | Chicken Bento | 70 |
| Americano (M) | Ham & Egg Sandwich | 67 |
| Cola 600ml | Potato Chips Original | 61 |

**Q5** (all 7 suppliers)

| supplier_name | orders_received | avg_days_to_deliver | late_pct | short_pct |
|---|---|---|---|---|
| DailyNeeds Wholesale | 9 | 5.9 | 33.3 | 12.0 |
| Highland Coffee Supply | 10 | 3.3 | 20.0 | 0.9 |
| Mountain Dairy Co. | 15 | 2.1 | 13.3 | 0.5 |
| FormosaSnack Co. | 9 | 4.2 | 11.1 | 2.9 |
| GoldenGrain Bakery | 15 | 1.1 | 6.7 | 0.3 |
| Taichung Fresh Kitchen | 20 | 1.1 | 5.0 | 0.7 |
| Island Beverage Co. | 10 | 3.0 | 0.0 | 0.9 |
