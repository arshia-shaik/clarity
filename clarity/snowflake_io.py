"""Optional live Snowflake connection. The app works without it."""
from decimal import Decimal
import threading

# The connection is shared by every browser session. USE ROLE changes it for all of them,
# so switching role and running the query has to happen as one step.
_lock = threading.Lock()

ROLE_MAP = {
    "Executive": "CLARITY_EXEC",
    "Regional analyst (West)": "CLARITY_WEST",
    "Data steward": "CLARITY_STEWARD",
}


def configured(secrets):
    try:
        return "snowflake" in secrets
    except Exception:
        return False


def connect(cfg):
    import snowflake.connector
    from cryptography.hazmat.primitives import serialization

    key = serialization.load_pem_private_key(cfg["private_key"].encode(), password=None)
    der = key.private_bytes(encoding=serialization.Encoding.DER,
                            format=serialization.PrivateFormat.PKCS8,
                            encryption_algorithm=serialization.NoEncryption())
    return snowflake.connector.connect(
        account=cfg["account"], user=cfg["user"], private_key=der,
        warehouse=cfg.get("warehouse", "CLARITY_WH"),
        database=cfg.get("database", "CLARITY"), schema=cfg.get("schema", "ANALYTICS"),
        client_session_keep_alive=False,
        login_timeout=20, network_timeout=40,
        # The tag makes every Clarity query easy to find in Snowsight's Query History
        session_parameters={"QUERY_TAG": "clarity", "STATEMENT_TIMEOUT_IN_SECONDS": 30})


def _plain_numbers(df):
    """Snowflake returns calculated NUMBER columns as Decimal objects, which charts and the fact-check don't see as numbers."""
    for i, col in enumerate(df.columns):
        values = df.iloc[:, i].dropna()
        if len(values) and all(isinstance(v, Decimal) for v in values):
            df.isetitem(i, df.iloc[:, i].astype(float))
    return df


def run(conn, sql, role):
    with _lock:
        cur = conn.cursor()
        try:
            cur.execute(f"USE ROLE {ROLE_MAP[role]}")
            cur.execute(sql)
            df = _plain_numbers(cur.fetch_pandas_all())
            df.attrs["query_id"] = cur.sfqid
            return df
        finally:
            cur.close()


def prove(conn, role):
    """What Snowflake itself reports for a role: evidence that its policies are doing the work."""
    return run(conn, """SELECT CURRENT_ROLE() AS snowflake_role,
        (SELECT COUNT(*) FROM customers) AS customers_visible,
        (SELECT COUNT(DISTINCT region) FROM customers) AS regions_visible,
        (SELECT COUNT(*) FROM orders) AS orders_visible,
        (SELECT MIN(email) FROM customers) AS sample_email""", role)
