# ETL with Python (pandas): Load the DWH from the OLTP Tables

The same full reload as [08a_etl_sql.md](08a_etl_sql.md), but the transformation runs in Python:

- **Extract:** read the source tables into pandas DataFrames.
- **Transform:** build the dimensions, then swap natural keys for surrogate keys with `merge`.
- **Load:** write the DataFrames into the `dwh` tables with `to_sql`.

Use this pattern when the source is not in the same database as the warehouse (another database, an API, files). In that case, read from one connection and write to the other.

```bash
pip install pandas sqlalchemy psycopg2-binary
```

Save the code below as `etl_dwh.py` and run `python etl_dwh.py`. `DB_URL` points to the module's database from [docker-compose.yaml](docker-compose.yaml); change it if yours is elsewhere.

```python
import pandas as pd
from sqlalchemy import create_engine, text

# Source (OLTP tables) and target (schema "dwh") are in the same database here.
# Format: postgresql+psycopg2://<user>:<password>@<host>:<port>/<database>
DB_URL = "postgresql+psycopg2://train:Ankara06@localhost:5432/salesdb"
engine = create_engine(DB_URL)


def to_date_key(dates: pd.Series) -> pd.Series:
    """2026-11-15 -> 20261115; missing dates stay missing (nullable Int64)."""
    return pd.to_numeric(pd.to_datetime(dates).dt.strftime("%Y%m%d"), errors="coerce").astype("Int64")


def truncate_dwh():
    # engine.begin() commits at the end of the block.
    # With engine.connect() SQLAlchemy 2.x would ROLL BACK the TRUNCATE when the block ends.
    with engine.begin() as conn:
        conn.execute(text("""
            TRUNCATE dwh.Fact_Sales_Order_Line, dwh.Fact_Product_Review,
                     dwh.Dim_Customer, dwh.Dim_Product, dwh.Dim_Promotion, dwh.Dim_Order_Status
            RESTART IDENTITY
        """))


def load_dimensions():
    print("Loading dimensions...")

    # Dim_Date: filled once, only if it is empty
    with engine.connect() as conn:
        date_rows = conn.execute(text("SELECT COUNT(*) FROM dwh.Dim_Date")).scalar()
    if date_rows == 0:
        dates = pd.date_range(start="2020-01-01", end="2030-12-31", freq="D")
        dim_date = pd.DataFrame({
            "datekey": to_date_key(pd.Series(dates)),
            "fulldate": dates.date,
            "dayofweek": dates.day_of_week + 1,        # ISO: Monday = 1
            "dayname": dates.strftime("%A"),
            "dayofmonth": dates.day,
            "monthnumber": dates.month,
            "monthname": dates.strftime("%B"),
            "quarter": dates.quarter,
            "year": dates.year,
            "isweekend": dates.day_of_week >= 5,
        })
        dim_date.to_sql("dim_date", schema="dwh", con=engine, if_exists="append", index=False)

    # Dim_Customer
    customers = pd.read_sql(
        "SELECT customerid AS customernk, firstname, lastname, email, phone, isactive AS isactivestatus "
        "FROM customer", engine)
    customers.to_sql("dim_customer", schema="dwh", con=engine, if_exists="append", index=False)

    # Dim_Product
    products = pd.read_sql(
        "SELECT productid AS productnk, sku, name AS productname, description, category, isdiscontinued "
        "FROM product", engine)
    products.to_sql("dim_product", schema="dwh", con=engine, if_exists="append", index=False)

    # Dim_Promotion, with the "No Promotion" row first (NK = -1)
    promotions = pd.read_sql(
        "SELECT promotionid AS promotionnk, promocode, name AS promoname, discountpercentage "
        "FROM promotion", engine)
    no_promo = pd.DataFrame([{"promotionnk": -1, "promocode": "NONE",
                              "promoname": "No Promotion", "discountpercentage": 0.00}])
    pd.concat([no_promo, promotions], ignore_index=True) \
      .to_sql("dim_promotion", schema="dwh", con=engine, if_exists="append", index=False)

    # Dim_Order_Status (junk dimension): the status combinations that occur
    statuses = pd.read_sql("""
        SELECT DISTINCT o.orderstatus,
               COALESCE(p.paymentstatus, 'Pending')      AS paymentstatus,
               COALESCE(s.shipmentstatus, 'Not Shipped') AS shipmentstatus
        FROM "Order" o
        LEFT JOIN payment p  ON p.orderid = o.orderid
        LEFT JOIN shipment s ON s.orderid = o.orderid
    """, engine)
    statuses.to_sql("dim_order_status", schema="dwh", con=engine, if_exists="append", index=False)


def load_facts():
    print("Loading facts...")

    # Lookup tables: natural key -> surrogate key
    dim_customer = pd.read_sql("SELECT customersk, customernk FROM dwh.dim_customer", engine)
    dim_product = pd.read_sql("SELECT productsk, productnk FROM dwh.dim_product", engine)
    dim_promotion = pd.read_sql("SELECT promotionsk, promotionnk FROM dwh.dim_promotion", engine)
    dim_status = pd.read_sql(
        "SELECT orderstatussk, orderstatus, paymentstatus, shipmentstatus FROM dwh.dim_order_status", engine)

    # A. Sales lines.
    # Dates are cast to DATE in PostgreSQL, so the date keys match the SQL ETL (same session time zone).
    lines = pd.read_sql("""
        SELECT oi.orderid, oi.orderitemid,
               o.customerid AS customernk,
               oi.productid AS productnk,
               COALESCE(op.promotionid, -1) AS promotionnk,
               o.orderstatus,
               COALESCE(pay.paymentstatus, 'Pending')       AS paymentstatus,
               COALESCE(ship.shipmentstatus, 'Not Shipped') AS shipmentstatus,
               o.orderdate::date    AS orderdate,
               pay.paidat::date     AS paiddate,
               ship.shippedat::date AS shippeddate,
               oi.quantity, oi.unitprice, oi.discountamount
        FROM orderitem oi
        JOIN "Order" o ON o.orderid = oi.orderid
        LEFT JOIN payment pay   ON pay.orderid = o.orderid
        LEFT JOIN shipment ship ON ship.orderid = o.orderid
        LEFT JOIN orderpromotion op ON op.orderid = o.orderid
    """, engine)

    lines["orderdatekey"] = to_date_key(lines["orderdate"])
    lines["paymentdatekey"] = to_date_key(lines["paiddate"])
    lines["shipmentdatekey"] = to_date_key(lines["shippeddate"])
    lines["grossamount"] = lines["quantity"] * lines["unitprice"]
    lines["netamount"] = lines["grossamount"] - lines["discountamount"]

    fact_sales = (lines
                  .merge(dim_customer, on="customernk")
                  .merge(dim_product, on="productnk")
                  .merge(dim_promotion, on="promotionnk")
                  .merge(dim_status, on=["orderstatus", "paymentstatus", "shipmentstatus"]))
    # merge() is an inner join: a missing dimension row would silently drop fact rows.
    assert len(fact_sales) == len(lines), f"lost {len(lines) - len(fact_sales)} sales lines in the SK lookup"

    fact_sales[[
        "orderid", "orderitemid", "customersk", "productsk", "promotionsk", "orderstatussk",
        "orderdatekey", "paymentdatekey", "shipmentdatekey",
        "quantity", "unitprice", "grossamount", "discountamount", "netamount",
    ]].to_sql("fact_sales_order_line", schema="dwh", con=engine, if_exists="append", index=False)

    # B. Reviews
    reviews = pd.read_sql("""
        SELECT reviewid AS reviewnk, productid AS productnk, customerid AS customernk,
               reviewdate::date AS reviewdate, rating
        FROM productreview
    """, engine)
    reviews["reviewdatekey"] = to_date_key(reviews["reviewdate"])

    fact_reviews = reviews.merge(dim_customer, on="customernk").merge(dim_product, on="productnk")
    assert len(fact_reviews) == len(reviews), "lost reviews in the SK lookup"

    fact_reviews[["reviewnk", "productsk", "customersk", "reviewdatekey", "rating"]] \
        .to_sql("fact_product_review", schema="dwh", con=engine, if_exists="append", index=False)

    print(f"Loaded {len(fact_sales)} sales lines and {len(fact_reviews)} reviews.")


if __name__ == "__main__":
    truncate_dwh()
    load_dimensions()
    load_facts()
```

After the run, check the numbers with the reconciliation query in section 4 of [08a_etl_sql.md](08a_etl_sql.md).
