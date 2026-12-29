"""The engine that reads any file: it must find what is there, and stay quiet when nothing is."""
import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from clarity import autopilot, guard, upload
from clarity.data import run_query

COFFEE = (Path(__file__).parent.parent / "samples" / "coffee_sales_2026.csv").read_bytes()


def study(raw, measure=None):
    df, masked, _ = upload.prepare(raw)
    con = upload.connect(df)
    run = lambda sql: upload.query(con, guard.validate_sql(sql, True, allowed={upload.TABLE})[0])
    p = autopilot.plan(df, masked)
    measure = measure or p["measures"][0]
    return p, autopilot.overview(run, p, measure), autopilot.findings(run, p, measure)


def noise(rows=6000, seed=1, **extra):
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"date": pd.Timestamp("2025-01-01") + pd.to_timedelta(rng.integers(0, 365, rows), unit="D"),
                         "team": rng.choice(list("ABCDE"), rows), "city": rng.choice(["Oslo", "Rome", "Lima"], rows),
                         "amount": rng.gamma(2, 50, rows).round(2), "score": rng.normal(4, 0.5, rows).round(1)})


def as_csv(df):
    return df.to_csv(index=False).encode()


def test_coffee_file_gives_up_its_three_stories():
    p, view, found = study(COFFEE)
    assert (p["date"], p["grain"], p["measures"][0], p["scores"]) == ("order_date", "month", "total_sales", ["rating"])
    assert "unit_price" not in p["measures"] and "customer_email" not in p["dims"]
    kinds = {(f["kind"], f["slice"]) for f in found}
    assert {("break", "Airport"), ("gap", "Delivery"), ("shift", "Delivery")} <= kinds, kinds
    airport = next(f for f in found if f["slice"] == "Airport")
    assert "August" in airport["headline"] and "hasn't recovered" in airport["text"] and airport["bad"]
    assert found[0] is airport
    assert not any(f["bad"] for f in found if "Iced" in str(f["slice"]))  # the end of summer isn't a problem


@pytest.mark.parametrize("seed", range(8))
def test_random_data_stays_quiet(seed):
    assert study(as_csv(noise(seed=seed)))[2] == []


def test_finds_the_west_dip_in_the_warehouse_export(con):
    df = run_query(con, """SELECT o.order_date, c.region, p.category, o.channel, o.total_amount FROM orders o
        JOIN customers c ON c.customer_id = o.customer_id JOIN products p ON p.product_id = o.product_id WHERE o.status = 'completed'""", "Executive")
    top = study(as_csv(df))[2][0]
    assert top["slice"] == "West" and top["bad"] and "October" in top["headline"] and "has recovered" in top["text"]


def test_a_closed_shop_is_found():
    df = noise()
    df = df[~((df.team == "C") & (df.date >= "2025-07-01"))]
    top = study(as_csv(df))[2][0]
    assert top["slice"] == "C" and "fell 100%" in top["headline"]


@pytest.mark.parametrize("raw", [
    b"name,city\nAnn,Oslo\nBob,Rome\n",  # no dates, no numbers
    b"a\n1\n", b"when\n2026-01-01\n2026-01-02\n", as_csv(noise(12)), as_csv(noise(200)[["team", "score"]]),
    as_csv(noise().assign(amount=0)), as_csv(noise().assign(amount=lambda d: -d.amount)),
    as_csv(noise().assign(team="only one")), as_csv(noise(3000).assign(date=lambda d: d.date.where(d.index % 3 > 0))),
])
def test_any_shape_of_file_survives(raw):
    p, view, found = study(raw)
    assert p["measures"][-1] == "rows"
    study(raw, "rows")


@pytest.mark.parametrize("days, grain", [(10, "day"), (60, "week"), (400, "month"), (2000, "quarter"), (6000, "year")])
def test_grain_fits_the_time_span(days, grain):
    df = noise(3000)
    df["date"] = pd.Timestamp("2008-01-01") + pd.to_timedelta(np.arange(3000) * days // 3000, unit="D")
    p, view, _ = study(as_csv(df))
    assert p["grain"] == grain and 2 <= len(view["trend"]) <= 60
    autopilot.when(pd.Timestamp("2026-08-03"), grain)


def test_change_uses_complete_periods_only():
    t = pd.DataFrame({"d": pd.to_datetime(["2026-10-01", "2026-11-01", "2026-12-01"]), "v": [100.0, 110.0, 5.0]})
    at, pct = autopilot.last_change(t, "month", pd.Timestamp("2026-12-03"))
    assert at.month == 11 and pct == pytest.approx(10)
    assert autopilot.last_change(t, "month", pd.Timestamp("2026-12-31"))[0].month == 12


def excel(**sheets):
    out = io.BytesIO()
    with pd.ExcelWriter(out) as w:
        for name, (df, skip) in sheets.items():
            df.to_excel(w, sheet_name=name, index=False, startrow=skip)
            if skip:
                w.sheets[name]["A1"] = "Quarterly report, prepared by finance"
    return out.getvalue()


def test_excel_with_a_title_and_several_sheets():
    data = noise(900)
    df, *_ = upload.prepare(excel(Notes=(pd.DataFrame({"x": [1]}), 0), Sales=(data, 3)))
    assert list(df) == list(data) and len(df) == 900
    assert pd.api.types.is_datetime64_any_dtype(df.date) and pd.api.types.is_numeric_dtype(df.amount)


def test_excel_mixed_columns_load():
    df, *_ = upload.prepare(excel(S=(pd.DataFrame({"a": [1, "x", None], "b": [pd.Timestamp("2026-01-01"), "n/a", 3]}), 0)))
    assert len(upload.query(upload.connect(df), "SELECT * FROM your_data")) == 3
