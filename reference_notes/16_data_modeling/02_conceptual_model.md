# Conceptual Data Modeling based on BRD

The conceptual model answers one question: **which business things exist and how are they related?**
It has no keys, no data types and no tables yet. Those come in the logical and physical steps.

## 1. Entities

1. **Customer** – a person who buys from the shop.
2. **Product** – an item the shop sells.
3. **Order** – a purchase placed by a customer.
4. **OrderItem** – one product line inside an order (which product, how many, at what price).
5. **Payment** – the money collected for an order.
6. **Shipment** – the delivery of an order to the customer.
7. **Promotion** – a discount campaign that can be applied to orders.
8. **ProductReview** – a rating and comment a customer writes about a product.

## 2. Relationships

* **Customer - Order:** One-to-Many (A customer can place many orders)
* **Order - OrderItem:** One-to-Many (An order can have multiple order items)
* **Product - OrderItem:** One-to-Many (A product can be in many order items)
* **Order - Payment:** One-to-One (An order has one payment)
* **Order - Shipment:** One-to-One (An order has at most one shipment; it is created once the order is paid)
* **Order - Promotion:** Many-to-Many (An order can have multiple promotions, and a promotion can be applied to many orders)
* **Product - ProductReview:** One-to-Many (A product can have many reviews)
* **Customer - ProductReview:** One-to-Many (A customer can write many reviews)

> A many-to-many relationship stays a single line between two entities at this level.
> It becomes a separate junction table (`OrderPromotion`) only in the logical model.

## 3. Visual Representation
- Following figure created using [draw.io](https://app.diagrams.net/) (source file: [conceptual_model.drawio](conceptual_model.drawio))

![](conceptual_model.drawio.png)
