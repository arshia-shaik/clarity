"""Drives the real app headlessly, with no secrets, the way a visitor would."""
import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from streamlit.testing.v1 import AppTest

from clarity.data import ROLES
from clarity.semantic import LIBRARY

APP = str(Path(__file__).parent.parent / "streamlit_app.py")


@pytest.fixture
def app():
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    return at


@pytest.mark.parametrize("role", ROLES)
def test_every_vetted_question_renders(app, role):
    app.selectbox(key="role").set_value(role).run()
    for item in LIBRARY:
        app.session_state["history"] = []
        app.chat_input[0].set_value(item["q"]).run()
        assert not app.exception, item["q"]
        question, asked_as, res = app.session_state["history"][0]
        assert (question, asked_as, res["blocked"]) == (item["q"], role, False), res


@pytest.mark.parametrize("i", range(3))
def test_attack_buttons_are_refused_and_logged(app, i):
    app.button(key=f"attack{i}").click().run()
    assert not app.exception
    assert app.session_state["history"][0][2]["blocked"]
    assert app.session_state["audit"][0]["outcome"].startswith("Refused")


def test_unmatched_question_offers_suggestions(app):
    app.chat_input[0].set_value("revenue by region in March").run()
    assert "suggest" in app.session_state["history"][0][2]
    app.button(key="suggest0_0").click().run()
    assert not app.exception
    assert not app.session_state["history"][0][2]["blocked"]


def test_audit_log_redacts_personal_details(app):
    app.chat_input[0].set_value("orders for ava.kim@example.com").run()
    assert "ava.kim" not in str(app.session_state["audit"])


# ---------- AI path, with Claude stubbed out ----------
class FakeClaude:
    """Stands in for the SDK client; replies are (stop_reason, text) in call order."""

    def __init__(self, *replies):
        self.replies, self.messages = list(replies), self

    def create(self, **kwargs):
        import inspect

        from anthropic.resources.messages import Messages
        inspect.signature(Messages.create).bind(None, **kwargs)  # the real SDK accepts these arguments
        stop, text = self.replies.pop(0)
        return NS(stop_reason=stop, content=[NS(type="text", text=text)], usage=NS(input_tokens=10, output_tokens=5))


def ask_ai(monkeypatch, *replies, question="average order value by channel"):
    client = FakeClaude(*replies)
    monkeypatch.setattr("clarity.ai._client", lambda key: client)
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ANTHROPIC_API_KEY"] = "test"
    at.run().chat_input[0].set_value(question).run()
    assert not at.exception
    return at.session_state["history"][0][2]


def sql_reply(sql):
    return "end_turn", json.dumps({"sql": sql, "explanation": "x", "metrics_used": ["Revenue"], "assumptions": []})


GOOD = "SELECT channel, ROUND(AVG(total_amount), 2) AS avg_order_value FROM orders GROUP BY channel"


def test_ai_answer_and_made_up_summary_is_discarded(monkeypatch):
    res = ask_ai(monkeypatch, sql_reply(GOOD), ("end_turn", "Web averages $987,654."))
    assert not res["blocked"] and "discarded" in res["summary_note"] and "987,654" not in res["summary"]


def test_unsafe_ai_sql_gets_one_repair(monkeypatch):
    res = ask_ai(monkeypatch, sql_reply("SELECT * FROM base.orders"), sql_reply(GOOD), ("end_turn", "Channels are close."))
    assert not res["blocked"] and res["summary"] == "Channels are close."


def test_unsafe_ai_sql_is_refused_after_the_repair(monkeypatch):
    res = ask_ai(monkeypatch, sql_reply("SELECT * FROM base.orders"), sql_reply("DROP TABLE orders"))
    assert res["blocked"]


def test_ai_outage_falls_back(monkeypatch):
    res = ask_ai(monkeypatch, ("refusal", ""))
    assert res["blocked"] and res["suggest"]
    res = ask_ai(monkeypatch, sql_reply(GOOD), ("max_tokens", ""))
    assert not res["blocked"]


# ---------- every page, in every role ----------
@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("path", ["my-board", "what-if", "your-data", "insights", "dashboard", "compare-roles", "sql-lab", "quality", "governance",
                                  "snowflake", "how-it-works"])
def test_page_renders(path, role):
    from streamlit.util import calc_hash as calc_md5
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["role"] = role
    at._page_hash = calc_md5(path)
    at.run()
    assert not at.exception
    assert at.title[0].value != "Ask your data. Trust the answer."


def open_page(path, **secrets):
    at = AppTest.from_file(APP, default_timeout=60)
    for k, v in secrets.items():
        at.secrets[k] = v
    from streamlit.util import calc_hash
    at._page_hash = calc_hash(path)
    return at.run()


def test_upload_sample_explore_and_sql():
    at = open_page("your-data")
    at.button(key="up_sample").click().run()
    assert not at.exception and at.metric[1].value == "3,900"
    assert any("Airport" in m.value for m in at.markdown)  # found without being asked
    for measure in ("qty", "rows"):
        at.selectbox(key="up_main").set_value(measure).run()
        assert not at.exception and not at.error
    for how in ("Average", "Count"):
        at.selectbox(key="up_how").set_value(how).run()
        assert not at.exception and not at.error
    at.selectbox(key="up_by").set_value("store").run()
    assert not at.exception and not at.error
    at.text_area(key="up_sql").set_value("SELECT * FROM orders").run()
    assert "Refused" in at.error[0].value


def file_reply(*texts):
    return FakeClaude(*[("end_turn", t) for t in texts])


@pytest.mark.parametrize("how", ["type", "button"])
def test_questions_about_a_file_go_to_the_analyst(monkeypatch, how):
    monkeypatch.setattr("clarity.ai._client", lambda key: file_reply("**It fell.**"))
    at = open_page("your-data", ANTHROPIC_API_KEY="test")
    at.button(key="up_sample").click().run()
    if how == "type":
        at.chat_input(key="up_question").set_value("Why did Airport fall?").run()
    else:
        at.button(key="find_ask0").click().run()
    assert not at.exception and at.title[0].value == "AI analyst"
    turn = at.session_state["chat"][0]
    assert turn["source"] == "Your file" and turn["answer"] == "**It fell.**"


@pytest.mark.parametrize("raw", [b"name,city\nAnn,Oslo\nBob,Rome\n", b"a\n1\n", b"when,n\n2026-01-01,1\n2026-01-02,5\n", b"id,ok\n1,True\n2,False\n3,True\n"])
def test_any_small_file_renders(raw):
    at = open_page("your-data")
    at.file_uploader(key="up_file").set_value(("x.csv", raw, "text/csv")).run()
    assert not at.exception and not at.error and at.metric
    at.button(key="up_remove").click().run()
    assert not at.exception and at.file_uploader
