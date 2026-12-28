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


@pytest.mark.parametrize("path", ["insights", "dashboard", "compare-roles", "sql-lab", "what-if"])
def test_pages_on_snowflake(snowflake, path):
    at = snowflake(path)
    assert not at.exception and not at.error


def test_live_proof(snowflake):
    at = snowflake("snowflake")
    at.button(key="journey_go").click().run()
    assert not at.exception and not at.error and at.success
    people = at.session_state["journey"]["people"]
    assert len(people["Executive"]["regions"]) == 4 and list(people["Regional analyst (West)"]["regions"]) == ["West"]
    assert people["Executive"]["email"].startswith("****") and not people["Data steward"]["email"].startswith("*")
    assert people["Executive"]["query_id"] == "01b2-test"
    at.run()  # stays on screen
    assert at.success and not at.exception


def test_live_proof_outage(snowflake, monkeypatch):
    def down(*_):
        raise RuntimeError("down")
    monkeypatch.setattr("clarity.snowflake_io.run", down)
    at = snowflake("snowflake")
    at.button(key="journey_go").click().run()
    assert not at.exception and "didn't respond" in at.error[0].value and not at.success


def test_switch_to_snowflake_opens_ask(snowflake):
    at = snowflake("snowflake")
    at.radio(key="engine").set_value("Demo warehouse (DuckDB)").run()
    at.button(key="go_live").click().run()
    assert not at.exception and at.session_state["engine"] == "Snowflake (live)"
    assert at.title[0].value == "Ask your data. Trust the answer."


def test_live_proof_without_snowflake():
    at = AppTest.from_file(APP, default_timeout=60)
    at._page_hash = calc_hash("snowflake")
    at.run().button(key="journey_go").click().run()
    assert not at.exception and at.success and at.session_state["journey"]["people"]["Executive"]["query_id"] is None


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


def test_decimals_from_snowflake_are_numbers_for_the_fact_check():
    from decimal import Decimal
    from types import SimpleNamespace

    import pandas as pd

    from clarity import guard, snowflake_io
    raw = pd.DataFrame({"REV_PCT": [Decimal("-40.8"), None], "AOV": [Decimal("198.15"), Decimal("209.01")],
                        "REGION": ["West", None], "MIXED": [Decimal("1"), "x"]})
    cur = SimpleNamespace(execute=lambda sql: None, fetch_pandas_all=lambda: raw, sfqid="q1", close=lambda: None)
    df = snowflake_io.run(SimpleNamespace(cursor=lambda: cur), "SELECT 1", "Executive")
    assert list(df.select_dtypes("number")) == ["REV_PCT", "AOV"] and df.attrs["query_id"] == "q1"
    assert guard.grounding_check("Changed by -40.8%, from $198.15.", df)[0]
    assert not guard.grounding_check("Changed by -55.5%.", df)[0]
