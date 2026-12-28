"""The AI analyst, with Claude stubbed: the loop, the guardrails around it and the budget."""
import inspect
import json
from types import SimpleNamespace as NS

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

from clarity import ai
from tests.test_app import APP


class FakeClaude:
    def __init__(self, *replies):
        self.replies, self.messages, self.sent = list(replies), self, []

    def create(self, **kw):
        from anthropic.resources.messages import Messages
        inspect.signature(Messages.create).bind(None, **kw)
        self.sent.append(json.loads(json.dumps(kw["messages"], default=str)))
        stop, content = self.replies.pop(0)
        return NS(stop_reason=stop, content=content, usage=NS(input_tokens=10, output_tokens=5))


def query(sql, purpose="Check revenue", id="t1"):
    return "tool_use", [NS(type="thinking", thinking=""), NS(type="tool_use", id=id, input={"sql": sql, "purpose": purpose})]


def say(text):
    return "end_turn", [NS(type="text", text=text)]


REVENUE = "SELECT channel, ROUND(SUM(total_amount), 2) AS revenue FROM orders WHERE status = 'completed' GROUP BY channel"


def ask(monkeypatch, *replies, role="Executive", **secrets):
    client = FakeClaude(*replies)
    monkeypatch.setattr("clarity.ai._client", lambda key: client)
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ANTHROPIC_API_KEY"] = "test"
    for k, v in secrets.items():
        at.secrets[k] = v
    at.session_state["role"] = role
    at._page_hash = calc_hash("ai-analyst")
    at.run().chat_input[0].set_value("Why did channel revenue change?").run()
    assert not at.exception
    return at, at.session_state["chat"][0], client


def test_investigates_then_answers(monkeypatch):
    at, turn, client = ask(monkeypatch, query(REVENUE), query("SELECT COUNT(*) AS n FROM orders", id="t2"), say("**Web leads.**"))
    assert turn["answer"] == "**Web leads.**" and len(turn["steps"]) == 2
    assert [m["role"] for m in client.sent[-1]] == ["user", "assistant", "user", "assistant", "user"]
    client.replies = [say("Same picture.")]
    at.chat_input[0].set_value("And now?").run()  # a follow-up keeps the conversation
    assert not at.exception and len(at.session_state["chat"]) == 2
    assert client.sent[-1][1]["content"] == "**Web leads.**"


def test_unsafe_query_is_refused_and_reported_back(monkeypatch):
    _, turn, client = ask(monkeypatch, query("SELECT * FROM base.customers"), query(REVENUE, id="t2"), say("**Done.**"))
    assert turn["steps"][0]["df"] is None and "Refused" in turn["steps"][0]["problem"]
    assert client.sent[1][-1]["content"][0]["is_error"] is True


def test_made_up_numbers_are_withheld(monkeypatch):
    _, turn, client = ask(monkeypatch, query(REVENUE), say("Web made $987,654,321."), say("It was $987,654,321."), say("Yes, $987,654,321."))
    assert turn["answer"] is None and "987,654,321" in turn["note"]
    assert "aren't in any query result" in client.sent[-1][-1]["content"]


def test_query_limit(monkeypatch):
    many = [query("SELECT COUNT(*) AS n FROM orders", id=f"t{i}") for i in range(ai.MAX_QUERIES + 1)]
    _, turn, _ = ask(monkeypatch, *many, say("**Done.**"))
    assert len(turn["steps"]) == ai.MAX_QUERIES and turn["answer"]


def test_budget_stops_the_loop(monkeypatch):
    _, turn, client = ask(monkeypatch, query(REVENUE), query(REVENUE, id="t2"), say("x"), AI_CALL_LIMIT=2)
    assert turn["answer"] is None and "budget" in turn["note"] and len(client.sent) == 2


def test_steward_emails_never_reach_the_model(monkeypatch):
    _, _, client = ask(monkeypatch, query("SELECT * FROM customers LIMIT 5"), say("**Done.**"), role="Data steward")
    assert "example.com" not in json.dumps(client.sent)
    assert "example.com" not in ai.for_model(pd.DataFrame({"contact": ["a.b@example.com"], "email": ["c@example.com"]}))


def test_page_without_a_key():
    at = AppTest.from_file(APP, default_timeout=60)
    at._page_hash = calc_hash("ai-analyst")
    at.run()
    assert not at.exception and "API key" in at.info[0].value


def test_answer_is_shown_once_without_the_correction_chatter(monkeypatch):
    fixed = "You're right, that number was wrong. Here it is again.\n\n**Web leads.**\n\n- The rest trail.\n\n**Next step:** Look closer."
    at, turn, _ = ask(monkeypatch, query(REVENUE), say("Web made $987,654,321."), say(fixed))
    assert turn["answer"].startswith("**Web leads.**") and "- The rest trail." in turn["answer"]
    assert sum("Web leads" in m.value for m in at.markdown) == 1
    at.run()
    assert sum("Web leads" in m.value for m in at.markdown) == 1


@pytest.mark.parametrize("text", [
    "Web leads.\n\n- The rest trail.\n\n**Next step:** Look closer.",
    "Web leads.\n\n**The rest trail.**",
    "**Web leads.**\n\n**Next step:** Look closer.",
])
def test_nothing_else_is_trimmed(text):
    assert ai.drop_preamble(text) == text


def test_ideas_return_when_switching_to_a_file(monkeypatch):
    at, _, _ = ask(monkeypatch, query(REVENUE), say("**Web leads.**"))
    at.run()
    assert not [b for b in at.button if (b.key or "").startswith("idea")]
    at.session_state["chat"][0]["source"] = "Your file"  # as if the only turn so far was about the other source
    at.run()
    assert [b for b in at.button if (b.key or "").startswith("idea")] and not at.exception
