# Fill the OLTP Tables with Sample Data

This script fills the tables from [04_physical_model.md](04_physical_model.md) with realistic, **internally consistent** data:

| Order status | Payment                    | Shipment                                 |
|--------------|----------------------------|------------------------------------------|
| Pending      | Pending, not paid yet      | none                                     |
| Cancelled    | Failed                     | none                                     |
| Processing   | Captured                   | Manifest (label printed, not shipped)    |
| Shipped      | Captured                   | In Transit, `ShippedAt` after `PaidAt`   |
| Delivered    | Captured                   | Delivered                                |

Other rules the data follows:

* An order date is within the last 60 days. Payment comes after the order, and shipment after the payment.
* A promotion is applied only if it was valid on the order date. Its discount is split across the order lines in proportion to each line's amount (`OrderItem.DiscountAmount`). The lines always add up to the order total.
* Only customers who received a product (a delivered order) review it, and only once.

Run it once, right after the DDL. The statements are plain SQL and must run in order: run the whole block as a script (DBeaver: Alt+X) or one statement after the other. Every run produces different data, because orders, products and ratings are picked with `random()`.

```sql
-- 1. 20 customers
INSERT INTO Customer (FirstName, LastName, Email, Phone, PasswordHash, IsActive)
SELECT
    (ARRAY['John', 'Jane', 'Michael', 'Emily', 'David', 'Sarah', 'James', 'Amanda', 'Robert', 'Jessica'])[mod(i, 10) + 1],
    (ARRAY['Smith', 'Johnson', 'Williams', 'Brown', 'Jones', 'Garcia', 'Miller', 'Davis', 'Rodriguez', 'Martinez'])[mod(i, 10) + 1],
    'user' || i || '@example.com',
    '+15550100' || lpad(i::text, 2, '0'),
    '$2b$12$eImiTXuWVxfM37uY4JANjQ==',   -- mock bcrypt hash, never store real passwords
    TRUE
FROM generate_series(1, 20) AS s(i);

-- 2. One address per customer
INSERT INTO Address (CustomerID, AddressLine, City, PostalCode, Country)
SELECT
    CustomerID,
    (100 + CustomerID * 7) || ' ' || (ARRAY['Main St', 'Broadway', 'Oak Ave', 'Pine Rd', 'Maple Blvd'])[mod(CustomerID, 5) + 1],
    (ARRAY['New York', 'Chicago', 'Austin', 'Seattle', 'Boston'])[mod(CustomerID, 5) + 1],
    (10000 + CustomerID * 37)::text,
    'USA'
FROM Customer;

-- 3. 15 products across categories
INSERT INTO Product (SKU, Name, Description, Price, StockQuantity, Category)
VALUES
    ('TECH-001',   'Wireless Mouse',      'Ergonomic 2.4GHz mouse',              29.99, 150, 'Electronics'),
    ('TECH-002',   'Mechanical Keyboard', 'RGB backlit blue switches',           89.99,  80, 'Electronics'),
    ('TECH-003',   '4K Monitor',          '27-inch IPS ultra-thin display',     349.99,  30, 'Electronics'),
    ('HOME-001',   'Coffee Maker',        'Programmable 12-cup machine',         49.99,  60, 'Home & Kitchen'),
    ('HOME-002',   'Blender',             'High-speed professional blender',    119.99,  45, 'Home & Kitchen'),
    ('HOME-003',   'Air Fryer',           '5.8QT digital touchscreen fryer',     99.99,  75, 'Home & Kitchen'),
    ('CLOT-001',   'Running Shoes',       'Breathable lightweight sneakers',     79.99, 120, 'Apparel'),
    ('CLOT-002',   'Hoodie',              'Unisex cotton fleece pullover',       39.99, 200, 'Apparel'),
    ('CLOT-003',   'Jeans',               'Slim fit stretch denim pants',        59.99, 140, 'Apparel'),
    ('BOOK-001',   'Sci-Fi Novel',        'Best-selling space opera odyssey',    14.99, 300, 'Books'),
    ('BOOK-002',   'Cookbook',            '100 easy weeknight recipes',          24.99, 180, 'Books'),
    ('FIT-001',    'Yoga Mat',            'Eco-friendly non-slip exercise mat',  22.50, 250, 'Fitness'),
    ('FIT-002',    'Dumbbells Set',       'Adjustable weights pair up to 50lbs',199.99,  25, 'Fitness'),
    ('GAMES-001',  'Board Game',          'Strategy tabletop game for families', 34.99,  90, 'Games'),
    ('OFFICE-001', 'Desk Chair',          'Ergonomic mesh high-back chair',     159.99,  40, 'Furniture');

-- 4. 3 promotions with different validity windows (LOYAL15 has already ended)
INSERT INTO Promotion (PromoCode, Name, DiscountPercentage, MaxDiscountAmount, StartDate, EndDate, IsActive)
VALUES
    ('WELCOME10', 'New Customer Discount', 10.00, 20.00, NOW() - INTERVAL '90 days', NOW() + INTERVAL '60 days', TRUE),
    ('SUMMER20',  'Seasonal Flash Sale',   20.00, 50.00, NOW() - INTERVAL '20 days', NOW() + INTERVAL '15 days', TRUE),
    ('LOYAL15',   'Loyalty Discount',      15.00, NULL,  NOW() - INTERVAL '45 days', NOW() - INTERVAL '10 days', FALSE);

-- 5. 110 orders: a random customer, a date within the last 60 days, a status by probability
INSERT INTO "Order" (CustomerID, OrderDate, TotalAmount, OrderStatus)
SELECT
    c.CustomerID,
    NOW() - g.r_date * INTERVAL '60 days',
    0.00,
    CASE
        WHEN g.r_status < 0.10 THEN 'Cancelled'
        WHEN g.r_status < 0.20 THEN 'Pending'
        WHEN g.r_status < 0.30 THEN 'Processing'
        WHEN g.r_status < 0.50 THEN 'Shipped'
        ELSE 'Delivered'
    END
FROM (
    SELECT random() AS r_customer, random() AS r_date, random() AS r_status
    FROM generate_series(1, 110)
) AS g
JOIN (
    SELECT CustomerID, row_number() OVER (ORDER BY CustomerID) AS rn, COUNT(*) OVER () AS n
    FROM Customer
) AS c ON c.rn = 1 + floor(g.r_customer * c.n);

-- 6. Order items: 1 to 3 different products per order, quantity 1 or 2, at today's catalog price
INSERT INTO OrderItem (OrderID, ProductID, Quantity, UnitPrice)
SELECT o.OrderID, p.ProductID, 1 + floor(random() * 2)::int, p.Price
FROM (SELECT OrderID, 1 + floor(random() * 3)::int AS item_count FROM "Order") AS o
CROSS JOIN LATERAL (
    SELECT ProductID, Price
    FROM Product
    ORDER BY random()
    LIMIT o.item_count
) AS p;

-- 7. About 30% of orders use a promotion that was valid on the order date
INSERT INTO OrderPromotion (OrderID, PromotionID, AppliedDiscount)
SELECT
    o.OrderID,
    pr.PromotionID,
    ROUND(LEAST(t.Gross * pr.DiscountPercentage / 100, COALESCE(pr.MaxDiscountAmount, t.Gross)), 2)
FROM "Order" o
JOIN (SELECT OrderID, SUM(Quantity * UnitPrice) AS Gross FROM OrderItem GROUP BY OrderID) AS t
  ON t.OrderID = o.OrderID
CROSS JOIN LATERAL (
    SELECT PromotionID, DiscountPercentage, MaxDiscountAmount
    FROM Promotion
    WHERE o.OrderDate BETWEEN StartDate AND EndDate
    ORDER BY random()
    LIMIT 1
) AS pr
WHERE random() < 0.30;

-- 8. Split each order's discount across its lines in proportion to their amount
UPDATE OrderItem oi
SET DiscountAmount = ROUND(op.AppliedDiscount * oi.Quantity * oi.UnitPrice / t.Gross, 2)
FROM OrderPromotion op
JOIN (SELECT OrderID, SUM(Quantity * UnitPrice) AS Gross FROM OrderItem GROUP BY OrderID) AS t
  ON t.OrderID = op.OrderID
WHERE oi.OrderID = op.OrderID;

-- 9. Put the rounding remainder (a cent or two) on the biggest line of the order
UPDATE OrderItem oi
SET DiscountAmount = oi.DiscountAmount + r.Remainder
FROM (
    SELECT DISTINCT ON (x.OrderID)
        x.OrderItemID,
        op.AppliedDiscount - SUM(x.DiscountAmount) OVER (PARTITION BY x.OrderID) AS Remainder
    FROM OrderItem x
    JOIN OrderPromotion op ON op.OrderID = x.OrderID
    ORDER BY x.OrderID, x.Quantity * x.UnitPrice DESC
) AS r
WHERE oi.OrderItemID = r.OrderItemID
  AND r.Remainder <> 0;

-- 10. Order total = sum of the lines minus their discount
UPDATE "Order" o
SET TotalAmount = t.Net
FROM (SELECT OrderID, SUM(Quantity * UnitPrice - DiscountAmount) AS Net FROM OrderItem GROUP BY OrderID) AS t
WHERE o.OrderID = t.OrderID;

-- 11. Payment: every order has one; only paid orders have PaidAt
INSERT INTO Payment (OrderID, PaymentMethod, Amount, PaymentStatus, TransactionReference, PaidAt)
SELECT
    OrderID,
    (ARRAY['Credit Card', 'PayPal', 'Apple Pay', 'Bank Transfer'])[1 + floor(random() * 4)::int],
    TotalAmount,
    CASE OrderStatus WHEN 'Pending' THEN 'Pending' WHEN 'Cancelled' THEN 'Failed' ELSE 'Captured' END,
    CASE WHEN OrderStatus IN ('Pending', 'Cancelled') THEN NULL ELSE 'ch_' || md5(random()::text) END,
    CASE WHEN OrderStatus IN ('Pending', 'Cancelled') THEN NULL ELSE OrderDate + random() * INTERVAL '2 hours' END
FROM "Order";

-- 12. Shipment: only for paid orders, shipped 1-4 days after payment (never in the future)
INSERT INTO Shipment (OrderID, AddressID, Carrier, TrackingNumber, ShipmentStatus, EstimatedDelivery, ShippedAt)
SELECT
    o.OrderID,
    a.AddressID,
    (ARRAY['FedEx', 'UPS', 'USPS', 'DHL'])[1 + floor(random() * 4)::int],
    CASE WHEN s.ShippedAt IS NULL THEN NULL ELSE '1Z' || upper(substring(md5(random()::text) FROM 1 FOR 12)) END,
    CASE o.OrderStatus WHEN 'Processing' THEN 'Manifest' WHEN 'Shipped' THEN 'In Transit' ELSE 'Delivered' END,
    o.OrderDate + INTERVAL '5 days',
    s.ShippedAt
FROM "Order" o
JOIN Payment p ON p.OrderID = o.OrderID
JOIN Address a ON a.CustomerID = o.CustomerID
CROSS JOIN LATERAL (
    SELECT CASE
        WHEN o.OrderStatus = 'Processing' THEN NULL
        ELSE LEAST(NOW(), p.PaidAt + (1 + random() * 3) * INTERVAL '1 day')
    END AS ShippedAt
) AS s
WHERE o.OrderStatus IN ('Processing', 'Shipped', 'Delivered');

-- 13. Reviews: about half of the delivered (customer, product) pairs get one review.
--    The comment matches the rating, and the review is written after the shipment.
INSERT INTO ProductReview (ProductID, CustomerID, Rating, Comment, ReviewDate)
SELECT
    ProductID,
    CustomerID,
    Rating,
    (ARRAY['Terrible experience.', 'Not great, would not buy again.', 'Decent quality for the price.',
           'Good product, does the job.', 'Fantastic product!'])[Rating],
    ReviewDate
FROM (
    SELECT DISTINCT ON (o.CustomerID, oi.ProductID)
        oi.ProductID,
        o.CustomerID,
        1 + floor(random() * 5)::int AS Rating,
        LEAST(NOW(), s.ShippedAt + random() * INTERVAL '7 days') AS ReviewDate
    FROM OrderItem oi
    JOIN "Order" o ON o.OrderID = oi.OrderID
    JOIN Shipment s ON s.OrderID = o.OrderID
    WHERE o.OrderStatus = 'Delivered'
    ORDER BY o.CustomerID, oi.ProductID, s.ShippedAt
) AS delivered_pairs
WHERE random() < 0.5;
```

## Check the data

```sql
-- row counts
SELECT 'customer' AS table_name, COUNT(*) FROM Customer
UNION ALL SELECT 'order',          COUNT(*) FROM "Order"
UNION ALL SELECT 'orderitem',      COUNT(*) FROM OrderItem
UNION ALL SELECT 'payment',        COUNT(*) FROM Payment
UNION ALL SELECT 'shipment',       COUNT(*) FROM Shipment
UNION ALL SELECT 'orderpromotion', COUNT(*) FROM OrderPromotion
UNION ALL SELECT 'productreview',  COUNT(*) FROM ProductReview;

-- status combinations: every row should match the table at the top of this page
SELECT o.OrderStatus, p.PaymentStatus, s.ShipmentStatus, COUNT(*)
FROM "Order" o
JOIN Payment p ON p.OrderID = o.OrderID
LEFT JOIN Shipment s ON s.OrderID = o.OrderID
GROUP BY 1, 2, 3
ORDER BY 1;

-- order total = sum of lines - discount (expect 0 rows)
SELECT o.OrderID, o.TotalAmount, SUM(oi.Quantity * oi.UnitPrice - oi.DiscountAmount) AS lines_total
FROM "Order" o
JOIN OrderItem oi ON oi.OrderID = o.OrderID
GROUP BY o.OrderID, o.TotalAmount
HAVING o.TotalAmount <> SUM(oi.Quantity * oi.UnitPrice - oi.DiscountAmount);
```
