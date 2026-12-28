"""Semantic layer: business definitions written once, plus a library of vetted questions.

The library answers common questions with reviewed SQL and no AI call at all.
The same definitions are given to the AI for open questions, so "revenue" always
means the same thing.
"""
import re

TABLES = {
    "customers": {
        "desc": "One row per customer.",
        "columns": {
            "customer_id": "Unique customer key",
            "customer_name": "Full name",
            "email": "Email address (PII: masked unless the role allows it)",
            "region": "West, East, Central or South (a few are missing)",
            "segment": "Consumer, SMB or Enterprise",
            "signup_date": "Date the customer signed up",
        },
    },
    "products": {
        "desc": "One row per product.",
        "columns": {
            "product_id": "Unique product key",
            "product_name": "Product name",
            "category": "Electronics, Home, Outdoors, Apparel or Office",
            "unit_price": "List price in USD",
        },
    },
    "orders": {
        "desc": "One row per order line, 2026-01-01 to 2026-12-27. Duplicates already removed.",
        "columns": {
            "order_id": "Unique order key",
            "customer_id": "Joins to customers.customer_id",
            "product_id": "Joins to products.product_id",
            "order_date": "Date of the order",
            "quantity": "Units ordered",
            "total_amount": "Order value in USD",
            "status": "completed, returned or cancelled",
            "channel": "Web, Mobile or Partner",
        },
    },
}

METRICS = {
    "Revenue": "SUM(total_amount) for orders with status = 'completed'",
    "Orders": "COUNT(DISTINCT order_id) for orders with status = 'completed'",
    "Average order value": "Revenue / Orders",
    "Return rate": "returned orders / (completed + returned orders)",
    "Retention": "% of customers whose first completed order was in a month who ordered again N months later",
    "Repeat purchase rate": "customers whose second completed order came within 30 days of their first / customers with a completed order",
    "Active customers": "COUNT(DISTINCT customer_id) with at least one completed order",
}

LIBRARY = [
    {
        "q": "What is total revenue by region?",
        "covers": ["region"],
        "keys": ["revenue", "region"],
        "metrics": ["Revenue"],
        "sql": """SELECT c.region, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed' AND c.region IS NOT NULL
GROUP BY c.region ORDER BY revenue DESC""",
    },
    {
        "q": "Show the monthly revenue trend",
        "covers": ["month"],
        "keys": ["month", "trend", "revenue"],
        "alt": ["over time", "monthly", "by month"],
        "metrics": ["Revenue"],
        "sql": """SELECT DATE_TRUNC('month', order_date) AS month, ROUND(SUM(total_amount), 2) AS revenue
FROM orders WHERE status = 'completed'
GROUP BY 1 ORDER BY 1""",
    },
    {
        "q": "Which region's revenue dropped in October compared with September?",
        "covers": ["region", "sep", "oct", "month"],
        "keys": ["region", "drop"],
        "alt": ["dropped", "decline", "fell", "decrease", "october"],
        "metrics": ["Revenue"],
        "sql": """SELECT c.region,
  ROUND(SUM(CASE WHEN EXTRACT(month FROM o.order_date) = 9 THEN o.total_amount END), 2) AS sep_revenue,
  ROUND(SUM(CASE WHEN EXTRACT(month FROM o.order_date) = 10 THEN o.total_amount END), 2) AS oct_revenue,
  ROUND(100.0 * (SUM(CASE WHEN EXTRACT(month FROM o.order_date) = 10 THEN o.total_amount END)
       / NULLIF(SUM(CASE WHEN EXTRACT(month FROM o.order_date) = 9 THEN o.total_amount END), 0) - 1), 1) AS change_pct
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed' AND c.region IS NOT NULL
GROUP BY c.region ORDER BY change_pct""",
    },
    {
        "q": "What are the top 10 products by revenue?",
        "covers": ["product", "10"],
        "keys": ["top", "product"],
        "alt": ["best selling", "best-selling", "bestseller"],
        "metrics": ["Revenue"],
        "sql": """SELECT p.product_name, p.category, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o JOIN products p ON p.product_id = o.product_id
WHERE o.status = 'completed'
GROUP BY p.product_name, p.category ORDER BY revenue DESC LIMIT 10""",
    },
    {
        "q": "Revenue by product category",
        "covers": ["category", "product"],
        "keys": ["category", "revenue"],
        "metrics": ["Revenue"],
        "sql": """SELECT p.category, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o JOIN products p ON p.product_id = o.product_id
WHERE o.status = 'completed'
GROUP BY p.category ORDER BY revenue DESC""",
    },
    {
        "q": "What is the return rate by category?",
        "covers": ["category", "product"],
        "keys": ["return"],
        "alt": ["returns", "returned"],
        "metrics": ["Return rate"],
        "sql": """SELECT p.category,
  ROUND(100.0 * SUM(CASE WHEN o.status = 'returned' THEN 1 ELSE 0 END)
        / NULLIF(SUM(CASE WHEN o.status IN ('completed','returned') THEN 1 ELSE 0 END), 0), 1) AS return_rate_pct
FROM orders o JOIN products p ON p.product_id = o.product_id
GROUP BY p.category ORDER BY return_rate_pct DESC""",
    },
    {
        "q": "Average order value by customer segment",
        "covers": ["segment", "customer", "average"],
        "keys": ["average", "segment"],
        "alt": ["aov", "order value"],
        "metrics": ["Average order value"],
        "sql": """SELECT c.segment, ROUND(SUM(o.total_amount) / COUNT(DISTINCT o.order_id), 2) AS avg_order_value
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed'
GROUP BY c.segment ORDER BY avg_order_value DESC""",
    },
    {
        "q": "Who are our top 10 customers by revenue?",
        "covers": ["customer", "10"],
        "keys": ["top", "customer"],
        "alt": ["best customers", "biggest customers"],
        "metrics": ["Revenue"],
        "sql": """SELECT c.customer_name, c.email, c.region, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed'
GROUP BY c.customer_id, c.customer_name, c.email, c.region ORDER BY revenue DESC LIMIT 10""",
        "pii_ok": True,
    },
    {
        "q": "How do orders split by sales channel?",
        "covers": ["channel"],
        "keys": ["channel"],
        "alt": ["web", "mobile", "partner"],
        "metrics": ["Orders", "Revenue"],
        "sql": """SELECT channel, COUNT(DISTINCT order_id) AS orders, ROUND(SUM(total_amount), 2) AS revenue
FROM orders WHERE status = 'completed'
GROUP BY channel ORDER BY revenue DESC""",
    },
    {
        "q": "How many active customers did we have each month?",
        "covers": ["month", "customer"],
        "keys": ["active", "customer"],
        "alt": ["customers per month", "monthly customers"],
        "metrics": ["Active customers"],
        "sql": """SELECT DATE_TRUNC('month', order_date) AS month, COUNT(DISTINCT customer_id) AS active_customers
FROM orders WHERE status = 'completed'
GROUP BY 1 ORDER BY 1""",
    },
    {
        "q": "What is our total revenue?",
        "covers": [],
        "keys": ["total", "revenue"],
        "metrics": ["Revenue"],
        "sql": """SELECT 'Completed orders' AS scope, ROUND(SUM(total_amount), 2) AS revenue
FROM orders WHERE status = 'completed'""",
    },
    {
        "q": "Revenue by category and region",
        "covers": ["category", "region", "product"],
        "keys": ["categor", "region"],
        "metrics": ["Revenue"],
        "sql": """SELECT p.category, c.region, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o
JOIN products p ON p.product_id = o.product_id
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed' AND c.region IS NOT NULL
GROUP BY p.category, c.region ORDER BY p.category, c.region""",
        "chart": "heatmap",
    },
    {
        "q": "What are the top 10 products in the West?",
        "covers": ["product", "west", "region", "10"],
        "keys": ["product", "west"],
        "metrics": ["Revenue"],
        "sql": """SELECT p.product_name, p.category, ROUND(SUM(o.total_amount), 2) AS revenue
FROM orders o
JOIN products p ON p.product_id = o.product_id
JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed' AND c.region = 'West'
GROUP BY p.product_name, p.category ORDER BY revenue DESC LIMIT 10""",
    },
    {
        "q": "Which days of the week are busiest?",
        "covers": ["weekday", "average"],
        "keys": ["day", "week"],
        "alt": ["weekday", "day of the week", "days of the week"],
        "metrics": ["Orders"],
        "sql": """SELECT CASE EXTRACT(dow FROM order_date) WHEN 1 THEN 'Mon' WHEN 2 THEN 'Tue' WHEN 3 THEN 'Wed'
    WHEN 4 THEN 'Thu' WHEN 5 THEN 'Fri' WHEN 6 THEN 'Sat' ELSE 'Sun' END AS weekday,
  ROUND(1.0 * COUNT(DISTINCT order_id) / COUNT(DISTINCT order_date), 1) AS avg_orders_per_day
FROM orders WHERE status = 'completed'
GROUP BY EXTRACT(dow FROM order_date)
ORDER BY CASE EXTRACT(dow FROM order_date) WHEN 0 THEN 7 ELSE EXTRACT(dow FROM order_date) END""",
    },
    {
        "q": "What share of customers reorder within 30 days, by segment?",
        "covers": ["segment", "customer", "30", "within"],
        "keys": ["reorder"],
        "alt": ["repeat purchase", "repeat rate", "come back"],
        "metrics": ["Repeat purchase rate"],
        "sql": """WITH ranked AS (
  SELECT customer_id, order_date,
    ROW_NUMBER() OVER (PARTITION BY customer_id ORDER BY order_date, order_id) AS n
  FROM orders WHERE status = 'completed'
), pairs AS (
  SELECT customer_id, MIN(CASE WHEN n = 1 THEN order_date END) AS first_date,
    MIN(CASE WHEN n = 2 THEN order_date END) AS second_date
  FROM ranked WHERE n <= 2 GROUP BY customer_id
)
SELECT c.segment, COUNT(*) AS customers,
  ROUND(100.0 * SUM(CASE WHEN p.second_date <= p.first_date + 30 THEN 1 ELSE 0 END) / COUNT(*), 1) AS repeat_rate_pct
FROM pairs p JOIN customers c ON c.customer_id = p.customer_id
GROUP BY c.segment ORDER BY repeat_rate_pct DESC""",
    },
    {
        "q": "Show customer retention by monthly cohort",
        "covers": ["month", "customer"],
        "keys": ["retention"],
        "alt": ["cohort"],
        "metrics": ["Retention"],
        "sql": """WITH active AS (
  SELECT DISTINCT customer_id, EXTRACT(month FROM order_date) AS m FROM orders
  WHERE status = 'completed' AND EXTRACT(year FROM order_date) = 2026
), first_month AS (
  SELECT customer_id, MIN(m) AS cohort FROM active GROUP BY customer_id
), sizes AS (
  SELECT cohort, COUNT(*) AS customers FROM first_month GROUP BY cohort
)
SELECT f.cohort AS cohort_month, a.m - f.cohort AS months_later,
  ROUND(100.0 * COUNT(*) / MAX(s.customers), 1) AS retention_pct
FROM active a
JOIN first_month f ON f.customer_id = a.customer_id
JOIN sizes s ON s.cohort = f.cohort
WHERE f.cohort <= 4 AND a.m > f.cohort
GROUP BY f.cohort, a.m ORDER BY f.cohort, a.m""",
        "chart": "heatmap",
    },
]

_word = re.compile(r"[a-z0-9-]+")

# Words that narrow or change a question. A reviewed query may only answer a question if it
# covers every one of these; otherwise "revenue by region in March" would get the full-year figure.
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
QUALIFIERS = {
    "region": r"regions?|regional", "west": r"west(ern)?", "east": r"east(ern)?",
    "central": r"central", "south": r"south(ern)?",
    "category": r"categor(y|ies)", "product": r"products?",
    "electronics": r"electronics", "home": r"home", "outdoors": r"outdoors?", "apparel": r"apparel", "office": r"office",
    "customer": r"customers?", "segment": r"segments?", "consumer": r"consumers?", "smb": r"smbs?", "enterprise": r"enterprises?",
    "channel": r"channels?", "web": r"web|online", "mobile": r"mobile", "partner": r"partners?",
    "month": r"month(s|ly)?", "quarter": r"quarter(s|ly)?|q[1-4]", "year": r"year(s|ly)?|annual",
    "daily": r"daily|per day|by day|each day", "weekly": r"weekly|per week|by week|each week",
    "weekday": r"weekdays?|days? of the week|weekends?",
    "period": r"(last|past|previous|this|next) (\w+ )?(day|week|month|quarter|year)s?|yesterday|today|since|until|before|after|between|forecast|predict",
    "average": r"average|avg|mean|median", "within": r"within", "bottom": r"bottom|worst|lowest|least|smallest",
    "excluding": r"exclud\w*|without|except|not", "cancelled": r"cancel\w*", "new": r"new",
    "unsupported": r"profits?|margins?|costs?|stock|inventory|discounts?|countr(y|ies)|cit(y|ies)|stores?",
    **{m: rf"{m}|{m}[a-z]*(uary|ch|il|e|y|ust|ember|ober)" for m in _MONTHS},
}
QUALIFIERS["sep"] = r"sept?|september"
QUALIFIERS["may"] = r"may"
_qualifiers = {k: re.compile(rf"\b({p})\b") for k, p in QUALIFIERS.items()}


def qualifiers(question):
    """Every dimension, filter and number the question mentions."""
    text = question.lower()
    found = {k for k, p in _qualifiers.items() if p.search(text)}
    return found | {n for n in re.findall(r"\b\d+\b", text) if n != "2026"}


def _score(item, text, words):
    hit = sum(1 for k in item["keys"] if any(w.startswith(k) for w in words))
    alt = any(a in text for a in item.get("alt", []))
    return hit / len(item["keys"]) + 0.5 * alt


def _ranked(question):
    text = question.lower()
    words = set(_word.findall(text))
    needs = qualifiers(question)
    scored = [(_score(i, text, words), -len(set(i["covers"]) - needs), i) for i in LIBRARY]
    return sorted(scored, key=lambda t: t[:2], reverse=True), needs


def match_library(question):
    """Return the vetted question that fully answers this one, else None."""
    ranked, needs = _ranked(question)
    for score, _, item in ranked:
        if score >= 1.0 and needs <= set(item["covers"]):
            return item
    return None


def suggest(question, n=3):
    """The closest vetted questions, for when nothing matches exactly."""
    ranked, _ = _ranked(question)
    return [item["q"] for score, _, item in ranked if score > 0][:n]


def prompt_context():
    lines = ["Tables (DuckDB SQL, also portable to Snowflake):"]
    for t, info in TABLES.items():
        lines.append(f"- {t}: {info['desc']}")
        for c, d in info["columns"].items():
            lines.append(f"    {c}: {d}")
    lines.append("Business metrics (always use these definitions):")
    for m, d in METRICS.items():
        lines.append(f"- {m}: {d}")
    return "\n".join(lines)
