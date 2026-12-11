# Sample Analytic Queries on the Star Schema

Every query follows the same star-join pattern:

1. start from a fact table,
2. join the dimensions you want to slice by,
3. group by dimension attributes and aggregate the measures.

Two rules keep the numbers right:

* The sales fact's grain is the **order line**. To count orders, use `COUNT(DISTINCT OrderID)`, not `COUNT(*)`.
* Never join two fact tables to each other directly (see query 5).

## 1. Revenue and order trends over time
Monthly orders, items sold, revenue and average order value.
```sql
SELECT
    d.Year,
    d.MonthName,
    COUNT(DISTINCT f.OrderID) AS TotalOrders,
    SUM(f.Quantity) AS TotalItemsSold,
    SUM(f.NetAmount) AS NetRevenue,
    ROUND(SUM(f.NetAmount) / COUNT(DISTINCT f.OrderID), 2) AS AverageOrderValue
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Date d ON f.OrderDateKey = d.DateKey
GROUP BY d.Year, d.MonthNumber, d.MonthName
ORDER BY d.Year, d.MonthNumber;
```

## 2. High-value customers (RFM input)
Top 10 customers by total spend, with their order count and last purchase date.
```sql
SELECT
    c.CustomerSK,
    c.FirstName || ' ' || c.LastName AS CustomerName,
    c.Email,
    COUNT(DISTINCT f.OrderID) AS TotalOrdersPlaced,
    SUM(f.NetAmount) AS LifetimeValue,
    MAX(d.FullDate) AS MostRecentPurchaseDate
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Customer c ON f.CustomerSK = c.CustomerSK
JOIN dwh.Dim_Date d ON f.OrderDateKey = d.DateKey
GROUP BY c.CustomerSK, c.FirstName, c.LastName, c.Email
ORDER BY LifetimeValue DESC
LIMIT 10;
```

## 3. Product categories: revenue and discounts
Which categories bring the most revenue, and how much of their gross revenue is given away as discount.
```sql
SELECT
    p.Category,
    SUM(f.Quantity) AS UnitsSold,
    SUM(f.GrossAmount) AS GrossRevenue,
    SUM(f.DiscountAmount) AS TotalDiscountsGiven,
    SUM(f.NetAmount) AS NetRevenue,
    ROUND(SUM(f.DiscountAmount) / NULLIF(SUM(f.GrossAmount), 0) * 100, 2) AS DiscountRatePct
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Product p ON f.ProductSK = p.ProductSK
GROUP BY p.Category
ORDER BY NetRevenue DESC;
```

## 4. Promotion performance
How many orders used each promotion, and how much revenue it cost. The `NONE` row shows orders without a promotion.
```sql
SELECT
    promo.PromoCode,
    promo.PromoName,
    COUNT(DISTINCT f.OrderID) AS OrdersApplied,
    SUM(f.GrossAmount) AS GrossRevenue,
    SUM(f.DiscountAmount) AS RevenueSacrificed,
    SUM(f.NetAmount) AS RealizedRevenue
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Promotion promo ON f.PromotionSK = promo.PromotionSK
GROUP BY promo.PromoCode, promo.PromoName
ORDER BY OrdersApplied DESC;
```

## 5. Review ratings vs. sales per product (drill-across)
Do badly rated products sell less? The answer needs both facts. They share the conformed dimension `Dim_Product`.

**The wrong way** is to join both facts to `Dim_Product` in one query:

```
Dim_Product ──< Fact_Product_Review
            └─< Fact_Sales_Order_Line
```

A product with 3 reviews and 10 sales lines then produces 3 × 10 = 30 joined rows. `SUM(Quantity)` is multiplied by 3, and the average rating is weighted by the number of sales lines.
This is called a **chasm trap** (fan-out).

**The right way** (drill-across): aggregate each fact to the same grain (product) **separately**, then join the results.
```sql
WITH Reviews AS (
    SELECT ProductSK,
           ROUND(AVG(Rating), 2) AS AverageReviewRating,
           COUNT(*) AS TotalReviewsReceived
    FROM dwh.Fact_Product_Review
    GROUP BY ProductSK
),
Sales AS (
    SELECT ProductSK,
           SUM(Quantity) AS TotalUnitsSold,
           SUM(NetAmount) AS TotalNetRevenue
    FROM dwh.Fact_Sales_Order_Line
    GROUP BY ProductSK
)
SELECT
    p.ProductName,
    p.Category,
    r.AverageReviewRating,
    COALESCE(r.TotalReviewsReceived, 0) AS TotalReviewsReceived,
    COALESCE(s.TotalUnitsSold, 0) AS TotalUnitsSold,
    COALESCE(s.TotalNetRevenue, 0) AS TotalNetRevenue
FROM dwh.Dim_Product p
LEFT JOIN Reviews r ON r.ProductSK = p.ProductSK
LEFT JOIN Sales s ON s.ProductSK = p.ProductSK
ORDER BY r.AverageReviewRating DESC NULLS LAST;
```

## 6. Order fulfilment latency (days to ship)
How many days pass between the order and the shipment, by order month.
The fact has one row per *line*, so the query first reduces it to one row per order. Otherwise orders with many lines would weigh more in the average.
```sql
WITH ShippedOrders AS (
    SELECT DISTINCT OrderID, OrderDateKey, ShipmentDateKey
    FROM dwh.Fact_Sales_Order_Line
    WHERE ShipmentDateKey IS NOT NULL
)
SELECT
    d_order.Year,
    d_order.MonthName,
    COUNT(*) AS ShippedOrders,
    ROUND(AVG(d_ship.FullDate - d_order.FullDate), 1) AS AvgDaysToShip,
    MAX(d_ship.FullDate - d_order.FullDate) AS MaxDaysToShip
FROM ShippedOrders o
JOIN dwh.Dim_Date d_order ON o.OrderDateKey = d_order.DateKey      -- Dim_Date in the "order date" role
JOIN dwh.Dim_Date d_ship ON o.ShipmentDateKey = d_ship.DateKey     -- Dim_Date in the "shipment date" role
GROUP BY d_order.Year, d_order.MonthNumber, d_order.MonthName
ORDER BY d_order.Year, d_order.MonthNumber;
```

## 7. Weekend vs. weekday shopping
Do customers behave differently on weekends?
```sql
SELECT
    d.IsWeekend,
    COUNT(DISTINCT f.OrderID) AS TotalOrders,
    SUM(f.Quantity) AS TotalItemsBought,
    SUM(f.NetAmount) AS GeneratedRevenue,
    ROUND(SUM(f.NetAmount) / COUNT(DISTINCT f.OrderID), 2) AS AverageOrderValue
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Date d ON f.OrderDateKey = d.DateKey
GROUP BY d.IsWeekend;
```

## 8. Month-over-month revenue growth
`LAG` reads the previous month's revenue so each month can be compared with it.
```sql
WITH MonthlySales AS (
    SELECT
        d.Year,
        d.MonthNumber,
        d.MonthName,
        SUM(f.NetAmount) AS MonthlyRevenue
    FROM dwh.Fact_Sales_Order_Line f
    JOIN dwh.Dim_Date d ON f.OrderDateKey = d.DateKey
    GROUP BY d.Year, d.MonthNumber, d.MonthName
)
SELECT
    Year,
    MonthName,
    MonthlyRevenue,
    LAG(MonthlyRevenue) OVER (ORDER BY Year, MonthNumber) AS PreviousMonthRevenue,
    ROUND(
        (MonthlyRevenue - LAG(MonthlyRevenue) OVER (ORDER BY Year, MonthNumber))
        / NULLIF(LAG(MonthlyRevenue) OVER (ORDER BY Year, MonthNumber), 0) * 100, 2
    ) AS MoM_Growth_Pct
FROM MonthlySales
ORDER BY Year, MonthNumber;
```

## 9. Best-selling product per category
`DENSE_RANK` ranks products inside each category by quantity sold; rank 1 is the best seller (ties share the rank).
```sql
WITH RankedProducts AS (
    SELECT
        p.Category,
        p.ProductName,
        p.SKU,
        SUM(f.Quantity) AS TotalQtySold,
        DENSE_RANK() OVER (PARTITION BY p.Category ORDER BY SUM(f.Quantity) DESC) AS SalesRank
    FROM dwh.Fact_Sales_Order_Line f
    JOIN dwh.Dim_Product p ON f.ProductSK = p.ProductSK
    GROUP BY p.Category, p.ProductName, p.SKU
)
SELECT Category, ProductName, SKU, TotalQtySold
FROM RankedProducts
WHERE SalesRank = 1
ORDER BY Category;
```

## 10. Unpaid and cancelled orders
How much value is stuck in orders that are still pending or that failed? The junk dimension makes this a simple filter.
```sql
SELECT
    os.OrderStatus,
    os.PaymentStatus,
    COUNT(DISTINCT f.OrderID) AS StuckOrderCount,
    SUM(f.NetAmount) AS StuckValue,
    ROUND(SUM(f.NetAmount) / COUNT(DISTINCT f.OrderID), 2) AS AverageStuckOrder
FROM dwh.Fact_Sales_Order_Line f
JOIN dwh.Dim_Order_Status os ON f.OrderStatusSK = os.OrderStatusSK
WHERE os.PaymentStatus IN ('Pending', 'Failed')
GROUP BY os.OrderStatus, os.PaymentStatus;
```
