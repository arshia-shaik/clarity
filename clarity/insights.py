"""Finds unusual movements without being asked, explains them, and writes a briefing.

No AI: a movement is flagged by a plain significance test. For each region, category, channel
and segment, the month's change in orders is compared with the median change of its peers (West against the
other regions, and so on). Seasonality and part-months hit every peer, so they cancel out, and
the median keeps one outlier from making its healthy peers look unusual.
"""
import html
import math

import pandas as pd

Z_LIMIT = 4.0  # about 1 in 16,000 by chance, so roughly 150 comparisons a year stay quiet
PLURAL = {"region": "regions", "category": "categories", "channel": "channels", "segment": "segments"}
DIMENSIONS = {"region": "c.region", "category": "p.category", "channel": "o.channel", "segment": "c.segment"}
SOURCE = """FROM orders o
JOIN products p ON p.product_id = o.product_id
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed'"""


def _monthly_sql(column, extra=""):
    return f"""SELECT DATE_TRUNC('month', o.order_date) AS month, {column} AS slice,
  COUNT(DISTINCT o.order_id) AS orders, ROUND(SUM(o.total_amount), 2) AS revenue
{SOURCE} AND {column} IS NOT NULL{extra}
GROUP BY 1, 2 ORDER BY 1, 2"""


def _load(run, sql):
    df = run(sql)
    df[["orders", "revenue"]] = df[["orders", "revenue"]].astype(float)
    return df


def scan(run):
    """Every significant movement, largest shortfall first. `run` executes governed SQL."""
    found = []
    for dim, column in DIMENSIONS.items():
        sql = _monthly_sql(column)
        df = _load(run, sql)
        if df.slice.nunique() < 3:  # e.g. the West analyst has one region: nothing to compare with
            continue
        orders = df.pivot(index="month", columns="slice", values="orders").fillna(0)
        revenue = df.pivot(index="month", columns="slice", values="revenue").fillna(0)
        for name in orders:
            peers = orders.drop(columns=name)
            rest_n = peers.sum(axis=1)
            growth_n = (peers / peers.shift()).median(axis=1)
            growth_r = (revenue.drop(columns=name) / revenue.drop(columns=name).shift()).median(axis=1)
            for prev, month in zip(orders.index, orders.index[1:]):
                a, b, ra, rb = orders.at[prev, name], orders.at[month, name], rest_n[prev], rest_n[month]
                if min(a, b, ra, rb) == 0:
                    continue
                # Log ratio of two rates, with its Poisson standard error
                z = math.log((b / a) / growth_n[month]) / math.sqrt(1 / a + 1 / b + 1 / ra + 1 / rb)
                if abs(z) < Z_LIMIT:
                    continue
                r0, r1 = revenue.at[prev, name], revenue.at[month, name]
                found.append({
                    "dim": dim, "name": name, "month": month, "prev": prev, "z": z,
                    "revenue_before": r0, "revenue_after": r1, "revenue_pct": 100 * (r1 / r0 - 1),
                    "orders_pct": 100 * (b / a - 1), "aov_pct": 100 * ((r1 / b) / (r0 / a) - 1),
                    "peer_pct": 100 * (growth_r[month] - 1),
                    "impact": r1 - r0 * growth_r[month],
                    "trend": df[df.slice == name][["month", "revenue"]].reset_index(drop=True), "sql": sql,
                })
    return sorted(found, key=lambda f: f["impact"])


def headline(f):
    verb = "fell" if f["revenue_pct"] < 0 else "rose"
    return f"{f['name']} revenue {verb} {abs(f['revenue_pct']):.0f}% in {f['month']:%B}"


def explain(f, breakdown):
    """Plain sentences written from the numbers."""
    size = lambda v: f"{abs(v):.0f}%"
    way = lambda v: "fell" if v < 0 else "rose"
    out = [f"The typical change across other {PLURAL[f['dim']]} was {f['peer_pct']:+.0f}%, so this isn't just seasonality. "
           f"Against that pace, {f['name']} is ${abs(f['impact']):,.0f} {'short' if f['impact'] < 0 else 'ahead'}."]
    if abs(f["orders_pct"]) > 2 * abs(f["aov_pct"]):
        out.append(f"It's about order volume: orders {way(f['orders_pct'])} {size(f['orders_pct'])}, "
                   f"while average order value moved {f['aov_pct']:+.0f}%.")
    else:
        out.append(f"Orders {way(f['orders_pct'])} {size(f['orders_pct'])} and average order value {way(f['aov_pct'])} {size(f['aov_pct'])}.")
    same = (breakdown.change_pct < 0) == (f["revenue_pct"] < 0)
    if same.all():
        out.append(f"Every {breakdown.columns[0]} moved the same way, which points to something affecting all of {f['name']}, not one {breakdown.columns[0]}.")
    else:
        lead = breakdown.loc[breakdown.change_pct.idxmin() if f["revenue_pct"] < 0 else breakdown.change_pct.idxmax()]
        out.append(f"The biggest mover was {lead.iloc[0]} ({lead.change_pct:+.0f}%).")
    return out


def break_down(run, f):
    """Split one finding by a second dimension: category, or region for a category finding."""
    by = "region" if f["dim"] == "category" else "category"
    value = str(f["name"]).replace("'", "''")
    df = _load(run, _monthly_sql(DIMENSIONS[by], f" AND {DIMENSIONS[f['dim']]} = '{value}'"))
    wide = df[df.month.isin([f["prev"], f["month"]])].pivot(index="slice", columns="month", values="revenue").fillna(0)
    out = pd.DataFrame({by: wide.index, "change_pct": (100 * (wide[f["month"]] / wide[f["prev"]] - 1)).round(1).values})
    return out.sort_values("change_pct").reset_index(drop=True)


def month_totals(run):
    df = _load(run, f"""SELECT DATE_TRUNC('month', o.order_date) AS month, COUNT(DISTINCT o.order_id) AS orders,
  ROUND(SUM(o.total_amount), 2) AS revenue {SOURCE} GROUP BY 1 ORDER BY 1""")
    df["aov"] = df.revenue / df.orders
    return df


def briefing(run, month, findings, role, through):
    """A one-page HTML briefing that opens anywhere and prints cleanly."""
    e = html.escape
    totals = month_totals(run)
    i = totals.index[totals.month == month][0]
    now, before = totals.loc[i], totals.loc[i - 1] if i else None
    partial = pd.Timestamp(through) < month + pd.offsets.MonthEnd(0)

    def card(name, col, fmt):
        delta = ""
        if before is not None:
            d = 100 * (now[col] / before[col] - 1)
            delta = f"<span class='{'up' if d >= 0 else 'down'}'>{d:+.1f}% on {before.month:%B}</span>"
        return f"<div class='card'><small>{name}</small><b>{format(now[col], fmt)}</b>{delta}</div>"

    top = totals.revenue.max()
    bars = "".join(
        f"<g><rect x='{n * 56 + 8}' y='{130 - 110 * r.revenue / top:.0f}' width='40' height='{110 * r.revenue / top:.0f}' rx='4' "
        f"fill='{'#1f6f78' if r.month == month else '#c5dadc'}'/><text x='{n * 56 + 28}' y='148'>{r.month:%b}</text></g>"
        for n, r in enumerate(totals.itertuples()))
    items = "".join(
        f"<article class='{'bad' if f['revenue_pct'] < 0 else 'good'}'><h3>{e(headline(f))}</h3>"
        f"<p>{e(' '.join(explain(f, break_down(run, f))))}</p></article>" for f in findings if f["month"] == month
    ) or "<p>Nothing unusual: every region, category, channel and segment moved broadly in line with the business.</p>"
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Business briefing, {month:%B %Y}</title><style>
body{{font:16px/1.55 Inter,"Segoe UI",Helvetica,Arial,sans-serif;color:#17252a;max-width:760px;margin:40px auto;padding:0 24px}}
header{{background:linear-gradient(120deg,#0f3239,#1f6f78);color:#fff;border-radius:18px;padding:28px 32px;print-color-adjust:exact;-webkit-print-color-adjust:exact}}
h1{{margin:0;font-size:30px}}header p{{margin:6px 0 0;color:#d4e9eb}}h2{{margin:32px 0 12px;font-size:20px}}
.cards{{display:flex;flex-wrap:wrap;gap:14px;margin-top:22px}}.card{{flex:1 1 160px;border:1px solid #dfe7e8;border-radius:14px;padding:14px 18px}}
.card small{{color:#5c6f74;display:block}}.card b{{font-size:25px;display:block}}.up{{color:#1c7a4c}}.down{{color:#b2452a}}
article{{border:1px solid #dfe7e8;border-left:5px solid #1f6f78;border-radius:12px;padding:14px 20px;margin:12px 0;break-inside:avoid}}
article.bad{{border-left-color:#c2573a}}article h3{{margin:0 0 4px}}article p{{margin:0}}svg{{width:100%}}svg text{{font-size:12px;text-anchor:middle;fill:#5c6f74}}
footer{{margin-top:32px;color:#5c6f74;font-size:13px;border-top:1px solid #dfe7e8;padding-top:14px}}</style></head><body>
<header><h1>Business briefing</h1><p>{month:%B %Y}{f", data to {through:%d %B}" if partial else ""} · prepared for {e(role)}</p></header>
<div class="cards">{card("Revenue", "revenue", ",.0f").replace("<b>", "<b>$")}{card("Completed orders", "orders", ",.0f")}{card("Average order value", "aov", ",.2f").replace("<b>", "<b>$")}</div>
<h2>Revenue by month</h2><svg viewBox="0 0 {len(totals) * 56 + 8} 155" role="img" aria-label="Revenue by month">{bars}</svg>
<h2>What moved, and why</h2>{items}
<footer>Revenue counts completed orders only. Movements are flagged when a slice departs from the median of its peers by at least
{Z_LIMIT:.0f} standard errors. Figures respect the data access of the role above. Written by code, with no AI. Synthetic data. Generated by Clarity.</footer>
</body></html>"""
