import pandas as pd
import pytest

from clarity import guard, insights
from clarity.data import END, run_query


def runner(con, role):
    def run(sql):
        df = run_query(con, guard.validate_sql(sql, allow_pii=False)[0], role)
        df["month"] = pd.to_datetime(df["month"])
        return df
    return run


def test_finds_the_planted_event_and_nothing_else(con):
    """The data has one planted event: West dips in October and recovers in November."""
    found = insights.scan(runner(con, "Executive"))
    assert [(f["name"], f["month"].month) for f in found] == [("West", 10), ("West", 11)]
    assert round(found[0]["revenue_pct"], 1) == -40.8


def test_scan_respects_row_level_access(con):
    assert all(f["dim"] != "region" for f in insights.scan(runner(con, "Regional analyst (West)")))


@pytest.mark.parametrize("month", ["2026-01-01", "2026-10-01", "2026-12-01"])
def test_briefing(con, month):
    run = runner(con, "Executive")
    page = insights.briefing(run, pd.Timestamp(month), insights.scan(run), "Executive", END)
    assert ("West revenue fell 41%" in page) == (month == "2026-10-01")
    assert ("Nothing unusual" in page) == (month != "2026-10-01")
    assert "nan" not in page.lower().replace("finance", "")
