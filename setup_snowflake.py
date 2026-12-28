"""Connects Clarity to your Snowflake account.

    python setup_snowflake.py keys MYORG-MYACCOUNT   creates a key pair, the filled-in SQL and the app's secrets
    (run snowflake/setup_ready.sql in Snowsight)
    python setup_snowflake.py load                   loads the demo data, then checks access for every role
    python setup_snowflake.py check                  runs only the checks
"""
import re
import sys
import tomllib
from pathlib import Path

from clarity import snowflake_io as sf
from clarity.data import ROLES, _generate, build_database, run_query

ROOT = Path(__file__).parent
SECRETS = ROOT / ".streamlit" / "secrets.toml"
READY = ROOT / "snowflake" / "setup_ready.sql"


def keys(account):
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import rsa

    if not re.fullmatch(r"[A-Za-z0-9_]+-[A-Za-z0-9_]+", account):
        sys.exit("The account identifier looks like MYORG-MYACCOUNT. In Snowsight: your name (bottom left) > Account > View account details.")
    existing = SECRETS.read_text(encoding="utf-8") if SECRETS.exists() else ""
    if re.search(r"^\s*\[snowflake\]", existing, re.M):
        sys.exit(f"{SECRETS} already has a [snowflake] section. Remove it first if you want new keys.")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()).decode()
    public = key.public_key().public_bytes(ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo).decode()
    section = (f'[snowflake]\naccount = "{account}"\nuser = "CLARITY_APP"\nwarehouse = "CLARITY_WH"\n'
               f'database = "CLARITY"\nschema = "ANALYTICS"\nprivate_key = """{private}"""\n')
    SECRETS.write_text((existing.rstrip() + "\n\n" if existing.strip() else "") + section, encoding="utf-8")
    template = (ROOT / "snowflake" / "setup.sql").read_text(encoding="utf-8")
    body = "".join(line for line in public.splitlines() if "KEY" not in line or "-----" not in line)
    READY.write_text(template.replace("<PASTE_PUBLIC_KEY_HERE>", body), encoding="utf-8")
    print(f"1. Saved the app's secrets to {SECRETS}\n   Keep this file private: it can log in to your Snowflake.")
    print(f"2. Next, open {READY}\n   Copy all of it into a new SQL file in Snowsight, select everything and run it.")
    print("3. Then run: python setup_snowflake.py load")


def connect():
    if not SECRETS.exists() or "snowflake" not in (cfg := tomllib.loads(SECRETS.read_text(encoding="utf-8"))):
        sys.exit("No Snowflake secrets yet. Run: python setup_snowflake.py keys MYORG-MYACCOUNT")
    return sf.connect(cfg["snowflake"])


def rows(df):
    """Plain Python values, with None for missing."""
    return [tuple(None if v is None or v != v else v for v in r) for r in df.astype(object).itertuples(index=False, name=None)]


def load(conn):
    cust, prod, orders = _generate()
    cust = cust[["customer_id", "customer_name", "email", "region", "segment", "signup_date"]]
    cur = conn.cursor()
    cur.execute("USE ROLE CLARITY_LOADER")
    for table, df in (("CUSTOMERS", cust), ("PRODUCTS", prod), ("ORDERS", orders)):
        cur.execute(f"DELETE FROM CLARITY.RAW.{table}")
        data = rows(df)
        sql = f"INSERT INTO CLARITY.RAW.{table} ({', '.join(df.columns)}) VALUES ({', '.join(['%s'] * df.shape[1])})"
        for i in range(0, len(data), 5000):
            cur.executemany(sql, data[i:i + 5000])
        print(f"   Loaded {len(data):,} rows into {table}")
    cur.execute("ALTER DYNAMIC TABLE CLARITY.RAW.ORDERS_CLEAN REFRESH")
    print("   Refreshed the clean layer")
    cur.close()


def check(conn):
    """Snowflake must give every role exactly what the demo warehouse gives it."""
    con, ok = build_database(), True
    query = """SELECT (SELECT COUNT(*) FROM customers) AS customers, (SELECT COUNT(*) FROM orders) AS orders,
        (SELECT ROUND(SUM(total_amount), 2) FROM orders WHERE status = 'completed') AS revenue,
        (SELECT MIN(email) FROM customers) AS email"""
    for role in ROLES:
        want = run_query(con, query, role).iloc[0].tolist()
        got = sf.run(conn, query, role).iloc[0].tolist()
        same = all(abs(float(a) - float(b)) < 0.01 for a, b in zip(want[:3], got[:3])) and want[3] == got[3]
        ok &= same
        print(f"   {'OK  ' if same else 'FAIL'} {role}: {int(got[0]):,} customers, {int(got[1]):,} orders, ${float(got[2]):,.0f}, {got[3]}")
        if not same:
            print(f"        expected {want}")
    return ok


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "keys" and len(sys.argv) == 3:
        keys(sys.argv[2])
    elif command in ("load", "check"):
        connection = connect()
        print("Connected to Snowflake")
        if command == "load":
            load(connection)
        print("Checking what each role can see:")
        if not check(connection):
            sys.exit("Some checks failed. Run snowflake/setup_ready.sql again, then: python setup_snowflake.py load")
        print("All good. Last step in Snowsight: REVOKE ROLE CLARITY_LOADER FROM USER CLARITY_APP;")
    else:
        print(__doc__)
