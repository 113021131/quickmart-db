# ER diagram and relational schemas

QuickMart has **11 entities** and **18 relationships**. Turning them into tables gives **15 tables**: 11 from the entities and 4 from the many-to-many relationships.

The design comes in two parts:

- **Part 1, the stores** (the proposal): 8 entities, 11 relationships, 11 tables. Checkout, stock, suppliers and members.
- **Part 2, the customer app** (stage 2, for the webpage): 3 more entities (Customer, Online_Order, Chat_Message), 7 more relationships, 4 more tables. Customers make an account, order online for pickup or delivery, and chat with the store staff.

The full diagram shows both parts together. Part 2's entities and relationships are drawn in blue.

![ER diagram, both parts: 11 entities, 18 relationships, 15 tables](er-diagram-full.png)

The same design, one part at a time:

![ER diagram, part 1: the stores](er-diagram.png)

![ER diagram, part 2: the customer app](er-diagram-customer-app.png)

Notation: rectangle = entity, diamond = relationship, dashed box = attribute of a relationship, underline = primary key, and 1 / M / N = cardinality. Foreign keys are not drawn in the diagram; they are added when the diagram becomes tables. In part 2, the grey rectangles are part 1's entities, drawn with only their key.

## Relationships

### Part 1: the stores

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

### Part 2: the customer app

| Relationship | Between | Cardinality | Its own attributes |
|---|---|---|---|
| Holds | Customer – Member | 1 : 1; an account can have no member card (membership is optional) | |
| Submits | Customer – Online_Order | 1 : N | |
| Packs | Store – Online_Order | 1 : N | |
| Lists | Online_Order – Product | M : N | quantity, unit_price |
| Becomes | Online_Order – Sale | 1 : 1; only a handed-over order has a sale, and a sale made at the counter has no order | |
| Chats | Customer – Chat_Message | 1 : N; every message is in one customer's conversation, whoever wrote it | |
| Replies | Employee – Chat_Message | 1 : N; a message the customer wrote has no employee | |

## Mapping rules

1. **1:N relationship:** the primary key of the "1" side is added to the "N" side as a foreign key. For example, Employs adds `store_id` to Employee.
2. **M:N relationship:** it becomes its own table. Its primary key is the two foreign keys together, and it keeps the relationship's own attributes. For example, Stocks becomes Store_Stock.
3. **1:1 relationship:** the primary key of one side is added to the other side as a foreign key that is also `UNIQUE`. For example, Holds adds `member_id` to Customer: `UNIQUE` lets each member card belong to at most one account, and `NULL` means no card.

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
| Customer(**customer_id**, name, email, password_hash, *member_id*, created_at) | member_id → Member (can be NULL, `UNIQUE`) | Entity + Holds (1:1) |
| Online_Order(**order_id**, *customer_id*, *store_id*, fulfilment, delivery_address, delivery_fee, payment_method, status, placed_at, ready_at, cancelled_at, *sale_id*) | customer_id → Customer; store_id → Store; sale_id → Sale (can be NULL, `UNIQUE`) | Entity + Submits, Packs (1:N) + Becomes (1:1) |
| Chat_Message(**message_id**, *customer_id*, *employee_id*, body, sent_at, read_at) | customer_id → Customer; employee_id → Employee (can be NULL) | Entity + Chats, Replies (1:N) |
| Online_Order_Item(***order_id***, ***product_id***, quantity, unit_price) | order_id → Online_Order; product_id → Product | Lists (M:N) |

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
- customer_id → name, email, password_hash, member_id, created_at
- order_id → customer_id, store_id, fulfilment, delivery_address, delivery_fee, payment_method, status, placed_at, ready_at, cancelled_at, sale_id
- message_id → customer_id, employee_id, body, sent_at, read_at
- order_id, product_id → quantity, unit_price

Three more attributes are unique, so they are **candidate keys** and determine the whole row too:

- email → customer_id: one account per email address, which is what customers log in with.
- member_id → customer_id in Customer, when it isn't NULL: one account per member card.
- sale_id → order_id in Online_Order, when it isn't NULL: one order per sale.

## Design notes

- `Sale_Item.unit_price` is the price paid at checkout, not a copy of `Product.unit_price`. Prices change with promotions, so storing it again is not redundant.
- No table stores totals (sale total, stock value, profit). Queries compute them, so they can never go out of date.
- Table names avoid MySQL reserved words.
- `Online_Order_Item.unit_price` is what the customer pays in the app: the shelf price for everyone, and 10% less, rounded down to a whole NT$, for members. `Online_Order.delivery_fee` is stored for the same reason: it is NT$60, or free for members, and a customer can join later.
- Points are not stored either. They are counted from the member's sales: 1 point for every full NT$50 in one purchase.
- An order moves Placed → Ready → Completed, or is Cancelled. `CHECK` constraints keep each row consistent: a delivery has an address and a pickup has none, only a completed order has a `sale_id`, and only a cancelled one has a `cancelled_at`.
- Placing an order takes its items off `Store_Stock` right away, so two customers can't both get the last one. Cancelling puts them back. Handing the order over saves a `Sale` with the same items and prices, without lowering the stock again.
- `password_hash` holds a salted scrypt hash made by the webpage, never the password itself.
