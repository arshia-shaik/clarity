"""The Streamlit X-ray must report what really happened, and stay out of the way when it's off."""
import pytest

from clarity import xray
from streamlit.testing.v1 import AppTest

from .test_app import APP, open_page

PATHS = ["", "your-data", "ai-analyst", "insights", "what-if", "my-board", "dashboard", "compare-roles", "sql-lab",
         "quality", "governance", "snowflake", "how-it-works"]


def shown(at):
    return any("Streamlit X-ray" in m.value for m in at.markdown)


def metrics(at):
    return {m.label: m.value for m in at.metric}


@pytest.mark.parametrize("path", PATHS)
def test_every_page_has_an_xray(path):
    at = open_page(path)
    assert not at.exception and not shown(at)
    at.toggle(key="xray").set_value(True).run()
    assert not at.exception and not at.error and shown(at)
    code = next(c.value for c in at.code if c.value.startswith(("def page_", "@")))
    assert "def page_" in code


def test_cache_and_trigger_are_real():
    at = open_page("insights")
    at.toggle(key="xray").set_value(True).run()
    at.run()
    reused, _, total = metrics(at)["Reused from cache"].partition(" of ")
    assert reused == total and int(total) >= 3  # nothing changed, so nothing is worked out again
    at.selectbox(key="role").set_value("Data steward").run()
    assert any("role: 'Executive' \u2192 'Data steward'" in m.value for m in at.markdown)
    runs = at.session_state[xray.KEY]
    assert runs["app"] == 4 and runs["log"][0]["What ran"] == "Whole app"


SCRIPT = """
import streamlit as st
from clarity import xray
if not st.session_state.get("alone"):
    xray.begin()
@xray.watch
def part():
    xray.query(5)
    st.write("drawn")
st.toggle("x", key="xray", value=True)
if st.session_state.get("alone"):
    xray.end()  # a fragment rerun starts after the full run has ended
part()
xray.end()
"""


def test_fragment_runs_are_counted_apart_from_the_app():
    at = AppTest.from_string(SCRIPT).run()
    at.run()
    assert "is a fragment" in at.info[0].value
    at.session_state["alone"] = True
    at.run()
    assert not at.exception
    assert "Only this section reran" in at.success[0].value and "1 database query" in at.success[0].value
    assert at.session_state[xray.KEY]["app"] == 2 and at.session_state[xray.KEY]["fragments"] == {"part": 1}


def test_personal_records_are_not_shown():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.toggle(key="xray").set_value(True).run()
    at.chat_input[0].set_value("orders for jane@example.com").run()
    assert not at.exception
    assert not any("jane@example.com" in str(row) for row in at.session_state[xray.KEY]["log"])
