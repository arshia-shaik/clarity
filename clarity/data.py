"""Synthetic retail warehouse in DuckDB, with one governed schema per role.

Base tables live in schema `base` and are never queried directly by the app.
Each role gets its own schema of views (customers, products, orders) that apply
masking and row-level filters, the same way Snowflake masking and row access
policies would.
"""
import threading
from datetime import date, timedelta

import duckdb
import numpy as np
import pandas as pd

SEED = 42
QUERY_TIMEOUT = 5  # seconds
START = date(2026, 1, 1)
END = date(2026, 12, 27)

REGIONS = ["West", "East", "Central", "South"]
SEGMENTS = ["Consumer", "SMB", "Enterprise"]
CHANNELS = ["Web", "Mobile", "Partner"]
CATEGORIES = {
    "Electronics": ["Noise-cancelling headphones", "4K monitor", "Wireless keyboard", "USB-C dock", "Smart speaker", "Webcam", "Portable SSD", "Fitness tracker"],
    "Home": ["Espresso maker", "Air purifier", "Robot vacuum", "Blender", "Desk lamp", "Throw blanket", "Cookware set", "Kettle"],
    "Outdoors": ["Hiking backpack", "Camping tent", "Trail shoes", "Water filter", "Headlamp", "Sleeping bag", "Trekking poles", "Cooler"],
    "Apparel": ["Rain jacket", "Merino sweater", "Running tights", "Baseball cap", "Denim jacket", "Fleece vest", "Socks 6-pack", "Chinos"],
    "Office": ["Standing desk", "Ergonomic chair", "Notebook set", "Monitor arm", "Desk organiser", "Whiteboard", "Label printer", "Paper shredder"],
}
FIRST = ["Ava", "Liam", "Noah", "Emma", "Mia", "Ethan", "Zoe", "Arjun", "Priya", "Lucas", "Sofia", "Kai", "Maya", "Omar", "Lena", "Ravi", "Chloe", "Diego", "Hana", "Yusuf"]
LAST = ["Patel", "Garcia", "Kim", "Nguyen", "Smith", "Chen", "Lopez", "Shah", "Brown", "Singh", "Rossi", "Khan", "Martin", "Ito", "Silva", "Cohen"]

ROLES = {
    "Executive": {"schema": "exec", "pii": False, "region": None,
                  "desc": "All regions. Customer emails masked."},
    "Regional analyst (West)": {"schema": "west", "pii": False, "region": "West",
                                "desc": "West region only (row-level filter). Emails masked."},
    "Data steward": {"schema": "steward", "pii": True, "region": None,
                     "desc": "All regions. Can see customer emails (PII)."},
}


def _generate():
    rng = np.random.default_rng(SEED)

    # Customers
    n_c = 2000
    cust = pd.DataFrame({
        "customer_id": np.arange(1, n_c + 1),
        "customer_name": [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n_c)],
        "region": rng.choice(REGIONS, n_c, p=[0.32, 0.28, 0.2, 0.2]),
        "segment": rng.choice(SEGMENTS, n_c, p=[0.6, 0.3, 0.1]),
        "signup_date": [START - timedelta(days=int(d)) + timedelta(days=int(rng.integers(0, 720)))
                        for d in rng.integers(300, 700, n_c)],
    })
    cust["email"] = [f"{n.split()[0].lower()}.{n.split()[1].lower()}{i}@example.com"
                     for i, n in zip(cust.customer_id, cust.customer_name)]
    # Data quality issue: a few customers with no region
    cust.loc[rng.choice(n_c, 9, replace=False), "region"] = None

    # Products
    rows, pid = [], 1
    for cat, names in CATEGORIES.items():
        for name in names:
            for tier, mult in (("Standard", 1.0), ("Pro", 1.8), ("Lite", 0.6)):
                base = {"Electronics": 140, "Home": 90, "Outdoors": 85, "Apparel": 55, "Office": 120}[cat]
                rows.append({"product_id": pid, "product_name": f"{name} {tier}", "category": cat,
                             "unit_price": round(float(base * mult * rng.uniform(0.7, 1.4)), 2)})
                pid += 1
    prod = pd.DataFrame(rows)

    # Orders with seasonality and a West-region dip in October (the "story" in the data)
    days = pd.date_range(START, END, freq="D")
    orders, oid = [], 1
    cust_region = dict(zip(cust.customer_id, cust.region))
    prod_ids, prod_prices = prod.product_id.tolist(), prod.unit_price.tolist()
    for d in days:
        season = 1.0 + 0.45 * (d.month in (11, 12)) + 0.15 * (d.month in (6, 7)) + 0.1 * (d.day_of_week >= 5)
        n = int(rng.poisson(80 * season))
        cids = rng.integers(1, n_c + 1, n)
        for cid in cids:
            if d.month == 10 and cust_region.get(int(cid)) == "West" and rng.random() < 0.45:
                continue
            p = int(rng.integers(0, len(prod_ids)))
            qty = int(rng.choice([1, 1, 1, 2, 2, 3]))
            status = rng.choice(["completed", "returned", "cancelled"], p=[0.86, 0.07, 0.07])
            orders.append((oid, int(cid), prod_ids[p], d.date(), qty,
                           round(float(prod_prices[p] * qty), 2), status, str(rng.choice(CHANNELS, p=[0.55, 0.35, 0.10]))))
            oid += 1
    ords = pd.DataFrame(orders, columns=["order_id", "customer_id", "product_id", "order_date",
                                         "quantity", "total_amount", "status", "channel"])
    # Data quality issue: a handful of duplicated order rows (a re-sent export)
    ords = pd.concat([ords, ords.sample(6, random_state=SEED)], ignore_index=True)
    return cust, prod, ords


def harden(con):
    con.execute("SET memory_limit = '512MB'")
    con.execute("SET temp_directory = ''")
    con.execute("SET enable_external_access = false")


def run_timed(cur, sql):
    """Run on this cursor, then close it. A query past the time limit is interrupted."""
    timer = threading.Timer(QUERY_TIMEOUT, cur.interrupt)
    timer.start()
    try:
        return cur.execute(sql).fetchdf()
    finally:
        timer.cancel()
        cur.close()


def build_database():
    cust, prod, ords = _generate()
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA base")
    for name, df in (("customers", cust), ("products", prod), ("orders", ords)):
        con.register("tmp_df", df)
        con.execute(f"CREATE TABLE base.{name} AS SELECT * FROM tmp_df")
        con.unregister("tmp_df")

    # Clean layer: duplicates removed once, here, so every role inherits it
    con.execute("""CREATE VIEW base.orders_clean AS
        SELECT * FROM base.orders QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY order_id) = 1""")

    for role, cfg in ROLES.items():
        s = cfg["schema"]
        con.execute(f"CREATE SCHEMA {s}")
        email = "email" if cfg["pii"] else "REGEXP_REPLACE(email, '^[^@]+', '****') AS email"
        where_c = f"WHERE region = '{cfg['region']}'" if cfg["region"] else ""
        con.execute(f"""CREATE VIEW {s}.customers AS
            SELECT customer_id, customer_name, {email}, region, segment, signup_date
            FROM base.customers {where_c}""")
        con.execute(f"CREATE VIEW {s}.products AS SELECT * FROM base.products")
        if cfg["region"]:
            con.execute(f"""CREATE VIEW {s}.orders AS
                SELECT o.* FROM base.orders_clean o
                JOIN base.customers c ON c.customer_id = o.customer_id
                WHERE c.region = '{cfg['region']}'""")
        else:
            con.execute(f"CREATE VIEW {s}.orders AS SELECT * FROM base.orders_clean")
    # Defence in depth: the engine itself can't read files or the network
    harden(con)
    return con


def run_query(con, sql, role):
    """Run SQL as a role: a fresh cursor whose default schema is that role's governed views."""
    cur = con.cursor()
    cur.execute(f"SET schema = '{ROLES[role]['schema']}'")
    return run_timed(cur, sql)


def quality_report(con):
    q = lambda s: con.execute(s).fetchone()[0]
    max_date = q("SELECT MAX(order_date) FROM base.orders")
    checks = [
        ("Duplicate order rows", q("SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM base.orders"),
         "Removed once in the clean layer, so no answer double-counts them."),
        ("Customers with no region", q("SELECT COUNT(*) FROM base.customers WHERE region IS NULL"),
         "Their orders are excluded from region breakdowns; answers say so."),
        ("Orders with an unknown product", q("SELECT COUNT(*) FROM base.orders o LEFT JOIN base.products p USING (product_id) WHERE p.product_id IS NULL"),
         "Referential integrity between orders and products."),
        ("Negative or zero amounts", q("SELECT COUNT(*) FROM base.orders WHERE total_amount <= 0"),
         "Range check on money."),
        ("Unknown order status", q("SELECT COUNT(*) FROM base.orders WHERE status NOT IN ('completed','returned','cancelled')"),
         "Accepted-values check."),
    ]
    totals = {
        "orders": q("SELECT COUNT(*) FROM base.orders_clean"),
        "customers": q("SELECT COUNT(*) FROM base.customers"),
        "products": q("SELECT COUNT(*) FROM base.products"),
        "latest_date": max_date,
        "null_region_orders": q("""SELECT COUNT(*) FROM base.orders_clean o JOIN base.customers c USING (customer_id)
                                   WHERE c.region IS NULL"""),
    }
    return checks, totals
