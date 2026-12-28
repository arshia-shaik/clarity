"""Live mode against a stand-in: takes Snowflake SQL, answers with uppercase columns, as Snowflake does."""
import tomllib

import pytest
import sqlglot
from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

import setup_snowflake
from clarity.data import _generate, build_database, run_query
from clarity.semantic import LIBRARY
from tests.test_app import APP


@pytest.fixture
def snowflake(monkeypatch):
    con = build_database()

    class Connection:
        def is_closed(self):
            return False

    def run(conn, sql, role):
        sql = sql.replace("CURRENT_ROLE()", f"'{role}'")
        df = run_query(con, sqlglot.transpile(sql, read="snowflake", write="duckdb")[0], role)
        df.columns = [c.upper() for c in df.columns]
        df.attrs["query_id"] = "01b2-test"
        return df

    monkeypatch.setattr("clarity.snowflake_io.connect", lambda cfg: Connection())
    monkeypatch.setattr("clarity.snowflake_io.run", run)

    def open_page(path=""):
        at = AppTest.from_file(APP, default_timeout=60)
        at.secrets["snowflake"] = {"account": "x"}
        at.session_state["engine"] = "Snowflake (live)"
        at._page_hash = calc_hash(path)
        return at.run()
    return open_page


def test_every_vetted_question_on_snowflake(snowflake):
    at = snowflake()
    for item in LIBRARY:
        at.session_state["history"] = []
        at.chat_input[0].set_value(item["q"]).run()
        res = at.session_state["history"][0][2]
        assert not at.exception and not res["blocked"], (item["q"], res.get("reason"))
        assert res["query_id"] == "01b2-test"


@pytest.mark.parametrize("path", ["insights", "dashboard", "compare-roles", "sql-lab"])
def test_pages_on_snowflake(snowflake, path):
    at = snowflake(path)
    assert not at.exception and not at.error


def test_live_proof(snowflake):
    at = snowflake("snowflake")
    next(b for b in at.button if "Prove" in b.label).click().run()
    assert not at.exception and not at.error and at.success


def test_outage_shows_a_message(snowflake, monkeypatch):
    def down(*_):
        raise RuntimeError("down")
    monkeypatch.setattr("clarity.snowflake_io.run", down)
    at = snowflake("dashboard")
    assert not at.exception and "Snowflake didn't respond" in at.error[0].value


def test_setup_writes_working_secrets(tmp_path, monkeypatch):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    monkeypatch.setattr(setup_snowflake, "SECRETS", tmp_path / "secrets.toml")
    monkeypatch.setattr(setup_snowflake, "READY", tmp_path / "ready.sql")
    (tmp_path / "secrets.toml").write_text('ANTHROPIC_API_KEY = "keep"\n')
    setup_snowflake.keys("MYORG-ACCT1")
    cfg = tomllib.loads((tmp_path / "secrets.toml").read_text())
    assert cfg["ANTHROPIC_API_KEY"] == "keep" and cfg["snowflake"]["account"] == "MYORG-ACCT1"
    load_pem_private_key(cfg["snowflake"]["private_key"].encode(), password=None)
    ready = (tmp_path / "ready.sql").read_text()
    assert "PASTE" not in ready.split("-- 9.")[1] and "RSA_PUBLIC_KEY = 'MII" in ready
    with pytest.raises(SystemExit):
        setup_snowflake.keys("MYORG-ACCT1")  # never overwrites working keys


def test_rows_are_plain_values():
    for df in _generate():
        kinds = {type(v).__module__ for r in setup_snowflake.rows(df.head(2000)) for v in r}
        assert kinds <= {"builtins", "datetime"}, kinds
