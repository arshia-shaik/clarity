"""Replays the year's real orders with different decisions. Plain arithmetic: no AI and no forecast."""
import pandas as pd

SQL = """SELECT DATE_TRUNC('month', o.order_date) AS month, p.category, o.status, ROUND(SUM(o.total_amount), 2) AS amount
FROM orders o JOIN products p ON p.product_id = o.product_id
GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""
MAX_PRICE_RISE = 25


def load(run):
    df = run(SQL)
    df["amount"] = df["amount"].astype(float)
    return df


def by_month(df, status, categories=()):
    part = df[(df.status == status) & (df.category.isin(categories) if categories else True)]
    return part.groupby("month").amount.sum().reindex(sorted(df.month.unique()), fill_value=0.0)


def price_effect(price_pct, lost_pct):
    """Revenue multiplier minus 1. `lost_pct` is the share of orders lost for each 10% price rise."""
    p = price_pct / 100
    return (1 + p) * max(0.0, 1 - (lost_pct / 100) * (p / 0.10)) - 1


def replay(df, price=0, lost=0, categories=(), returns=0, cancels=0, dip=None):
    """(actual revenue by month, {decision: extra revenue by month}). `dip` is a finding from insights.scan()."""
    actual = by_month(df, "completed")
    gains = {}
    if dip:
        gains[f"{dip['name']} keeps pace in {dip['month']:%B}"] = pd.Series(
            [-dip["impact"] if m == dip["month"] else 0.0 for m in actual.index], index=actual.index)
    if price:
        gains[f"Prices {price:+d}%"] = by_month(df, "completed", categories) * price_effect(price, lost)
    if returns:
        gains[f"{returns}% fewer returns"] = by_month(df, "returned") * returns / 100
    if cancels:
        gains[f"{cancels}% fewer cancellations"] = by_month(df, "cancelled") * cancels / 100
    return actual, gains


def needed(df, target, lost=0, categories=()):
    """What each decision would take to reach `target` by itself: {name: (percent or None, most it could add)}."""
    out = {}
    for name, status in (("returns", "returned"), ("cancels", "cancelled")):
        most = by_month(df, status).sum()
        out[name] = (100 * target / most if 0 < target <= most else None, most)
    base = by_month(df, "completed", categories).sum()
    effects = [(p / 10, base * price_effect(p / 10, lost)) for p in range(1, MAX_PRICE_RISE * 10 + 1)]
    out["price"] = (next((p for p, gain in effects if gain >= target), None), max(0.0, max(g for _, g in effects)))
    return out
