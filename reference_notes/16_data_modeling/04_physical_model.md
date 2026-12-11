# Physical Data Modeling with drawDB

The physical model is the logical model adapted to **one specific database**: PostgreSQL 16.
Here we decide the concrete column types, constraints, defaults, indexes and naming, and we get a runnable DDL script.

We draw the model in **drawDB**:

- free and open source,
- runs in the browser, no installation needed,
- exports the diagram as PostgreSQL DDL.

## 1. Open drawDB

- Local: `docker compose up -d` (see the setup in [README.md](README.md)) starts drawDB at <http://localhost:3000>.
- Online: <https://drawdb.app> works the same way; no account is needed.

> drawDB keeps diagrams in your **browser's storage**. If you clear site data, the diagram is gone.
> Export the diagram (JSON) regularly to keep a copy.

## 2. Create the diagram

1. Start a new blank diagram and choose **PostgreSQL** as the database.
   - The **Generic** option uses portable types and can be exported to several databases later. That is closer to a logical model.
   - We pick PostgreSQL because this is the physical step.
2. **Add a table** for every table of the logical model ([03_logical_model.md](03_logical_model.md)): Customer, Address, Product, Order, OrderItem, Payment, Shipment, Promotion, OrderPromotion, ProductReview.
3. **Add the fields** of each table. For each field, set:
   - name and PostgreSQL type, e.g. `integer`, `varchar(100)`, `numeric(12,2)`, `timestamptz`, `boolean`, `text`,
   - **Primary** for the key column, plus **Autoincrement** (identity),
   - **Not null**, **Unique**, a **Default** value or a **Check** expression where the logical model has a rule.
4. **Create the relationships.** Drag from the connection point of the **FK field** (e.g. `Order.CustomerID`) onto the **referenced PK field** (`Customer.CustomerID`).
   - drawDB infers the cardinality from the PK/unique constraints. Check it in the **Relationships** tab.
   - Set **ON DELETE** there, too: `Restrict` or `Cascade`. Section 4 explains which one to choose.
5. **Many-to-many:** `OrderPromotion` is an ordinary table with two FKs, one to `Order` and one to `Promotion`. drawDB has no special M:N shortcut.
6. **Export** the diagram as **PostgreSQL SQL** from the *File* menu.

> **No time to draw all 10 tables?** [04_physical_model.drawdb.json](04_physical_model.drawdb.json) is the complete diagram: all tables, relationships, constraints and indexes.
> Import it from the *File* menu, then look at it, change it and export it like your own diagram.

### Why the names in the diagram are lowercase
drawDB's export puts **every** name in double quotes: `"customer"`, `"customerid"`. A quoted name is case-sensitive, so a table drawn as `Customer` would be created as `"Customer"`. Every query that writes `Customer` without quotes would then fail, because PostgreSQL looks for `customer`.

The diagram therefore uses the names exactly as PostgreSQL stores unquoted names: lowercase. The only exception is `"Order"`, which is always quoted anyway (see section 4).

## 3. Run the exported DDL

drawDB does not export `CHECK` constraints on `TIMESTAMPTZ` columns, so one rule is missing. Add this line to the end of the export:

```sql
ALTER TABLE promotion ADD CONSTRAINT promotion_dates_chk CHECK (enddate > startdate);
```

Save it as `sales_ddl.sql` and run it in the module's database:

```bash
docker exec -i dm_postgresql psql -U train -d salesdb -v ON_ERROR_STOP=1 < sales_ddl.sql
docker exec -it dm_postgresql psql -U train -d salesdb -c '\dt'     # 10 tables
```

To start over with an empty database: `docker compose down -v && docker compose up -d`.

You can also skip drawDB's export and run the reference DDL in section 5. It creates the same tables.

## 4. Physical design decisions

* **`GENERATED ALWAYS AS IDENTITY`**: the standard way to auto-increment primary keys in modern PostgreSQL. Prefer it over `SERIAL`.
* **`NUMERIC(p, s)`** for money. Never use `REAL` or `DOUBLE PRECISION`, because floating point cannot store `0.10` exactly.
* **`TIMESTAMPTZ`** (timestamp with time zone) for points in time.
* **`"Order"`** is double-quoted because `ORDER` is a reserved SQL word. Quoting also makes the name case-sensitive, so every query must write `"Order"` exactly. (A table name like `Orders` would avoid both issues. We keep `Order` so the name matches the conceptual model.) All other names are unquoted, so PostgreSQL stores them in lowercase: `CustomerID` becomes `customerid`.
* **`CHECK` constraints** turn business rules into database rules: price ≥ 0, rating 1–5, the allowed status values.
* **`ON DELETE`**:
  - `CASCADE` where the child cannot exist without the parent (an order's items).
  - `RESTRICT` where deleting would destroy business history (a product that has been sold).
* **Indexes on FK columns**: PostgreSQL does not create them automatically, and joins and FK checks need them.

## 5. Reference DDL (PostgreSQL 16)

```sql
-- 1. Customer
CREATE TABLE Customer (
    CustomerID INT GENERATED ALWAYS AS IDENTITY,
    FirstName VARCHAR(100) NOT NULL,
    LastName VARCHAR(100) NOT NULL,
    Email VARCHAR(255) NOT NULL,
    Phone VARCHAR(30),
    PasswordHash VARCHAR(255) NOT NULL,
    CreatedAt TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    IsActive BOOLEAN DEFAULT TRUE NOT NULL,
    CONSTRAINT Customer_PK PRIMARY KEY (CustomerID),
    CONSTRAINT Customer_Email_UNQ UNIQUE (Email)
);

-- 2. Address (normalized out of Shipment, see 03_logical_model.md)
CREATE TABLE Address (
    AddressID INT GENERATED ALWAYS AS IDENTITY,
    CustomerID INT NOT NULL,
    AddressLine VARCHAR(255) NOT NULL,
    City VARCHAR(100) NOT NULL,
    PostalCode VARCHAR(20),
    Country VARCHAR(100) NOT NULL,
    CONSTRAINT Address_PK PRIMARY KEY (AddressID),
    CONSTRAINT Address_Customer_FK FOREIGN KEY (CustomerID)
        REFERENCES Customer (CustomerID) ON DELETE CASCADE
);

-- 3. Product
CREATE TABLE Product (
    ProductID INT GENERATED ALWAYS AS IDENTITY,
    SKU VARCHAR(50) NOT NULL,
    Name VARCHAR(255) NOT NULL,
    Description TEXT,
    Price NUMERIC(12, 2) NOT NULL,
    StockQuantity INT DEFAULT 0 NOT NULL,
    Category VARCHAR(100),
    IsDiscontinued BOOLEAN DEFAULT FALSE NOT NULL,
    CONSTRAINT Product_PK PRIMARY KEY (ProductID),
    CONSTRAINT Product_SKU_UNQ UNIQUE (SKU),
    CONSTRAINT Product_Price_CHK CHECK (Price >= 0),
    CONSTRAINT Product_Stock_CHK CHECK (StockQuantity >= 0)
);

-- 4. Order ("Order" is a reserved keyword, so it is double-quoted)
CREATE TABLE "Order" (
    OrderID INT GENERATED ALWAYS AS IDENTITY,
    CustomerID INT NOT NULL,
    OrderDate TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    TotalAmount NUMERIC(12, 2) DEFAULT 0.00 NOT NULL,
    OrderStatus VARCHAR(20) DEFAULT 'Pending' NOT NULL,
    CONSTRAINT Order_PK PRIMARY KEY (OrderID),
    CONSTRAINT Order_Customer_FK FOREIGN KEY (CustomerID)
        REFERENCES Customer (CustomerID) ON DELETE RESTRICT,
    CONSTRAINT Order_Amount_CHK CHECK (TotalAmount >= 0),
    CONSTRAINT Order_Status_CHK CHECK (OrderStatus IN ('Pending', 'Processing', 'Shipped', 'Delivered', 'Cancelled'))
);

-- 5. OrderItem
CREATE TABLE OrderItem (
    OrderItemID INT GENERATED ALWAYS AS IDENTITY,
    OrderID INT NOT NULL,
    ProductID INT NOT NULL,
    Quantity INT NOT NULL,
    UnitPrice NUMERIC(12, 2) NOT NULL,
    DiscountAmount NUMERIC(12, 2) DEFAULT 0.00 NOT NULL,
    CONSTRAINT OrderItem_PK PRIMARY KEY (OrderItemID),
    CONSTRAINT OrderItem_Order_FK FOREIGN KEY (OrderID)
        REFERENCES "Order" (OrderID) ON DELETE CASCADE,
    CONSTRAINT OrderItem_Product_FK FOREIGN KEY (ProductID)
        REFERENCES Product (ProductID) ON DELETE RESTRICT,
    CONSTRAINT OrderItem_Qty_CHK CHECK (Quantity > 0),
    CONSTRAINT OrderItem_Price_CHK CHECK (UnitPrice >= 0),
    CONSTRAINT OrderItem_Discount_CHK CHECK (DiscountAmount >= 0)
);

-- 6. Payment (1:1 with Order, enforced by the UNIQUE constraint on OrderID)
CREATE TABLE Payment (
    PaymentID INT GENERATED ALWAYS AS IDENTITY,
    OrderID INT NOT NULL,
    PaymentMethod VARCHAR(50) NOT NULL,
    Amount NUMERIC(12, 2) NOT NULL,
    PaymentStatus VARCHAR(20) DEFAULT 'Pending' NOT NULL,
    TransactionReference VARCHAR(100),
    PaidAt TIMESTAMPTZ,
    CONSTRAINT Payment_PK PRIMARY KEY (PaymentID),
    CONSTRAINT Payment_OrderID_UNQ UNIQUE (OrderID),
    CONSTRAINT Payment_Order_FK FOREIGN KEY (OrderID)
        REFERENCES "Order" (OrderID) ON DELETE RESTRICT,
    CONSTRAINT Payment_Amount_CHK CHECK (Amount >= 0),
    CONSTRAINT Payment_Status_CHK CHECK (PaymentStatus IN ('Pending', 'Captured', 'Failed', 'Refunded'))
);

-- 7. Shipment (1:1 with Order, enforced by the UNIQUE constraint on OrderID)
CREATE TABLE Shipment (
    ShipmentID INT GENERATED ALWAYS AS IDENTITY,
    OrderID INT NOT NULL,
    AddressID INT NOT NULL,
    Carrier VARCHAR(100) NOT NULL,
    TrackingNumber VARCHAR(100),
    ShipmentStatus VARCHAR(20) DEFAULT 'Manifest' NOT NULL,
    EstimatedDelivery TIMESTAMPTZ,
    ShippedAt TIMESTAMPTZ,
    CONSTRAINT Shipment_PK PRIMARY KEY (ShipmentID),
    CONSTRAINT Shipment_OrderID_UNQ UNIQUE (OrderID),
    CONSTRAINT Shipment_Order_FK FOREIGN KEY (OrderID)
        REFERENCES "Order" (OrderID) ON DELETE RESTRICT,
    CONSTRAINT Shipment_Address_FK FOREIGN KEY (AddressID)
        REFERENCES Address (AddressID) ON DELETE RESTRICT,
    CONSTRAINT Shipment_Status_CHK CHECK (ShipmentStatus IN ('Manifest', 'In Transit', 'Delivered'))
);

-- 8. Promotion
CREATE TABLE Promotion (
    PromotionID INT GENERATED ALWAYS AS IDENTITY,
    PromoCode VARCHAR(50) NOT NULL,
    Name VARCHAR(150) NOT NULL,
    DiscountPercentage NUMERIC(5, 2) NOT NULL,
    MaxDiscountAmount NUMERIC(12, 2),
    StartDate TIMESTAMPTZ NOT NULL,
    EndDate TIMESTAMPTZ NOT NULL,
    IsActive BOOLEAN DEFAULT TRUE NOT NULL,
    CONSTRAINT Promotion_PK PRIMARY KEY (PromotionID),
    CONSTRAINT Promotion_Code_UNQ UNIQUE (PromoCode),
    CONSTRAINT Promotion_Dates_CHK CHECK (EndDate > StartDate),
    CONSTRAINT Promotion_Pct_CHK CHECK (DiscountPercentage > 0 AND DiscountPercentage <= 100)
);

-- 9. OrderPromotion (junction table for the Order - Promotion many-to-many relationship)
CREATE TABLE OrderPromotion (
    OrderPromotionID INT GENERATED ALWAYS AS IDENTITY,
    OrderID INT NOT NULL,
    PromotionID INT NOT NULL,
    AppliedDiscount NUMERIC(12, 2) NOT NULL,
    CONSTRAINT OrderPromotion_PK PRIMARY KEY (OrderPromotionID),
    CONSTRAINT OrderPromotion_Order_FK FOREIGN KEY (OrderID)
        REFERENCES "Order" (OrderID) ON DELETE CASCADE,
    CONSTRAINT OrderPromotion_Promotion_FK FOREIGN KEY (PromotionID)
        REFERENCES Promotion (PromotionID) ON DELETE RESTRICT,
    CONSTRAINT OrderPromotion_UNQ UNIQUE (OrderID, PromotionID)
);

-- 10. ProductReview
CREATE TABLE ProductReview (
    ReviewID INT GENERATED ALWAYS AS IDENTITY,
    ProductID INT NOT NULL,
    CustomerID INT NOT NULL,
    Rating INT NOT NULL,
    Comment TEXT,
    ReviewDate TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP NOT NULL,
    CONSTRAINT ProductReview_PK PRIMARY KEY (ReviewID),
    CONSTRAINT ProductReview_Product_FK FOREIGN KEY (ProductID)
        REFERENCES Product (ProductID) ON DELETE CASCADE,
    CONSTRAINT ProductReview_Customer_FK FOREIGN KEY (CustomerID)
        REFERENCES Customer (CustomerID) ON DELETE CASCADE,
    CONSTRAINT ProductReview_UNQ UNIQUE (ProductID, CustomerID),
    CONSTRAINT ProductReview_Rating_CHK CHECK (Rating BETWEEN 1 AND 5)
);

-- 11. Indexes on foreign key columns
-- (columns that already lead a UNIQUE constraint, like Payment.OrderID, are indexed already)
CREATE INDEX IX_Address_CustomerID ON Address (CustomerID);
CREATE INDEX IX_Order_CustomerID ON "Order" (CustomerID);
CREATE INDEX IX_OrderItem_OrderID ON OrderItem (OrderID);
CREATE INDEX IX_OrderItem_ProductID ON OrderItem (ProductID);
CREATE INDEX IX_Shipment_AddressID ON Shipment (AddressID);
CREATE INDEX IX_OrderPromotion_PromotionID ON OrderPromotion (PromotionID);
CREATE INDEX IX_ProductReview_CustomerID ON ProductReview (CustomerID);
```

Check the result in `psql`:

```sql
\dt
\d "Order"
```
