"""Reads any uploaded table and works out what matters in it. Plain statistics: no AI.

It picks a date, a measure and the columns worth comparing, then looks for three things:
a slice that broke away from its peers, a slice whose share of the rows shifted, and a slice
that scores very differently from the rest. `run(sql)` executes guarded SQL and returns a dataframe.
"""
import math
import re

import pandas as pd

from . import upload
from .charts import label

Z_LIMIT = 4.0
MAX_SLICES, MAX_DIMS = 20, 6


def _word(words):
    return re.compile(rf"(^|_)({words})(_|$)")


MAIN = _word("revenue|sales|amount|total|spend|value|cost|income|profit|earnings")
SCORE = _word("rating|score|satisfaction|nps|stars|rate|pct|percent|margin|ratio")
NOT_ADDED = _word("rating|score|satisfaction|nps|stars|rate|pct|percent|margin|ratio|price|avg|average|mean|median|age|temperature|index|balance|"
                  "year|month|week|day|hour|quarter|lat|latitude|lon|lng|longitude")


def plan(df, masked):
    """Which columns to use, guessed from names, types and how many different values they hold."""
    dates, numbers, groups = upload.roles(df, masked)
    added = [c for c in numbers if not NOT_ADDED.search(c)]
    added.sort(key=lambda c: not MAIN.search(c))
    date = max(dates, key=lambda c: df[c].notna().mean()) if dates else None
    grain = None
    if date:
        days = (df[date].max() - df[date].min()).days
        grain = "day" if days <= 21 else "week" if days <= 120 else "month" if days <= 1400 else "quarter" if days <= 4000 else "year"
    return {"date": date, "grain": grain, "measures": added + ["rows"],
            "scores": [c for c in numbers if SCORE.search(c)][:3],
            "dims": [c for c in groups if c not in numbers and df[c].nunique() <= min(MAX_SLICES, len(df) / 5)][:MAX_DIMS]}


def value_sql(measure):
    return "COUNT(*)" if measure == "rows" else f'ROUND(SUM("{measure}"), 2)'


def when(d, grain):
    return {"month": f"{d:%B %Y}", "year": f"{d:%Y}", "quarter": f"Q{d.quarter} {d:%Y}",
            "week": f"the week of {d.day} {d:%B}", "day": f"{d.day} {d:%B}"}[grain]


def overview(run, p, measure):
    """Trend and breakdowns for the chosen measure."""
    name = "row_count" if measure == "rows" else measure
    trend = None
    if p["date"]:
        trend = run(f"""SELECT DATE_TRUNC('{p['grain']}', "{p['date']}") AS "{p['date']}", {value_sql(measure)} AS "{name}"
FROM {upload.TABLE} WHERE "{p['date']}" IS NOT NULL GROUP BY 1 ORDER BY 1""")
    splits = {d: run(f"""SELECT "{d}", {value_sql(measure)} AS "{name}"
FROM {upload.TABLE} WHERE "{d}" IS NOT NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 12""") for d in p["dims"][:4]}
    return {"trend": trend, "splits": splits}


def last_change(trend, grain, last_date):
    """(period, percent change on the one before), using only complete periods. None if there aren't two."""
    if trend is None or len(trend) < 2:
        return None
    ends = pd.Timestamp(trend.iloc[-1, 0]) + {"day": pd.Timedelta(days=1), "week": pd.Timedelta(days=7)}.get(
        grain, pd.DateOffset(months={"month": 1, "quarter": 3, "year": 12}.get(grain, 0)))
    done = trend if last_date >= ends - pd.Timedelta(days=1) else trend.iloc[:-1]
    if len(done) < 2 or done.iloc[-2, 1] <= 0:
        return None
    return pd.Timestamp(done.iloc[-1, 0]), 100 * (done.iloc[-1, 1] / done.iloc[-2, 1] - 1)


def _breaks(run, p, measure, dim):
    """The clearest moment each slice stopped moving with its peers, and slices whose share drifted."""
    sql = f"""SELECT DATE_TRUNC('{p['grain']}', "{p['date']}") AS period, "{dim}" AS slice, COUNT(*) AS n, {value_sql(measure)} AS amount
FROM {upload.TABLE} WHERE "{p['date']}" IS NOT NULL AND "{dim}" IS NOT NULL GROUP BY 1, 2 ORDER BY 1, 2"""
    df = run(sql)
    n = df.pivot(index="period", columns="slice", values="n").fillna(0).astype(float)
    amount = df.pivot(index="period", columns="slice", values="amount").fillna(0).astype(float)
    found, unit = [], label(measure).lower() if measure != "rows" else "number of rows"
    for s in n if n.shape[1] >= 3 else []:
        fall, rise = (0, 0, 0), (0, 0, 0)
        for width in (1, 3):
            for t in range(width, len(n) - width + 1):
                before, after = n.iloc[t - width:t].sum() + 0.5, n.iloc[t:t + width].sum() + 0.5
                peers = (after / before).drop(s).median()
                rest_a, rest_b = before.drop(s).sum(), after.drop(s).sum()
                z = math.log(after[s] / before[s] / peers) / math.sqrt(1 / before[s] + 1 / after[s] + 1 / rest_a + 1 / rest_b)
                fall, rise = min(fall, (z, t, width)), max(rise, (z, t, width))
        # A fall matters more than the rebound after it
        z, t, width = fall if fall[0] <= -Z_LIMIT else rise
        if abs(z) < Z_LIMIT:
            continue
        # A three-period window can start early, so move to the step where the change really happened
        step = ((n + 0.5) / (n.shift() + 0.5)).iloc[t:t + width]
        step = step[s] / step.drop(columns=s).median(axis=1)
        t = n.index.get_loc(step.idxmin() if z < 0 else step.idxmax())
        width = min(width, t, len(n) - t)
        old, new = amount.iloc[t - width:t].sum(), amount.iloc[t:t + width].sum()
        if (old <= 0).any():
            continue
        moved, others = 100 * (new[s] / old[s] - 1), 100 * ((new / old).drop(s).median() - 1)
        if abs(moved - others) < 10 or (moved < 0) != (z < 0):
            continue
        at = n.index[t]
        gap = new[s] - old[s] * (1 + others / 100)
        span = f"{width} {p['grain']}s" if width > 1 else p["grain"]
        text = (f"Compared with the {span} before, it moved {moved:+.0f}% while others in {label(dim).lower()} typically moved {others:+.0f}%. "
                f"That's about {abs(gap):,.0f} {'less' if gap < 0 else 'more'} than if it had kept pace.")
        earlier = amount[s].iloc[:t - width]
        settled = moved < 0 and len(earlier) >= 3 and new[s] / width >= 0.75 * earlier.median()
        if settled:  # the end of a peak, such as a summer season, isn't a problem
            text += " That takes it back to its level before the peak, so it may just be seasonal."
        elif moved < 0 and len(n) - t > 2:
            later = amount[s].iloc[t + 1:-1].mean()  # the last period may be incomplete
            text += " It hasn't recovered since." if later < 0.8 * old[s] / width else " It has recovered since."
        found.append({"kind": "break", "dim": dim, "slice": s, "bad": bool(moved < 0 and not settled), "at": at, "weight": abs(gap) / max(amount.values.sum(), 1),
                      "headline": f"{s}: {unit} {'fell' if moved < 0 else 'rose'} {abs(moved):.0f}% {'in' if width == 1 else 'from'} {when(at, p['grain'])}", "text": text,
                      "ask": f"Why did {unit} for {label(dim).lower()} {s} {'fall' if moved < 0 else 'rise'} {'in' if width == 1 else 'from'} {when(at, p['grain'])}?",
                      "data": amount[s].rename(measure if measure != "rows" else "row_count").reset_index(), "sql": sql})
    if len(n) >= 6:
        k = max(2, len(n) // 4)
        a, b = n.iloc[:k].sum(), n.iloc[-k:].sum()
        pa, pb = a / a.sum(), b / b.sum()
        s = (pb - pa).abs().idxmax()
        pool = (a[s] + b[s]) / (a.sum() + b.sum())
        z = (pb[s] - pa[s]) / math.sqrt(max(pool * (1 - pool), 1e-9) * (1 / a.sum() + 1 / b.sum()))
        if abs(z) > Z_LIMIT and abs(pb[s] - pa[s]) >= 0.08 and not any(f["slice"] == s and f["bad"] for f in found):
            found = [f for f in found if f["slice"] != s]  # a steady climb is a shift, not a single moment
            share = (100 * n[s] / n.sum(axis=1)).rename("share_pct").reset_index()
            found.append({"kind": "shift", "dim": dim, "slice": s, "bad": False, "weight": abs(pb[s] - pa[s]),
                          "headline": f"{s} went from {100 * pa[s]:.0f}% to {100 * pb[s]:.0f}% of all rows",
                          "text": f"That compares the first {k} {p['grain']}s with the last {k}. A steady shift like this is easy to miss when the total looks normal.",
                          "ask": f"How has the mix of {label(dim).lower()} changed over time, and does it matter?", "data": share, "sql": sql})
    return found


def _gaps(run, score, dim):
    """The slice whose average score is furthest from everyone else's."""
    sql = f"""SELECT "{dim}", ROUND(AVG("{score}"), 2) AS "avg_{score}", STDDEV("{score}") AS spread, COUNT("{score}") AS n
FROM {upload.TABLE} WHERE "{dim}" IS NOT NULL AND "{score}" IS NOT NULL GROUP BY 1 ORDER BY 2"""
    df = run(sql)
    df = df[df.n >= 30].reset_index(drop=True)
    if len(df) < 2:
        return []
    mean, best = df[f"avg_{score}"].astype(float), None
    for i in df.index:
        rest = df.index != i
        others = (mean[rest] * df.n[rest]).sum() / df.n[rest].sum()
        sd = math.sqrt((df.spread.astype(float) ** 2 * df.n).sum() / df.n.sum())
        size = (mean[i] - others) / sd if sd else 0
        z = size * math.sqrt(df.n[i] * df.n[rest].sum() / df.n.sum())
        if abs(size) >= 0.5 and abs(z) > Z_LIMIT and (best is None or abs(size) > abs(best[0])):
            best = (size, i, others)
    if not best:
        return []
    size, i, others = best
    s, low = df[dim][i], size < 0
    return [{"kind": "gap", "dim": dim, "slice": s, "bad": bool(low), "weight": abs(size),
             "headline": f"{s} has a much {'lower' if low else 'higher'} {label(score).lower()}: {mean[i]:.2f} against {others:.2f} elsewhere",
             "text": f"Based on {df.n[i]:,} rows. The gap is far larger than the normal spread, so it isn't chance.",
             "ask": f"Why is the {label(score).lower()} {'lower' if low else 'higher'} for {label(dim).lower()} {s}, and what else is different about it?",
             "data": df[[dim, f"avg_{score}"]], "sql": sql}]


def findings(run, p, measure, limit=4):
    """The findings worth showing: the biggest of each kind first, so one kind can't crowd out the others."""
    breaks, gaps = [], []
    for d in p["dims"]:
        if p["date"]:
            breaks += _breaks(run, p, measure, d)
        for score in p["scores"]:
            gaps += _gaps(run, score, d)
    moments = {}  # an item and its category often move together: keep the bigger of the two
    for f in sorted((f for f in breaks if f["kind"] == "break"), key=lambda f: (not f["bad"], -f["weight"])):
        moments.setdefault((f["at"], f["bad"]), f)
    by_kind = [list(moments.values()),
               sorted(gaps, key=lambda f: -f["weight"]),
               sorted((f for f in breaks if f["kind"] == "shift"), key=lambda f: -f["weight"])]
    out = []
    while len(out) < limit and any(by_kind):
        out += [kind.pop(0) for kind in by_kind if kind]
    return out[:limit]
