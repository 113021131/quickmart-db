-- QuickMart: convenience store sales and stock system
-- Schema for MySQL 8.0+ (15 tables)
-- Run this first, then seed.sql, then queries.sql.

DROP DATABASE IF EXISTS quickmart;
CREATE DATABASE quickmart CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE quickmart;

-- ---------- Entities ----------

CREATE TABLE Store (
    store_id     INT          PRIMARY KEY AUTO_INCREMENT,
    store_name   VARCHAR(60)  NOT NULL,
    city         VARCHAR(30)  NOT NULL,
    district     VARCHAR(30)  NOT NULL,
    address      VARCHAR(120) NOT NULL,
    open_24h     BOOLEAN      NOT NULL DEFAULT TRUE
);

CREATE TABLE Employee (
    employee_id  INT          PRIMARY KEY AUTO_INCREMENT,
    store_id     INT          NOT NULL,
    name         VARCHAR(60)  NOT NULL,
    position     VARCHAR(30)  NOT NULL,            -- Cashier, Shift Lead, Store Manager
    hired_at     DATE         NOT NULL,
    FOREIGN KEY (store_id) REFERENCES Store(store_id)
);

CREATE TABLE Category (
    category_id   INT         PRIMARY KEY AUTO_INCREMENT,
    category_name VARCHAR(40) NOT NULL UNIQUE
);

CREATE TABLE Supplier (
    supplier_id   INT          PRIMARY KEY AUTO_INCREMENT,
    supplier_name VARCHAR(80)  NOT NULL,
    phone         VARCHAR(20)  NOT NULL,
    email         VARCHAR(80)  NOT NULL
);

CREATE TABLE Product (
    product_id    INT           PRIMARY KEY AUTO_INCREMENT,
    category_id   INT           NOT NULL,
    supplier_id   INT           NOT NULL,
    product_name  VARCHAR(80)   NOT NULL,
    barcode       CHAR(13)      NOT NULL UNIQUE,
    unit_price    DECIMAL(8,2)  NOT NULL CHECK (unit_price >= 0),
    unit_cost     DECIMAL(8,2)  NOT NULL CHECK (unit_cost >= 0),
    FOREIGN KEY (category_id) REFERENCES Category(category_id),
    FOREIGN KEY (supplier_id) REFERENCES Supplier(supplier_id)
);

CREATE TABLE Member (
    member_id  INT          PRIMARY KEY AUTO_INCREMENT,
    name       VARCHAR(60)  NOT NULL,
    phone      VARCHAR(20)  NOT NULL UNIQUE,
    joined_at  DATETIME     NOT NULL
);

CREATE TABLE Sale (
    sale_id         INT          PRIMARY KEY AUTO_INCREMENT,
    store_id        INT          NOT NULL,
    employee_id     INT          NOT NULL,
    member_id       INT          NULL,             -- NULL = walk-in customer
    sale_time       DATETIME     NOT NULL,
    payment_method  VARCHAR(20)  NOT NULL,         -- Cash, EasyCard, Credit Card, LINE Pay
    FOREIGN KEY (store_id)    REFERENCES Store(store_id),
    FOREIGN KEY (employee_id) REFERENCES Employee(employee_id),
    FOREIGN KEY (member_id)   REFERENCES Member(member_id),
    INDEX idx_sale_time (sale_time)
);

CREATE TABLE Restock_Order (
    restock_id   INT          PRIMARY KEY AUTO_INCREMENT,
    store_id     INT          NOT NULL,
    supplier_id  INT          NOT NULL,
    ordered_at   DATETIME     NOT NULL,
    expected_at  DATETIME     NOT NULL,
    received_at  DATETIME     NULL,                -- NULL = not delivered yet
    status       VARCHAR(20)  NOT NULL,            -- Pending, Received
    FOREIGN KEY (store_id)    REFERENCES Store(store_id),
    FOREIGN KEY (supplier_id) REFERENCES Supplier(supplier_id)
);

-- ---------- M:N relationships ----------

CREATE TABLE Store_Stock (                         -- Stocks (Store M:N Product)
    store_id       INT NOT NULL,
    product_id     INT NOT NULL,
    quantity       INT NOT NULL CHECK (quantity >= 0),
    reorder_level  INT NOT NULL CHECK (reorder_level >= 0),
    PRIMARY KEY (store_id, product_id),
    FOREIGN KEY (store_id)   REFERENCES Store(store_id),
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);

CREATE TABLE Sale_Item (                           -- Contains (Sale M:N Product)
    sale_id     INT           NOT NULL,
    product_id  INT           NOT NULL,
    quantity    INT           NOT NULL CHECK (quantity > 0),
    unit_price  DECIMAL(8,2)  NOT NULL CHECK (unit_price >= 0),   -- price paid at checkout
    PRIMARY KEY (sale_id, product_id),
    FOREIGN KEY (sale_id)    REFERENCES Sale(sale_id),
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);

CREATE TABLE Restock_Item (                        -- Includes (Restock_Order M:N Product)
    restock_id         INT           NOT NULL,
    product_id         INT           NOT NULL,
    quantity_ordered   INT           NOT NULL CHECK (quantity_ordered > 0),
    quantity_received  INT           NULL CHECK (quantity_received >= 0),  -- NULL until delivered
    unit_cost          DECIMAL(8,2)  NOT NULL CHECK (unit_cost >= 0),
    PRIMARY KEY (restock_id, product_id),
    FOREIGN KEY (restock_id) REFERENCES Restock_Order(restock_id),
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);

-- ---------- The customer app (webapp /app) ----------
-- Anyone can browse the shop. To order or chat, a customer needs an account. A member
-- card is optional: an account can be linked to one, which gives member prices.

CREATE TABLE Customer (                            -- an account in the customer app
    customer_id    INT           PRIMARY KEY AUTO_INCREMENT,
    name           VARCHAR(60)   NOT NULL,
    email          VARCHAR(254)  NOT NULL UNIQUE,  -- what the customer logs in with
    password_hash  VARCHAR(255)  NOT NULL,         -- a salted scrypt hash, never the password
    member_id      INT           NULL UNIQUE,      -- NULL = not a member; one account per card
    created_at     DATETIME      NOT NULL,
    FOREIGN KEY (member_id) REFERENCES Member(member_id)
);

CREATE TABLE Online_Order (
    order_id          INT           PRIMARY KEY AUTO_INCREMENT,
    customer_id       INT           NOT NULL,
    store_id          INT           NOT NULL,           -- the store that packs the order
    fulfilment        VARCHAR(10)   NOT NULL,           -- Pickup, Delivery
    delivery_address  VARCHAR(200)  NULL,               -- only for Delivery
    delivery_fee      DECIMAL(8,2)  NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    payment_method    VARCHAR(20)   NOT NULL,           -- Cash, Credit Card, LINE Pay
    status            VARCHAR(20)   NOT NULL,           -- Placed, Ready, Completed, Cancelled
    placed_at         DATETIME      NOT NULL,
    ready_at          DATETIME      NULL,               -- packed and ready (or out for delivery)
    cancelled_at      DATETIME      NULL,
    sale_id           INT           NULL UNIQUE,        -- the sale it became when handed over
    FOREIGN KEY (customer_id) REFERENCES Customer(customer_id),
    FOREIGN KEY (store_id)    REFERENCES Store(store_id),
    FOREIGN KEY (sale_id)     REFERENCES Sale(sale_id),
    CONSTRAINT chk_order_fulfilment CHECK (fulfilment IN ('Pickup', 'Delivery')),
    CONSTRAINT chk_order_status     CHECK (status IN ('Placed', 'Ready', 'Completed', 'Cancelled')),
    -- A delivery has an address and a pickup doesn't; only a delivery can have a fee.
    CONSTRAINT chk_order_address    CHECK ((fulfilment = 'Delivery') = (delivery_address IS NOT NULL)),
    CONSTRAINT chk_order_fee        CHECK (fulfilment = 'Delivery' OR delivery_fee = 0),
    -- Exactly the completed orders have a sale, and exactly the cancelled ones a cancel time.
    CONSTRAINT chk_order_sale       CHECK ((status = 'Completed') = (sale_id IS NOT NULL)),
    CONSTRAINT chk_order_cancelled  CHECK ((status = 'Cancelled') = (cancelled_at IS NOT NULL)),
    INDEX idx_order_status (status, placed_at)
);

CREATE TABLE Chat_Message (                        -- customer service chat
    message_id   INT            PRIMARY KEY AUTO_INCREMENT,
    customer_id  INT            NOT NULL,          -- whose conversation it is in
    employee_id  INT            NULL,              -- NULL = the customer wrote it; else who replied
    body         VARCHAR(1000)  NOT NULL,
    sent_at      DATETIME       NOT NULL,
    read_at      DATETIME       NULL,              -- when the other side saw it
    FOREIGN KEY (customer_id) REFERENCES Customer(customer_id),
    FOREIGN KEY (employee_id) REFERENCES Employee(employee_id),
    INDEX idx_chat_conversation (customer_id, message_id)
);

CREATE TABLE Online_Order_Item (                   -- Lists (Online_Order M:N Product)
    order_id    INT           NOT NULL,
    product_id  INT           NOT NULL,
    quantity    INT           NOT NULL CHECK (quantity > 0),
    unit_price  DECIMAL(8,2)  NOT NULL CHECK (unit_price >= 0),   -- price the customer pays (members: 10% off)
    PRIMARY KEY (order_id, product_id),
    FOREIGN KEY (order_id)   REFERENCES Online_Order(order_id),
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
);
