import pytest

from clarity import guard
from clarity.data import ROLES, run_query
from clarity.semantic import LIBRARY, METRICS, match_library, suggest


@pytest.mark.parametrize("item", LIBRARY, ids=lambda i: i["q"])
@pytest.mark.parametrize("role", ROLES)
def test_vetted_query_runs_for_every_role(con, item, role):
    sql, _ = guard.validate_sql(item["sql"], allow_pii=ROLES[role]["pii"] or item.get("pii_ok", False))
    assert len(run_query(con, sql, role)) > 0
    assert set(item["metrics"]) <= set(METRICS)


@pytest.mark.parametrize("item", LIBRARY, ids=lambda i: i["q"])
def test_vetted_question_matches_itself(item):
    assert match_library(item["q"]) is item


@pytest.mark.parametrize("question, expected", [
    ("revenue by region", "What is total revenue by region?"),
    ("top products in West", "What are the top 10 products in the West?"),
    ("best selling products", "What are the top 10 products by revenue?"),
    ("Which region declined in October?", "Which region's revenue dropped in October compared with September?"),
    ("monthly revenue", "Show the monthly revenue trend"),
])
def test_paraphrases_match(question, expected):
    assert match_library(question)["q"] == expected


@pytest.mark.parametrize("question", [
    "revenue by region in March",
    "revenue by region last month",
    "total revenue by region for Electronics",
    "return rate by region",
    "top 5 products by revenue",
    "worst products by revenue",
    "average order value by channel",
    "total revenue in 2025",
    "total profit and revenue",
])
def test_narrower_questions_never_get_a_broader_answer(question):
    assert match_library(question) is None
    assert suggest(question)


def test_roles_are_enforced_by_the_data_layer(con):
    west = run_query(con, "SELECT DISTINCT region FROM customers", "Regional analyst (West)")
    assert west.region.tolist() == ["West"]
    masked = run_query(con, "SELECT email FROM customers", "Executive").email
    assert masked.str.startswith("****@").all()
    n_west = run_query(con, "SELECT COUNT(*) AS n FROM orders", "Regional analyst (West)").n[0]
    assert n_west < run_query(con, "SELECT COUNT(*) AS n FROM orders", "Executive").n[0]


def test_masking_does_not_change_the_numbers(con):
    """Same-named customers must not be merged when their emails are masked."""
    sql = next(i["sql"] for i in LIBRARY if "top 10 customers" in i["q"])
    cols = ["customer_name", "revenue"]
    exec_, steward = (run_query(con, sql, r)[cols] for r in ("Executive", "Data steward"))
    assert exec_.equals(steward)


def test_the_october_story(con):
    df = run_query(con, LIBRARY[2]["sql"], "Executive")
    assert df.region[0] == "West" and df.change_pct[0] == -40.8
