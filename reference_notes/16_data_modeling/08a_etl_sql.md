# ETL with SQL: Load the DWH from the OLTP Tables

Source: the OLTP tables ([04](04_physical_model.md), [05](05_fill_oltp_tables.md)). Target: the `dwh` schema ([07](07_dwh_physical_model.md)). Both live in the same database, so plain `INSERT ... SELECT` statements are enough. A table name without a prefix is an OLTP table; `dwh.` marks the warehouse.

This is a **full reload**:

- every run empties the dimensions and facts and loads them again,
- surrogate keys are regenerated each time,
- no history is kept (SCD Type 1).

`Dim_Date` is the exception: it is filled once and never emptied.

Order matters: dimensions first, then facts. A fact row can only be loaded once the SKs it points to exist.

## 1. Empty the tables

```sql
-- facts and dimensions together, so no FK points to a deleted row
TRUNCATE dwh.Fact_Sales_Order_Line, dwh.Fact_Product_Review,
         dwh.Dim_Customer, dwh.Dim_Product, dwh.Dim_Promotion, dwh.Dim_Order_Status
RESTART IDENTITY;
```

## 2. Load the dimensions

```sql
-- Calendar 2020-2030; ON CONFLICT makes it safe to run again.
-- FM removes padding; day/month names are in English, independent of the server locale.
INSERT INTO dwh.Dim_Date (
    DateKey, FullDate, DayOfWeek, DayName, DayOfMonth,
    MonthNumber, MonthName, Quarter, Year, IsWeekend
)
SELECT
    to_char(datum, 'YYYYMMDD')::INT,
    datum,
    extract(isodow FROM datum)::INT,
    to_char(datum, 'FMDay'),
    extract(day FROM datum)::INT,
    extract(month FROM datum)::INT,
    to_char(datum, 'FMMonth'),
    extract(quarter FROM datum)::INT,
    extract(year FROM datum)::INT,
    extract(isodow FROM datum) IN (6, 7)
FROM (
    SELECT d::DATE AS datum
    FROM generate_series('2020-01-01'::DATE, '2030-12-31'::DATE, INTERVAL '1 day') AS d
) AS days
ON CONFLICT (DateKey) DO NOTHING;

-- Customers
INSERT INTO dwh.Dim_Customer (CustomerNK, FirstName, LastName, Email, Phone, IsActiveStatus)
SELECT CustomerID, FirstName, LastName, Email, Phone, IsActive
FROM Customer;

-- Products
INSERT INTO dwh.Dim_Product (ProductNK, SKU, ProductName, Description, Category, IsDiscontinued)
SELECT ProductID, SKU, Name, Description, Category, IsDiscontinued
FROM Product;

-- Promotions, plus the "No Promotion" row (NK = -1) for lines without a promotion
INSERT INTO dwh.Dim_Promotion (PromotionNK, PromoCode, PromoName, DiscountPercentage)
VALUES (-1, 'NONE', 'No Promotion', 0.00);

INSERT INTO dwh.Dim_Promotion (PromotionNK, PromoCode, PromoName, DiscountPercentage)
SELECT PromotionID, PromoCode, Name, DiscountPercentage
FROM Promotion;

-- Junk dimension: the status combinations that actually occur
INSERT INTO dwh.Dim_Order_Status (OrderStatus, PaymentStatus, ShipmentStatus)
SELECT DISTINCT
    o.OrderStatus,
    COALESCE(p.PaymentStatus, 'Pending'),
    COALESCE(s.ShipmentStatus, 'Not Shipped')
FROM "Order" o
LEFT JOIN Payment p ON p.OrderID = o.OrderID
LEFT JOIN Shipment s ON s.OrderID = o.OrderID;
```

## 3. Load the facts

The idea of every fact load:

1. Read the source rows.
2. Swap every natural key for the surrogate key of its dimension (a join on the NK).
3. Turn timestamps into date keys.

```sql
-- A. Sales lines
INSERT INTO dwh.Fact_Sales_Order_Line (
    OrderID, OrderItemID, CustomerSK, ProductSK, PromotionSK, OrderStatusSK,
    OrderDateKey, PaymentDateKey, ShipmentDateKey,
    Quantity, UnitPrice, GrossAmount, DiscountAmount, NetAmount
)
SELECT
    oi.OrderID,
    oi.OrderItemID,
    dc.CustomerSK,
    dp.ProductSK,
    dpr.PromotionSK,
    dos.OrderStatusSK,
    to_char(o.OrderDate, 'YYYYMMDD')::INT,
    to_char(pay.PaidAt, 'YYYYMMDD')::INT,      -- NULL stays NULL
    to_char(ship.ShippedAt, 'YYYYMMDD')::INT,
    oi.Quantity,
    oi.UnitPrice,
    oi.Quantity * oi.UnitPrice,
    oi.DiscountAmount,
    oi.Quantity * oi.UnitPrice - oi.DiscountAmount
FROM OrderItem oi
JOIN "Order" o ON o.OrderID = oi.OrderID
LEFT JOIN Payment pay ON pay.OrderID = o.OrderID
LEFT JOIN Shipment ship ON ship.OrderID = o.OrderID
-- at most one promotion per order in this data, see 06_dwh_conceptual_model.md
LEFT JOIN OrderPromotion op ON op.OrderID = o.OrderID
JOIN dwh.Dim_Customer dc ON dc.CustomerNK = o.CustomerID
JOIN dwh.Dim_Product dp ON dp.ProductNK = oi.ProductID
JOIN dwh.Dim_Promotion dpr ON dpr.PromotionNK = COALESCE(op.PromotionID, -1)
JOIN dwh.Dim_Order_Status dos
  ON dos.OrderStatus = o.OrderStatus
 AND dos.PaymentStatus = COALESCE(pay.PaymentStatus, 'Pending')
 AND dos.ShipmentStatus = COALESCE(ship.ShipmentStatus, 'Not Shipped');

-- B. Reviews
INSERT INTO dwh.Fact_Product_Review (ReviewNK, ProductSK, CustomerSK, ReviewDateKey, Rating)
SELECT
    pr.ReviewID,
    dp.ProductSK,
    dc.CustomerSK,
    to_char(pr.ReviewDate, 'YYYYMMDD')::INT,
    pr.Rating
FROM ProductReview pr
JOIN dwh.Dim_Product dp ON dp.ProductNK = pr.ProductID
JOIN dwh.Dim_Customer dc ON dc.CustomerNK = pr.CustomerID;
```

> `to_char(timestamptz, ...)` uses the session's time zone (`SHOW timezone;`). An order placed at 23:30 in one time zone can fall on the next day in another.
> Run every ETL with the same time zone setting.

## 4. Reconcile with the source

A load is not finished until its numbers match the source. Every row of this query should show `ok = true`:

```sql
SELECT 'order lines' AS check_name,
       (SELECT COUNT(*) FROM OrderItem)::NUMERIC AS source,
       (SELECT COUNT(*) FROM dwh.Fact_Sales_Order_Line)::NUMERIC AS dwh,
       (SELECT COUNT(*) FROM OrderItem) = (SELECT COUNT(*) FROM dwh.Fact_Sales_Order_Line) AS ok
UNION ALL
SELECT 'revenue',
       (SELECT SUM(TotalAmount) FROM "Order"),
       (SELECT SUM(NetAmount) FROM dwh.Fact_Sales_Order_Line),
       (SELECT SUM(TotalAmount) FROM "Order") = (SELECT SUM(NetAmount) FROM dwh.Fact_Sales_Order_Line)
UNION ALL
SELECT 'discount',
       (SELECT SUM(AppliedDiscount) FROM OrderPromotion),
       (SELECT SUM(DiscountAmount) FROM dwh.Fact_Sales_Order_Line),
       (SELECT SUM(AppliedDiscount) FROM OrderPromotion) = (SELECT SUM(DiscountAmount) FROM dwh.Fact_Sales_Order_Line)
UNION ALL
SELECT 'reviews',
       (SELECT COUNT(*) FROM ProductReview),
       (SELECT COUNT(*) FROM dwh.Fact_Product_Review),
       (SELECT COUNT(*) FROM ProductReview) = (SELECT COUNT(*) FROM dwh.Fact_Product_Review);
```
