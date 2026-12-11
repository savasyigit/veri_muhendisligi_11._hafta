# Data Warehouse: Conceptual (Dimensional) Model

The OLTP model in [04_physical_model.md](04_physical_model.md) is built for **writing** single orders fast and safely: it is normalized (3NF).
Analysts ask different questions: "revenue per month and category", "which promotion worked?".
Answering those on the OLTP schema means joining many tables over and over.

A data warehouse (DWH) reorganizes the same data for **reading and aggregating**. We use a **star schema**:

- **Fact tables** hold the measurable events of a business process (numbers you sum, count or average).
- **Dimension tables** hold the context around those events (who, what, when, under which conditions).

## 1. Business processes and grain

The first decision in dimensional modeling is the **grain**: what does one row of the fact table mean?

1. **`Fact_Sales_Order_Line`**: grain = **one order line** (one `OrderItem`).
   * It is the lowest level of detail of a sale, so every higher level (order, day, customer) can be computed from it.
   * It flattens `Order`, `OrderItem`, `OrderPromotion`, `Payment` and `Shipment` into one table.
   * *Measures:* `Quantity`, `UnitPrice`, `GrossAmount`, `DiscountAmount`, `NetAmount`.

2. **`Fact_Product_Review`**: grain = **one review**.
   * Reviews are a different business process with a different grain. Putting them into the sales fact would multiply sales rows.
   * *Measure:* `Rating` (1–5).

> **Why is there no payment amount in the sales fact?** A payment belongs to the whole order, while the fact row is one *line*.
> Copying the order's payment amount onto every line would count it two or three times when summed.
> The line-level `NetAmount` already adds up to the order total, which is equal to the payment amount.

## 2. Dimensions

* **`Dim_Customer`**: customer profile attributes.
* **`Dim_Product`**: product attributes, including the category (denormalized into the same table).
* **`Dim_Promotion`**: promotion attributes. It has a special row `NONE` for lines without a promotion, so the fact's FK is never NULL.
* **`Dim_Date`**: a calendar with one row per day (year, quarter, month, day name, weekend flag). It is filled once for a range of years.
* **`Dim_Order_Status`**: a **junk dimension**. It collects the low-cardinality status flags (order status, payment status, shipment status) into one small table of their combinations, instead of three tiny dimensions.

Two more dimensional modeling terms appear in this model:

* **Degenerate dimension:** `OrderID` and `OrderItemID` are stored directly in the fact table without a dimension table of their own. They are useful for drill-through ("show me this order") and for counting distinct orders.
* **Role-playing dimension:** `Dim_Date` is used three times by the same fact: `OrderDateKey`, `PaymentDateKey` and `ShipmentDateKey` all point to it.

## 3. Relationships

* **Dim_Customer - Fact_Sales_Order_Line:** One-to-Many
* **Dim_Product - Fact_Sales_Order_Line:** One-to-Many
* **Dim_Promotion - Fact_Sales_Order_Line:** One-to-Many
* **Dim_Order_Status - Fact_Sales_Order_Line:** One-to-Many
* **Dim_Date - Fact_Sales_Order_Line:** One-to-Many, three times (order, payment and shipment date)
* **Dim_Product - Fact_Product_Review:** One-to-Many
* **Dim_Customer - Fact_Product_Review:** One-to-Many
* **Dim_Date - Fact_Product_Review:** One-to-Many (review date)

`Dim_Customer`, `Dim_Product` and `Dim_Date` are shared by both facts. Shared dimensions are called **conformed dimensions**. They let you compare the two business processes, e.g. sales vs. ratings per product.

## 4. Visual Representation

```mermaid
erDiagram
    Dim_Customer     ||--o{ Fact_Sales_Order_Line : "buys"
    Dim_Product      ||--o{ Fact_Sales_Order_Line : "is sold in"
    Dim_Promotion    ||--o{ Fact_Sales_Order_Line : "applies to"
    Dim_Order_Status ||--o{ Fact_Sales_Order_Line : "describes"
    Dim_Date         ||--o{ Fact_Sales_Order_Line : "order / payment / shipment date"
    Dim_Customer     ||--o{ Fact_Product_Review : "writes"
    Dim_Product      ||--o{ Fact_Product_Review : "is reviewed in"
    Dim_Date         ||--o{ Fact_Product_Review : "review date"
```

## 5. What changed compared to the OLTP model

* **1:1 tables are absorbed:** `Payment` and `Shipment` disappear as tables. Their statuses go into the junk dimension, and their dates become role-playing date keys on the fact.
* **The many-to-many is flattened:** the promotion of the order is attached to every line as `PromotionSK`, and the discount is already split per line (`OrderItem.DiscountAmount` in the OLTP data).
  This works because in this data an order has **at most one** promotion. If orders could have several promotions, you would need a bridge table between the fact and `Dim_Promotion`, or one fact row per (line, promotion).
* **Timestamps become date keys:** instead of a timestamp on every table, the fact stores integer keys (`20261115`) to `Dim_Date`. Slicing by quarter, weekday or month is then a simple join.
* **History:** the dimensions in this example are **SCD Type 1**: every load overwrites them, so no history is kept. If a customer's attributes should be tracked over time, `Dim_Customer` would need SCD Type 2 columns (`ValidFrom`, `ValidTo`, `IsCurrent`).
