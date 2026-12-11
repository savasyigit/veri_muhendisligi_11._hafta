# Data Modeling

One scenario from start to finish: a **Sales Data Management System**, modeled first as an operational (OLTP) database and then as a data warehouse (DWH).

## 0. Setup

[docker-compose.yaml](docker-compose.yaml) starts the two tools of this module:

| Service | Address | Login |
|---------|---------|-------|
| PostgreSQL 16 | `localhost:5432`, database `salesdb` | user `train`, password `Ankara06` |
| drawDB | <http://localhost:3000> | none |

```bash
docker compose up -d      # start both
docker compose ps         # both should be "running"
```

Port 5432 must be free. Stop any other PostgreSQL container first.

Open a SQL shell in the database:
```bash
docker exec -it dm_postgresql psql -U train -d salesdb
```

Run a SQL file from your machine:
```bash
docker exec -i dm_postgresql psql -U train -d salesdb -v ON_ERROR_STOP=1 < my_script.sql
```

With a GUI client (DBeaver, pgAdmin), create a PostgreSQL connection with the values in the table above.

Stop everything with `docker compose down`. The data stays in the volume `dm_postgres_data`; `docker compose down -v` deletes it too.

## 1. Theory
- [slides/01_data_modeling_v2.pptx](slides/01_data_modeling_v2.pptx)

## Part 1: OLTP model

| Step | File | Tool |
|------|------|------|
| 1. Business requirements | [01_brd.md](01_brd.md) | – |
| 2. Conceptual model | [02_conceptual_model.md](02_conceptual_model.md) | [draw.io](https://app.diagrams.net/) |
| 3. Logical model (keys, M:N, 3NF) | [03_logical_model.md](03_logical_model.md) | – |
| 4. Physical model + DDL | [04_physical_model.md](04_physical_model.md) | [drawDB](https://drawdb.app), PostgreSQL 16 |
| 5. Sample data | [05_fill_oltp_tables.md](05_fill_oltp_tables.md) | PostgreSQL |

## Part 2: Data warehouse (star schema)

| Step | File |
|------|------|
| 6. Dimensional (conceptual) model | [06_dwh_conceptual_model.md](06_dwh_conceptual_model.md) |
| 7. Physical model + DDL | [07_dwh_physical_model.md](07_dwh_physical_model.md) |
| 8a. ETL with SQL | [08a_etl_sql.md](08a_etl_sql.md) |
| 8b. ETL with Python (alternative to 8a) | [08b_etl_python.md](08b_etl_python.md) |
| 9. Analytic queries | [09_analytic_queries.md](09_analytic_queries.md) |

Run the SQL in the order of the file numbers. Both parts use the database `salesdb` from the setup above: the OLTP tables live in the default schema and the warehouse in schema `dwh`.
