"""Optional live Snowflake connection. The app works without it."""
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
        client_session_keep_alive=False)


def run(conn, sql, role):
    with _lock:
        cur = conn.cursor()
        try:
            cur.execute(f"USE ROLE {ROLE_MAP[role]}")
            cur.execute(sql)
            return cur.fetch_pandas_all()
        finally:
            cur.close()
