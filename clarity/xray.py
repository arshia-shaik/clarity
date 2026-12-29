"""Streamlit X-ray: shows how Streamlit ran the page you are looking at. Every figure is measured, nothing is staged.

Counting always happens and costs almost nothing. The panels only appear when the sidebar switch is on.
"""
import functools
import inspect
import re
import time
from datetime import datetime

import pandas as pd
import streamlit as st

KEY = "_xray"
# The app's own records. They are too big to compare on every run, and they aren't what someone clicked.
RECORDS = {KEY, "audit", "cache", "history", "chat", "upload", "board", "board_brief", "journey"}
SWITCHES = {"xray", "w_dip"}
SIMPLE = (bool, int, float, str, type(None), list, tuple, dict)

FEATURES = {
    "fragment": "Reruns only this section when something inside it changes",
    "cache_data": "Saves the result, so the same work isn't done twice",
    "cache_resource": "Shares one object, such as a connection, between all visitors",
    "status": "Shows live progress while work is running",
    "write_stream": "Types text out gradually",
    "chat_input": "The question box",
    "chat_message": "A chat bubble",
    "file_uploader": "Accepts a file from the visitor",
    "download_button": "Hands the visitor a file",
    "altair_chart": "An interactive chart; with on_select it also works as an input",
    "segmented_control": "Pick one option from a row",
    "pills": "Pick one or several options",
    "slider": "Pick a number by dragging",
    "toggle": "An on/off switch",
    "selectbox": "Pick one option from a list",
    "number_input": "Type a number",
    "text_area": "Type longer text",
    "button": "Starts a rerun; on_click runs before the script does",
    "page_link": "A link to another page",
    "switch_page": "Moves the visitor to another page from code",
    "metric": "A headline number with its change",
    "tabs": "Several views in one place",
    "columns": "Side-by-side layout",
    "container": "Groups elements, and can be filled later",
    "empty": "A placeholder that is filled or replaced later",
    "expander": "Hides detail until it is wanted",
    "dataframe": "An interactive table",
    "graphviz_chart": "A diagram drawn from text",
    "iframe": "Shows a whole HTML page inside the app",
    "badge": "A small coloured label",
}


def _x():
    return st.session_state.setdefault(KEY, {"app": 0, "fragments": {}, "in_app_run": False, "log": [], "before": {}, "run": _new_run()})


def _new_run():
    return {"t0": time.perf_counter(), "cache": [], "missed": set(), "queries": 0, "query_ms": 0.0, "trigger": ""}


def on():
    return bool(st.session_state.get("xray"))


def _widget_values():
    out = {}
    for k in list(st.session_state.keys()):
        v = st.session_state.get(k)
        if k not in RECORDS and isinstance(v, SIMPLE):
            out[k] = repr(v) if len(repr(v)) <= 40 else repr(v)[:37] + "..."
    return out


def _trigger(x):
    """What the visitor changed since the last run, read from session state."""
    now, before = _widget_values(), x["before"]
    x["before"] = now
    # A button is True for one run only, then goes back to False by itself
    buttons = {k for k, v in now.items() if v in ("True", "False") and k not in SWITCHES}
    pressed = [f"{k} pressed" for k in now if k in buttons and now[k] == "True" and before.get(k) == "False"]
    changed = [f"{k}: {before[k]} \u2192 {v}" for k, v in now.items() if k in before and before[k] != v and k not in buttons]
    return ", ".join((pressed + changed)[:3])


def begin():
    """Call at the top of the script: a full run is starting."""
    x = _x()
    x["app"] += 1
    x["in_app_run"], x["run"] = True, _new_run()
    if on():
        fresh = not x["before"]
        x["run"]["trigger"] = _trigger(x) or ("X-ray switched on" if fresh else "page change or a button")
    else:
        x["before"] = {}


def end():
    """The page has finished, or was interrupted. From here on, a fragment that runs is running alone."""
    _x()["in_app_run"] = False


def query(ms):
    run = _x()["run"]
    run["queries"] += 1
    run["query_ms"] += ms


def cached(cache):
    """Wrap a Streamlit cache decorator to record whether each call was reused or worked out."""
    def decorate(fn):
        name = fn.__name__

        @functools.wraps(fn)
        def body(*args):  # only runs when the answer isn't in the cache
            _x()["run"]["missed"].add(name)
            return fn(*args)

        stored = cache(body)

        @functools.wraps(fn)
        def call(*args):
            run = _x()["run"]
            run["missed"].discard(name)
            t0 = time.perf_counter()
            out = stored(*args)
            run["cache"].append((name, name not in run["missed"], 1000 * (time.perf_counter() - t0)))
            return out

        call.clear = stored.clear
        return call
    return decorate


def _log(x, what, ms):
    x["log"].insert(0, {"Time": datetime.now().strftime("%H:%M:%S"), "What ran": what, "Because": x["run"]["trigger"], "Server time (ms)": round(ms)})
    del x["log"][12:]


def _plural(n, word):
    return f"{n} {word}" if n == 1 else f"{n} {word[:-1] + 'ies' if word.endswith('y') else word + 's'}"


def watch(fn):
    """Put this under @st.fragment. Shows whether the section ran with the whole app or by itself."""
    @functools.wraps(fn)
    def wrapped():
        x = _x()
        alone = not x["in_app_run"]
        if alone:
            x["run"] = _new_run()
            x["fragments"][fn.__name__] = x["fragments"].get(fn.__name__, 0) + 1
            if on():
                x["run"]["trigger"] = _trigger(x)
        slot = st.container() if on() else None
        t0 = time.perf_counter()
        fn()
        ms = 1000 * (time.perf_counter() - t0)
        if slot is None:
            return
        if alone:
            _log(x, f"Only {fn.__name__}()", ms)
            run = x["run"]
            slot.success(f"**Only this section reran**, in {ms:,.0f} ms, with {_plural(run['queries'], 'database query')}. "
                         f"The whole app is still on run {x['app']}. This section has rerun by itself {_plural(x['fragments'][fn.__name__], 'time')}."
                         + (f"  \nBecause: `{run['trigger'].replace('`', '')}`" if run["trigger"] else ""), icon=":material/bolt:")
        else:
            slot.info("**This section is a fragment.** Change something inside it: only this part will rerun, not the whole app.",
                      icon=":material/crop_free:")
    return wrapped


def features(source):
    """The Streamlit calls found in the code, with what each one does."""
    names = dict.fromkeys(re.findall(r"\b(?:st|col|box|left|right|top\[\d\]|[a-z]\d?)\.([a-z_]+)\(", source) + re.findall(r"@st\.([a-z_]+)", source))
    return [{"Streamlit feature": f"st.{n}", "What it does": FEATURES[n]} for n in FEATURES if n in names]


def _source(functions):
    try:
        return "\n\n".join(inspect.getsource(f) for f in functions)
    except (OSError, TypeError):
        return "# The source isn't available here."


def _describe(v):
    if isinstance(v, (list, tuple, dict, set)):
        return f"{type(v).__name__} with {_plural(len(v), 'item')}"
    return repr(v)[:40] if isinstance(v, SIMPLE) else type(v).__name__


def panel(slot, functions):
    """The page-level panel. `functions` are the ones that drew this page."""
    x = _x()
    run = x["run"]
    ms = 1000 * (time.perf_counter() - run["t0"])
    _log(x, "Whole app", ms)
    if not on():
        return
    reused = sum(hit for _, hit, _ in run["cache"])
    source = _source(functions)
    state = {k: v for k, v in st.session_state.to_dict().items() if k != KEY}
    with slot.container(border=True, key="card_xray"):
        st.markdown("### :primary[:material/biotech:] Streamlit X-ray")
        st.markdown(f":gray[How Streamlit drew this page. Whole-app run {x['app']} of your session. Because:] `{run['trigger'].replace('`', '')}`")
        k = st.columns(4)
        k[0].metric("Whole app ran in", f"{ms:,.0f} ms", border=True, help="Time on the server. Drawing in the browser isn't included.")
        k[1].metric("Reused from cache", f"{reused} of {len(run['cache'])}", border=True, help="Calls to cached functions in this run that didn't need any work.")
        k[2].metric("Database queries", run["queries"], border=True, help=f"They took {run['query_ms']:,.0f} ms in total.")
        k[3].metric("Session state", _plural(len(state), "value"), border=True, help="What Streamlit remembers for you between reruns.")
        log, cache, memory, used, code = st.tabs([":material/history: Runs", ":material/cached: Cache", ":material/memory: Session state",
                                                  ":material/widgets: Features", ":material/code: Python"], key="xray_tabs")
        with log:
            st.caption("Newest first. Streamlit reruns the script on every interaction. A fragment reruns only its own section, "
                       "and joins this list the next time the whole app runs.")
            st.dataframe(pd.DataFrame(x["log"]), hide_index=True, width="stretch")
        with cache:
            st.caption("The role and the data engine are part of the cache key, so one person's saved result is never shown to another role.")
            st.dataframe(pd.DataFrame([{"Cached function": f"{n}()", "Result": "Reused" if hit else "Worked out now", "Time (ms)": round(t, 1)}
                                       for n, hit, t in run["cache"]], columns=["Cached function", "Result", "Time (ms)"]), hide_index=True, width="stretch")
        with memory:
            st.caption("This belongs to your browser tab only. Refreshing the page clears it.")
            st.dataframe(pd.DataFrame([{"Key": str(k), "Value": _describe(v)} for k, v in sorted(state.items(), key=lambda i: str(i[0]))]),
                         hide_index=True, width="stretch")
        with used:
            st.caption("Found by reading this page's own code.")
            st.dataframe(pd.DataFrame(features(source)), hide_index=True, width="stretch")
        with code:
            st.caption("The Python that drew this page. There is no separate frontend code.")
            st.code(source, language="python", height=420)
