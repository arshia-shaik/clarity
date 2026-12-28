"""Chart and table formatting shared by every page. One accent colour, tooltips everywhere."""
import altair as alt
import pandas as pd
import streamlit as st

from .style import is_dark

MONEY_WORDS = ("revenue", "amount", "order_value", "price")


def colors():
    """(accent, negative, text ink, grid, muted, card surface, heatmap low end) for the visitor's theme."""
    if is_dark():
        return "#4fb3bf", "#e58467", "#e6eff0", "#263a3e", "#8fa3a7", "#152427", "#1b3539"
    return "#1f6f78", "#c2573a", "#17252a", "#e4eaea", "#7d8f93", "#ffffff", "#dcebec"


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
    _, _, ink, grid, *_ = colors()
    return (chart.properties(height=height, background="transparent")
            .configure_view(stroke=None)
            .configure_legend(labelColor=ink, orient="top", title=None, labelFontSize=12)
            .configure_axis(labelColor=ink, titleColor=ink, gridColor=grid, domain=False, ticks=False,
                            labelFontSize=12, labelLimit=220))


def line(df, x, y, height=300, date_format="%b", previous=None, names=("This period", "Previous period")):
    """A trend with a soft fill. `previous` is a column to draw as a dashed comparison line, and `names` labels both."""
    teal, _, _, _, muted, surface, _ = colors()
    # Ticks sit on real data points, thinned to at most 14
    ticks = [alt.DateTime(year=d.year, month=d.month, date=d.day) for d in df[x].iloc[::len(df) // 15 + 1]]
    base = alt.Chart(df).encode(
        x=alt.X(f"{x}:T", title=None, axis=alt.Axis(format=date_format, grid=False, values=ticks)),
        y=alt.Y(f"{y}:Q", title=label(y), axis=alt.Axis(format=_format(y), tickCount=5)),
        tooltip=[alt.Tooltip(f"{x}:T", title=label(x), format="%d %b %Y"),
                 alt.Tooltip(f"{y}:Q", title=label(y), format=_format(y))])
    hover = alt.selection_point(on="pointerover", nearest=True, fields=[x], empty=False, clear="pointerout")
    points = base.mark_point(size=90, filled=True, color=teal, stroke=surface, strokeWidth=2).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0))).add_params(hover)
    fill = base.mark_area(color=alt.Gradient(gradient="linear", x1=0, x2=0, y1=0, y2=1, stops=[
        alt.GradientStop(color=teal, offset=0), alt.GradientStop(color="transparent", offset=1)]), opacity=0.22)
    if not previous:
        return _style(fill + base.mark_line(color=teal, strokeWidth=2.5) + points, height)
    names = list(names)
    scale = alt.Scale(domain=names, range=[teal, muted])
    tip = [alt.Tooltip(f"{x}:T", title=label(x), format="%d %b %Y"),
           alt.Tooltip(f"{y}:Q", title=names[0], format=_format(y)),
           alt.Tooltip(f"{previous}:Q", title=names[1], format=_format(y))]
    now = base.transform_calculate(series=f"'{names[0]}'").mark_line(strokeWidth=2.5).encode(
        color=alt.Color("series:N", scale=scale, title=None))
    old = base.transform_calculate(series=f"'{names[1]}'").mark_line(strokeWidth=2, strokeDash=[5, 4]).encode(
        y=alt.Y(f"{previous}:Q", title=label(y)), color=alt.Color("series:N", scale=scale, title=None))
    return _style(fill + old + now + points.encode(tooltip=tip), height)


def calendar(df, day, value, height=230):
    """A year at a glance: weeks across, weekdays down."""
    teal, _, _, _, _, surface, low = colors()
    d = df[[day, value]].copy()
    d["weekday"] = d[day].dt.day_name().str[:3]
    d["week"] = d[day] - pd.to_timedelta(d[day].dt.day_of_week, unit="D")
    chart = alt.Chart(d).mark_rect(cornerRadius=3, stroke=surface, strokeWidth=2).encode(
        x=alt.X("yearmonthdate(week):O", title=None, axis=alt.Axis(
            format="%b", labelAngle=0, grid=False, labelOverlap=False,
            labelExpr="date(datum.value) <= 7 ? timeFormat(datum.value, '%b') : ''")),
        y=alt.Y("weekday:N", title=None, sort=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], axis=alt.Axis(grid=False)),
        color=alt.Color(f"{value}:Q", legend=None, scale=alt.Scale(range=[low, teal])),
        tooltip=[alt.Tooltip(f"{day}:T", title="Day", format="%a %d %b %Y"),
                 alt.Tooltip(f"{value}:Q", title=label(value), format=_format(value))])
    return _style(chart, height)


def bar(df, x, y, height=300, select=None):
    """Bars in the order the query returned them. `select` names a click selection."""
    teal, rust, ink, *_ = colors()
    horizontal = len(df) > 7 or df[x].astype(str).str.len().max() > 14
    cat = dict(title=None, sort=None)
    # Leave headroom so value labels outside the bar don't clip
    lo, hi = min(0.0, float(df[y].min())), max(0.0, float(df[y].max()))
    pad = (hi - lo) * (0.32 if horizontal else 0.14) or 1
    num = dict(title=label(y), scale=alt.Scale(domain=[lo - pad if lo < 0 else 0, hi + pad], nice=False))
    axis = alt.Axis(format=_format(y), tickCount=5)
    if horizontal:
        enc = dict(y=alt.Y(f"{x}:N", **cat), x=alt.X(f"{y}:Q", axis=axis, **num))
    else:
        enc = dict(x=alt.X(f"{x}:N", axis=alt.Axis(labelAngle=0, grid=False), **cat), y=alt.Y(f"{y}:Q", axis=axis, **num))
    base = alt.Chart(df).encode(
        **enc, tooltip=[alt.Tooltip(f"{x}:N", title=label(x)), alt.Tooltip(f"{y}:Q", title=label(y), format=_format(y))])
    bars = base.mark_bar(cornerRadiusEnd=4, size=18 if horizontal else 44).encode(
        color=alt.condition(alt.datum[y] < 0, alt.value(rust), alt.value(teal)))
    if select:
        sel = alt.selection_point(name=select, fields=[x])
        # Layered charts can't report clicks to Streamlit, so selectable bars skip the value labels
        return _style(bars.encode(opacity=alt.condition(sel, alt.value(1), alt.value(0.35))).add_params(sel), height)
    text = dict(fontSize=12, color=ink)
    pos = base.transform_filter(alt.datum[y] >= 0).mark_text(
        **text, **(dict(align="left", dx=5) if horizontal else dict(dy=-9)))
    neg = base.transform_filter(alt.datum[y] < 0).mark_text(
        **text, **(dict(align="right", dx=-5) if horizontal else dict(dy=11)))
    value = alt.Text(f"{y}:Q", format=_format(y))
    return _style(bars + pos.encode(text=value) + neg.encode(text=value), height)


def heatmap(df, row, col, value, height=300):
    teal, _, ink, _, _, surface, low = colors()
    mid = df[value].min() + 0.6 * (df[value].max() - df[value].min())
    base = alt.Chart(df).encode(
        x=alt.X(f"{col}:O", title=label(col), axis=alt.Axis(labelAngle=0, grid=False)),
        y=alt.Y(f"{row}:O", title=label(row), axis=alt.Axis(grid=False)),
        tooltip=[alt.Tooltip(f"{row}:O", title=label(row)), alt.Tooltip(f"{col}:O", title=label(col)),
                 alt.Tooltip(f"{value}:Q", title=label(value), format=_format(value))])
    cells = base.mark_rect(cornerRadius=3, stroke=surface, strokeWidth=2).encode(
        color=alt.Color(f"{value}:Q", legend=None, scale=alt.Scale(range=[low, teal])))
    short = "$.3s" if is_money(value) else ".0f"
    text = base.mark_text(fontSize=11).encode(
        text=alt.Text(f"{value}:Q", format=short),
        color=alt.condition(alt.datum[value] > mid, alt.value("#0d1719" if is_dark() else "white"), alt.value(ink)))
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
