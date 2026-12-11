# Logical Data Modeling

The logical model turns the conceptual model into a **relational schema**:

- every entity becomes a table,
- every table gets attributes, a primary key (PK) and foreign keys (FK),
- many-to-many relationships are resolved with junction tables,
- the schema is normalized (3NF).

Data types are still **generic** (Integer, String, Decimal, Timestamp, Boolean, Text).
The logical model does not depend on any database product. Choosing PostgreSQL types happens in the physical model.

## 1. From conceptual to logical: two design steps

### 1.1 Resolve the many-to-many relationship
`Order - Promotion` is many-to-many. A relational table cannot hold "many" on both sides, so we add a junction table:

```
Order 1 ──< OrderPromotion >── 1 Promotion
```

`OrderPromotion` holds one row per (order, promotion) pair. It can also carry facts about that pair. Here, that fact is the discount amount that was actually applied (`AppliedDiscount`).

### 1.2 Normalize the shipping address (3NF)
A first draft of `Shipment` stores the address directly:

| ShipmentID | OrderID | AddressLine  | City     | PostalCode | Country | Carrier |
|-----------:|--------:|--------------|----------|------------|---------|---------|
| 1          | 10      | 107 Broadway | New York | 10037      | USA     | UPS     |
| 2          | 14      | 107 Broadway | New York | 10037      | USA     | FedEx   |
| 3          | 21      | 107 Broadway | New York | 10037      | USA     | DHL     |

Problems:

- **Redundancy:** the same customer's address is copied into every shipment.
- **Transitive dependency:** `City`, `PostalCode` and `Country` describe the *address*, not the *shipment* (`ShipmentID → address → City`). This violates 3NF.
- **Update anomaly:** if the customer moves, you have to fix many rows, and it is easy to miss one.

Fix: move the address into its own table and let `Shipment` reference it.

```
Customer 1 ──< Address 1 ──< Shipment
```

## 2. Logical Data Model (Relational Schema)

1. **Customer**
   * `CustomerID` (PK, Integer)
   * `FirstName` (String)
   * `LastName` (String)
   * `Email` (String, Unique)
   * `Phone` (String, Nullable)
   * `PasswordHash` (String) – never store plain passwords
   * `CreatedAt` (Timestamp)
   * `IsActive` (Boolean)

2. **Address**
   * `AddressID` (PK, Integer)
   * `CustomerID` (FK → Customer, Integer)
   * `AddressLine` (String)
   * `City` (String)
   * `PostalCode` (String, Nullable)
   * `Country` (String)

3. **Product**
   * `ProductID` (PK, Integer)
   * `SKU` (String, Unique – Stock Keeping Unit)
   * `Name` (String)
   * `Description` (Text)
   * `Price` (Decimal)
   * `StockQuantity` (Integer)
   * `Category` (String)
   * `IsDiscontinued` (Boolean)

4. **Order**
   * `OrderID` (PK, Integer)
   * `CustomerID` (FK → Customer, Integer)
   * `OrderDate` (Timestamp)
   * `TotalAmount` (Decimal) – sum of the lines minus the applied discount
   * `OrderStatus` (String – Pending, Processing, Shipped, Delivered, Cancelled)

5. **OrderItem**
   * `OrderItemID` (PK, Integer)
   * `OrderID` (FK → Order, Integer)
   * `ProductID` (FK → Product, Integer)
   * `Quantity` (Integer)
   * `UnitPrice` (Decimal) – price at the time of purchase, not today's price
   * `DiscountAmount` (Decimal) – this line's share of the order's promotion discount

6. **Payment**
   * `PaymentID` (PK, Integer)
   * `OrderID` (FK → Order, Integer, Unique)
   * `PaymentMethod` (String – Credit Card, PayPal, …)
   * `Amount` (Decimal)
   * `PaymentStatus` (String – Pending, Captured, Failed, Refunded)
   * `TransactionReference` (String, Nullable)
   * `PaidAt` (Timestamp, Nullable)

7. **Shipment**
   * `ShipmentID` (PK, Integer)
   * `OrderID` (FK → Order, Integer, Unique)
   * `AddressID` (FK → Address, Integer)
   * `Carrier` (String)
   * `TrackingNumber` (String, Nullable)
   * `ShipmentStatus` (String – Manifest, In Transit, Delivered)
   * `EstimatedDelivery` (Timestamp)
   * `ShippedAt` (Timestamp, Nullable)

8. **Promotion**
   * `PromotionID` (PK, Integer)
   * `PromoCode` (String, Unique – e.g. SUMMER20)
   * `Name` (String)
   * `DiscountPercentage` (Decimal)
   * `MaxDiscountAmount` (Decimal, Nullable)
   * `StartDate` (Timestamp)
   * `EndDate` (Timestamp)
   * `IsActive` (Boolean)

9. **OrderPromotion** (junction table)
   * `OrderPromotionID` (PK, Integer)
   * `OrderID` (FK → Order, Integer)
   * `PromotionID` (FK → Promotion, Integer)
   * `AppliedDiscount` (Decimal)
   * Unique (`OrderID`, `PromotionID`) – the same promotion cannot be applied twice to one order

10. **ProductReview**
    * `ReviewID` (PK, Integer)
    * `ProductID` (FK → Product, Integer)
    * `CustomerID` (FK → Customer, Integer)
    * `Rating` (Integer – 1 to 5)
    * `Comment` (Text)
    * `ReviewDate` (Timestamp)
    * Unique (`ProductID`, `CustomerID`) – one review per customer per product

## 3. Key points about this Logical Data Model

* Every table has a primary key. Each FK is declared **once**, as an attribute of the child table. For example, `Order.CustomerID` is the FK to `Customer`; there is no second copy of it.
* The `Order - Payment` and `Order - Shipment` one-to-one relationships are enforced with a **unique FK** (`OrderID` is unique in `Payment` and in `Shipment`).
* The many-to-many relationship between `Order` and `Promotion` is implemented with the `OrderPromotion` junction table.
* Business rules show up as constraints: unique email and SKU, rating between 1 and 5, a fixed list of allowed statuses.
* **Deliberate redundancy:** `Order.TotalAmount` and `OrderItem.DiscountAmount` can be computed from other rows. We store them anyway, because an order's total must not change after the purchase, even if prices or promotions change later. Keeping such copies consistent is the application's job.
