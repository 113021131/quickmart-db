# ER diagram and relational schemas

QuickMart has **8 entities** and **11 relationships**. Turning them into tables gives **11 tables**: 8 from the entities and 3 from the many-to-many relationships.

![ER diagram](er-diagram.png)

Notation: rectangle = entity, diamond = relationship, dashed box = attribute of a relationship, underline = primary key, and 1 / M / N = cardinality. Foreign keys are not drawn in the diagram; they are added when the diagram becomes tables.

## Relationships

| Relationship | Between | Cardinality | Its own attributes |
|---|---|---|---|
| Employs | Store – Employee | 1 : N | |
| Records | Store – Sale | 1 : N | |
| Handles | Employee – Sale | 1 : N | |
| Makes | Member – Sale | 1 : N; a sale can have no member (walk-in customer) | |
| Stocks | Store – Product | M : N | quantity, reorder_level |
| Contains | Sale – Product | M : N | quantity, unit_price |
| Belongs_to | Category – Product | 1 : N | |
| Supplies | Supplier – Product | 1 : N | |
| Places | Store – Restock_Order | 1 : N | |
| Fulfills | Supplier – Restock_Order | 1 : N | |
| Includes | Restock_Order – Product | M : N | quantity_ordered, quantity_received, unit_cost |

## Mapping rules

1. **1:N relationship:** the primary key of the "1" side is added to the "N" side as a foreign key. For example, Employs adds `store_id` to Employee.
2. **M:N relationship:** it becomes its own table. Its primary key is the two foreign keys together, and it keeps the relationship's own attributes. For example, Stocks becomes Store_Stock.

## Relational schemas

**Bold** = primary key, *italic* = foreign key.

| Schema | Foreign keys | Comes from |
|---|---|---|
| Store(**store_id**, store_name, city, district, address, open_24h) | none | Entity Store |
| Employee(**employee_id**, *store_id*, name, position, hired_at) | store_id → Store | Entity + Employs (1:N) |
| Category(**category_id**, category_name) | none | Entity Category |
| Supplier(**supplier_id**, supplier_name, phone, email) | none | Entity Supplier |
| Product(**product_id**, *category_id*, *supplier_id*, product_name, barcode, unit_price, unit_cost) | category_id → Category; supplier_id → Supplier | Entity + Belongs_to, Supplies (1:N) |
| Member(**member_id**, name, phone, joined_at) | none | Entity Member |
| Sale(**sale_id**, *store_id*, *employee_id*, *member_id*, sale_time, payment_method) | store_id → Store; employee_id → Employee; member_id → Member (can be NULL) | Entity + Records, Handles, Makes (1:N) |
| Restock_Order(**restock_id**, *store_id*, *supplier_id*, ordered_at, expected_at, received_at, status) | store_id → Store; supplier_id → Supplier | Entity + Places, Fulfills (1:N) |
| Store_Stock(***store_id***, ***product_id***, quantity, reorder_level) | store_id → Store; product_id → Product | Stocks (M:N) |
| Sale_Item(***sale_id***, ***product_id***, quantity, unit_price) | sale_id → Sale; product_id → Product | Contains (M:N) |
| Restock_Item(***restock_id***, ***product_id***, quantity_ordered, quantity_received, unit_cost) | restock_id → Restock_Order; product_id → Product | Includes (M:N) |

## Functional dependencies

Each primary key determines every other attribute of its relation:

- store_id → store_name, city, district, address, open_24h
- employee_id → store_id, name, position, hired_at
- category_id → category_name
- supplier_id → supplier_name, phone, email
- product_id → category_id, supplier_id, product_name, barcode, unit_price, unit_cost
- member_id → name, phone, joined_at
- sale_id → store_id, employee_id, member_id, sale_time, payment_method
- restock_id → store_id, supplier_id, ordered_at, expected_at, received_at, status
- store_id, product_id → quantity, reorder_level
- sale_id, product_id → quantity, unit_price
- restock_id, product_id → quantity_ordered, quantity_received, unit_cost

## Design notes

- `Sale_Item.unit_price` is the price paid at checkout, not a copy of `Product.unit_price`. Prices change with promotions, so storing it again is not redundant.
- No table stores totals (sale total, stock value, profit). Queries compute them, so they can never go out of date.
- Table names avoid MySQL reserved words.
