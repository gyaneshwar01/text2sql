import os
import psycopg2
from psycopg2.extras import RealDictCursor
from contextlib import contextmanager

DB_CONFIG = {
    "host": os.getenv("DB_HOST", "localhost"),
    "port": int(os.getenv("DB_PORT", 5432)),
    "dbname": os.getenv("DB_NAME", "classicmodels"),
    "user": os.getenv("DB_USER", "postgres"),
    "password": os.getenv("DB_PASSWORD", "postgres"),
}

SCHEMA_CONTEXT = """
Database Schema (PostgreSQL, case-sensitive quoted identifiers):

TABLE: productlines
  "productLine" VARCHAR(50) PK
  "textDescription" VARCHAR(4000)

TABLE: products
  "productCode" VARCHAR(15) PK
  "productName" VARCHAR(70)
  "productLine" VARCHAR(50) FK→productlines
  "productScale" VARCHAR(10)
  "productVendor" VARCHAR(50)
  "productDescription" TEXT
  "quantityInStock" INTEGER
  "buyPrice" NUMERIC(10,2)
  "MSRP" NUMERIC(10,2)

TABLE: offices
  "officeCode" VARCHAR(10) PK
  "city" VARCHAR(50)
  "phone" VARCHAR(50)
  "addressLine1" VARCHAR(50)
  "addressLine2" VARCHAR(50)
  "state" VARCHAR(50)
  "country" VARCHAR(50)
  "postalCode" VARCHAR(15)
  "territory" VARCHAR(10)

TABLE: employees
  "employeeNumber" INTEGER PK
  "lastName" VARCHAR(50)
  "firstName" VARCHAR(50)
  "extension" VARCHAR(10)
  "email" VARCHAR(100)
  "officeCode" VARCHAR(10) FK→offices
  "reportsTo" INTEGER FK→employees (self-join)
  "jobTitle" VARCHAR(50)

TABLE: customers
  "customerNumber" INTEGER PK
  "customerName" VARCHAR(50)
  "contactLastName" VARCHAR(50)
  "contactFirstName" VARCHAR(50)
  "phone" VARCHAR(50)
  "addressLine1" VARCHAR(50)
  "addressLine2" VARCHAR(50)
  "city" VARCHAR(50)
  "state" VARCHAR(50)
  "postalCode" VARCHAR(15)
  "country" VARCHAR(50)
  "salesRepEmployeeNumber" INTEGER FK→employees
  "creditLimit" NUMERIC(10,2)

TABLE: payments
  "customerNumber" INTEGER PK (composite with checkNumber), FK→customers
  "checkNumber" VARCHAR(50) PK (composite)
  "paymentDate" DATE
  "amount" NUMERIC(10,2)

TABLE: orders
  "orderNumber" INTEGER PK
  "orderDate" DATE
  "requiredDate" DATE
  "shippedDate" DATE
  "status" VARCHAR(15)   -- values: Shipped, Resolved, Cancelled, On Hold, Disputed, In Process
  "comments" TEXT
  "customerNumber" INTEGER FK→customers

TABLE: orderdetails
  "orderNumber" INTEGER PK (composite), FK→orders
  "productCode" VARCHAR(15) PK (composite), FK→products
  "quantityOrdered" INTEGER
  "priceEach" NUMERIC(10,2)
  "orderLineNumber" SMALLINT

IMPORTANT RULES:
- All column and table names must be double-quoted exactly as shown above.
- Only SELECT queries are allowed.
- Use standard SQL JOINs — no subqueries unless necessary.
"""


@contextmanager
def get_connection():
    conn = psycopg2.connect(**DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


def execute_query(sql: str) -> list[dict]:
    """Execute a SELECT query and return rows as list of dicts."""
    with get_connection() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            return [dict(r) for r in rows]
