"""Chart and table formatting shared by every page. One accent colour, tooltips everywhere."""
import altair as alt
import pandas as pd
import streamlit as st

TEAL, RUST, INK, GRID = "#1f6f78", "#c2573a", "#22262e", "#e3e6e6"
MONEY_WORDS = ("revenue", "amount", "order_value", "price")


def label(col):
    return str(col).replace("_pct", " (%)").replace("_", " ").capitalize()


def is_date(df, col):
    return pd.api.types.is_datetime64_any_dtype(df[col])


def is_money(col):
    return any(w in str(col).lower() for w in MONEY_WORDS)


def _format(col):
    return "$,.0f" if is_money(col) else ",.1f" if "pct" in str(col) or "avg" in str(col) else ",.0f"


def fmt_value(value, col=""):
    if isinstance(value, pd.Timestamp):
        return f"{value:%B %Y}" if value.day == 1 else f"{value:%d %b %Y}"
    if isinstance(value, str) or value is None:
        return str(value)
    text = format(abs(float(value)), _format(col).replace("$", ""))
    return f"{'-' if value < 0 else ''}{'$' if is_money(col) else ''}{text}{'%' if 'pct' in str(col) else ''}"


def pick_axes(df):
    """(x, y) to plot, or None when the result isn't chartable. A percentage is usually the point."""
    if df is None or len(df) < 2:
        return None
    nums = [c for c in df.columns[1:] if pd.api.types.is_numeric_dtype(df[c])]
    if not nums:
        return None
    return df.columns[0], nums[-1] if "pct" in nums[-1] else nums[0]


def _style(chart, height):
    return (chart.properties(height=height)
            .configure_view(stroke=None)
            .configure_axis(labelColor=INK, titleColor=INK, gridColor=GRID, domain=False, ticks=False,
                            labelFontSize=12, labelLimit=220))


def line(df, x, y, height=300, date_format="%b"):
    # Ticks sit on real data points, thinned to at most 14
    ticks = [alt.DateTime(year=d.year, month=d.month, date=d.day) for d in df[x].iloc[::len(df) // 15 + 1]]
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format=date_format, grid=False, values=ticks)),
        y=alt.Y(f"{y}:Q", title=label(y), axis=alt.Axis(format=_format(y), tickCount=5)),
        tooltip=[alt.Tooltip(f"{x}:T", title=label(x), format="%d %b %Y"),
                 alt.Tooltip(f"{y}:Q", title=label(y), format=_format(y))])
    hover = alt.selection_point(on="pointerover", nearest=True, fields=[x], empty=False, clear="pointerout")
    points = base.mark_point(size=90, filled=True, color=TEAL).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0))).add_params(hover)
    return _style(base.mark_line(color=TEAL, strokeWidth=2) + points, height)


def bar(df, x, y, height=300, select=None):
    """Bars in the order the query returned them. `select` names a click selection."""
    horizontal = len(df) > 7 or df[x].astype(str).str.len().max() > 14
    cat = dict(title=None, sort=None)
    # Leave headroom so value labels outside the bar don't clip
    lo, hi = min(0.0, float(df[y].min())), max(0.0, float(df[y].max()))
    pad = (hi - lo) * 0.14 or 1
    num = dict(title=label(y), scale=alt.Scale(domain=[lo - pad if lo < 0 else 0, hi + pad], nice=False))
    axis = alt.Axis(format=_format(y), tickCount=5)
    if horizontal:
        enc = dict(y=alt.Y(f"{x}:N", **cat), x=alt.X(f"{y}:Q", axis=axis, **num))
    else:
        enc = dict(x=alt.X(f"{x}:N", axis=alt.Axis(labelAngle=0, grid=False), **cat), y=alt.Y(f"{y}:Q", axis=axis, **num))
    base = alt.Chart(df).encode(
        **enc, tooltip=[alt.Tooltip(f"{x}:N", title=label(x)), alt.Tooltip(f"{y}:Q", title=label(y), format=_format(y))])
    bars = base.mark_bar(cornerRadiusEnd=4, size=18 if horizontal else 44).encode(
        color=alt.condition(alt.datum[y] < 0, alt.value(RUST), alt.value(TEAL)))
    if select:
        sel = alt.selection_point(name=select, fields=[x])
        # Layered charts can't report clicks to Streamlit, so selectable bars skip the value labels
        return _style(bars.encode(opacity=alt.condition(sel, alt.value(1), alt.value(0.35))).add_params(sel), height)
    text = dict(fontSize=12, color=INK)
    pos = base.transform_filter(alt.datum[y] >= 0).mark_text(
        **text, **(dict(align="left", dx=5) if horizontal else dict(dy=-9)))
    neg = base.transform_filter(alt.datum[y] < 0).mark_text(
        **text, **(dict(align="right", dx=-5) if horizontal else dict(dy=11)))
    value = alt.Text(f"{y}:Q", format=_format(y))
    return _style(bars + pos.encode(text=value) + neg.encode(text=value), height)


def heatmap(df, row, col, value, height=300):
    mid = df[value].min() + 0.6 * (df[value].max() - df[value].min())
    base = alt.Chart(df).encode(
        x=alt.X(f"{col}:O", title=label(col), axis=alt.Axis(labelAngle=0, grid=False)),
        y=alt.Y(f"{row}:O", title=label(row), axis=alt.Axis(grid=False)),
        tooltip=[alt.Tooltip(f"{row}:O", title=label(row)), alt.Tooltip(f"{col}:O", title=label(col)),
                 alt.Tooltip(f"{value}:Q", title=label(value), format=_format(value))])
    cells = base.mark_rect(cornerRadius=3, stroke="white", strokeWidth=2).encode(
        color=alt.Color(f"{value}:Q", legend=None, scale=alt.Scale(range=["#dcebec", "#1f6f78"])))
    short = "$.3s" if is_money(value) else ".0f"
    text = base.mark_text(fontSize=11).encode(
        text=alt.Text(f"{value}:Q", format=short),
        color=alt.condition(alt.datum[value] > mid, alt.value("white"), alt.value(INK)))
    return _style(cells + text, height)


def auto_chart(df, kind=None, height=320):
    """Pick a chart from the shape of the result. Returns None when a table says it better."""
    if kind == "heatmap" and len(df.columns) == 3 and len(df) > 1:
        return heatmap(df, *df.columns, height=height)
    axes = pick_axes(df)
    if not axes:
        return None
    x, y = axes
    if is_date(df, x):
        return line(df, x, y, height)
    if df[x].duplicated().any() or len(df) > 30:
        return None
    return bar(df, x, y, height)


def table(df, height="auto"):
    """A dataframe with money, percentages and dates formatted."""
    cfg = {}
    for c in df.columns:
        if is_date(df, c):
            monthly = (df[c].dropna().dt.day == 1).all()
            cfg[c] = st.column_config.DateColumn(label(c), format="MMM YYYY" if monthly else "D MMM YYYY")
        elif pd.api.types.is_numeric_dtype(df[c]):
            f = "dollar" if is_money(c) else "%.1f%%" if "pct" in c else None
            cfg[c] = st.column_config.NumberColumn(label(c), format=f)
        else:
            cfg[c] = st.column_config.Column(label(c))
    st.dataframe(df, hide_index=True, width="stretch", height=height, column_config=cfg)
