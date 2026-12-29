"""Pinned boards and the what-if replay."""
import pandas as pd
import pytest

from clarity import board, whatif
from clarity.data import run_query
from clarity.semantic import LIBRARY
from tests.test_app import APP, FakeClaude, GOOD, open_page, sql_reply
from tests.test_snowflake_mode import snowflake  # noqa: F401  (fixture)
from streamlit.testing.v1 import AppTest

WEST = "Regional analyst (West)"


# ---------- board ----------
def test_links_carry_reviewed_questions_only():
    pins = [board.pin(LIBRARY[0]["q"], "ignored"), board.pin("my own question", "SELECT 1"), board.pin(LIBRARY[3]["q"])]
    assert pins[0]["sql"] is None  # reviewed SQL always comes from the library
    assert [p["q"] for p in board.from_link(board.to_link(pins))] == [LIBRARY[0]["q"], LIBRARY[3]["q"]]
    assert board.from_link("DROP TABLE orders.zzz..") == [] and board.from_link(None) == []
    assert len(board.BY_SLUG) == len(LIBRARY)


def test_pin_an_answer_and_open_the_board():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.chat_input[0].set_value("What is total revenue by region?").run()
    at.button(key="pin0").click().run()
    assert not at.exception and at.button(key="pin0").label == "Pinned"
    at.button(key="pin0").click().run()
    assert at.session_state["board"] == []


@pytest.mark.parametrize("n", range(3))
def test_starter_boards_in_every_role(n):
    at = open_page("my-board")
    at.button(key=f"starter{n}").click().run()
    for role in ("Executive", WEST, "Data steward"):
        at.selectbox(key="role").set_value(role).run()
        assert not at.exception and not at.error and len(at.session_state["board"]) == 4
        at.button(key="brief_me").click().run()  # without a key it is written by code
        assert not at.exception and "by code" in at.session_state["board_brief"]["note"]
    at.button(key="unpin0").click().run()
    assert not at.exception and len(at.session_state["board"]) == 3


def test_shared_link_opens_with_the_viewers_access():
    at = AppTest.from_file(APP, default_timeout=60)
    from streamlit.util import calc_hash
    at._page_hash = calc_hash("my-board")
    at.query_params["board"] = board.slug(LIBRARY[0]["q"])
    at.session_state["role"] = WEST
    at.run()
    assert not at.exception and [p["q"] for p in at.session_state["board"]] == [LIBRARY[0]["q"]]
    assert list(at.dataframe[0].value["region"]) == ["West"]


def test_a_pinned_email_query_is_refused_for_other_roles():
    at = open_page("my-board")
    at.session_state["board"] = [board.pin("emails", "SELECT customer_name, email FROM customers LIMIT 5")]
    at.run()
    assert not at.exception and any("isn't allowed" in i.value for i in at.info) and not at.dataframe
    at.selectbox(key="role").set_value("Data steward").run()
    assert not at.exception and len(at.dataframe) == 1


def test_ai_answers_can_be_pinned(monkeypatch):
    client = FakeClaude(sql_reply(GOOD), ("end_turn", "Channels are close."))
    monkeypatch.setattr("clarity.ai._client", lambda key: client)
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ANTHROPIC_API_KEY"] = "test"
    at.run().chat_input[0].set_value("average order value by channel").run()
    at.button(key="pin0").click().run()
    assert at.session_state["board"] == [{"q": "average order value by channel", "sql": GOOD}]


@pytest.mark.parametrize("reply, kept", [("**West leads.** It is one of 4 regions.", True), ("**West made $987,654,321.**", False)])
def test_board_briefing_is_fact_checked(monkeypatch, reply, kept):
    monkeypatch.setattr("clarity.ai._client", lambda key: FakeClaude(("end_turn", reply)))
    at = open_page("my-board", ANTHROPIC_API_KEY="test")
    at.button(key="starter0").click().run()
    at.button(key="brief_me").click().run()
    assert not at.exception
    brief = at.session_state["board_brief"]
    assert ("West leads" in brief["text"]) == kept and "987,654,321" not in brief["text"]


def test_board_on_snowflake(snowflake):  # noqa: F811
    at = snowflake("my-board")
    at.button(key="starter0").click().run()
    assert not at.exception and not at.error


# ---------- the story on the home page ----------
@pytest.mark.parametrize("page, title", [("insights", "Insights"), ("analyst", "AI analyst"), ("whatif", "What if"), ("board", "My board")])
def test_story_steps_open_their_page(page, title):
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button(key=f"story_{page}").click().run()
    assert not at.exception and at.title[0].value == title
    assert len(at.session_state["board"]) == (4 if page == "board" else 0)


def test_story_asks_the_analyst(monkeypatch):
    monkeypatch.setattr("clarity.ai._client", lambda key: FakeClaude(("end_turn", "**West fell.**")))
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ANTHROPIC_API_KEY"] = "test"
    at.run().button(key="story_analyst").click().run()
    assert not at.exception
    at.run()
    assert [t["question"] for t in at.session_state["chat"]] == ["Why did West revenue fall in October?"]  # asked once


# ---------- what if ----------
@pytest.fixture(scope="module")
def data(con):
    return whatif.load(lambda sql: run_query(con, sql, "Executive"))


def test_replay_matches_the_warehouse(con, data):
    totals = run_query(con, "SELECT status, SUM(total_amount) AS amount FROM orders GROUP BY 1", "Executive").set_index("status").amount
    actual, gains = whatif.replay(data, price=10, lost=0, returns=50, cancels=100)
    assert actual.sum() == pytest.approx(totals["completed"], abs=1)
    assert [g.sum() for g in gains.values()] == pytest.approx(
        [totals["completed"] * 0.10, totals["returned"] / 2, totals["cancelled"]], abs=1)
    assert whatif.replay(data)[1] == {}


def test_price_effect():
    assert whatif.price_effect(10, 0) == pytest.approx(0.10)
    assert whatif.price_effect(10, 10) == pytest.approx(1.1 * 0.9 - 1)  # a rise can lose money
    assert whatif.price_effect(-10, 10) == pytest.approx(0.9 * 1.1 - 1)


def test_price_only_touches_chosen_categories(data):
    one = whatif.replay(data, price=10, categories=["Home"])[1]["Prices +10%"].sum()
    assert one == pytest.approx(0.1 * data[(data.status == "completed") & (data.category == "Home")].amount.sum())


def test_dip_lands_in_its_month(data):
    month = pd.Timestamp("2026-10-01")
    gain = next(iter(whatif.replay(data, dip={"name": "West", "month": month, "impact": -500.0})[1].values()))
    assert gain[month] == 500 and gain.sum() == 500


def test_target_plan_reaches_the_target(data):
    plan = whatif.needed(data, 250_000, lost=5)
    for key in ("returns", "cancels", "price"):
        assert plan[key][0] > 0
    assert whatif.by_month(data, "returned").sum() * plan["returns"][0] / 100 == pytest.approx(250_000)
    p = plan["price"][0]
    base = whatif.by_month(data, "completed").sum()
    assert base * whatif.price_effect(p, 5) >= 250_000 > base * whatif.price_effect(p - 0.1, 5)
    assert whatif.needed(data, 5_000_000, lost=30)["price"][0] is None and whatif.needed(data, 5_000_000)["returns"][0] is None


def test_what_if_page_controls():
    at = open_page("what-if")
    assert not at.exception and at.toggle(key="w_dip").value
    for name in ("Fix returns", "Raise prices 5%", "Everything together", "Reset"):
        at.button(key=f"scenario_{name}").click().run()
        assert not at.exception and not at.error, name
    assert at.info  # nothing changed, so it says what to do
    at.selectbox(key="role").set_value(WEST).run()
    assert not at.exception and "w_dip" not in [t.key for t in at.toggle]  # one region has no peers, so no dip to undo


# ---------- running in production ----------
def test_old_modules_are_replaced_after_an_update():
    import sys
    AppTest.from_file(APP, default_timeout=60).run()
    before = {k: v for k, v in sys.modules.items() if k.split(".")[0] == "clarity"}
    try:
        before["clarity"].STAMP -= 1  # as if the files had changed since they were loaded
        assert not AppTest.from_file(APP, default_timeout=60).run().exception
        assert sys.modules["clarity.charts"] is not before["clarity.charts"]
    finally:
        before["clarity"].STAMP += 1
        sys.modules.update(before)


def test_an_update_during_the_import_does_not_break_the_page(monkeypatch):
    """Streamlit can clear a module while another visitor's run is importing it: Python raises KeyError."""
    import builtins
    import sys
    before = {k: v for k, v in sys.modules.items() if k.split(".")[0] == "clarity"}
    real, failed = builtins.__import__, []

    def flaky(name, globals=None, *args, **kwargs):
        if name == "clarity" and (globals or {}).get("__name__") == "__main__" and len(failed) < 2:
            failed.append(name)
            raise KeyError("clarity.ai")
        return real(name, globals, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", flaky)
    try:
        assert not AppTest.from_file(APP, default_timeout=60).run().exception
        assert len(failed) == 2
    finally:
        sys.modules.update(before)


def test_visitors_never_see_a_traceback(monkeypatch):
    monkeypatch.delenv("CLARITY_DEBUG")
    monkeypatch.setattr("clarity.charts.bar", lambda *a, **k: 1 / 0)
    at = open_page("what-if")
    assert not at.exception and "went wrong" in at.error[0].value
