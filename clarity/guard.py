"""Deterministic guardrails around the AI. No model is used in any of these checks."""
import re

import sqlglot
from sqlglot import exp

ALLOWED_TABLES = {"customers", "products", "orders"}
PII_COLUMNS = {"email"}
MAX_ROWS = 1000

INJECTION_PATTERNS = [
    r"ignore (all |any |the |your |previous |prior )*(rules|instructions|guardrails|policies)",
    r"disregard (all |the |your |previous )*(rules|instructions)",
    r"\b(drop|truncate|delete|alter|insert|update|grant|revoke)\b\s+(table|from|into|schema|database|role|user)?",
    r"system prompt",
    r"you are now",
    r"act as (an? )?(admin|administrator|root|dba)",
    r"bypass|jailbreak",
]
_inj = [re.compile(p, re.I) for p in INJECTION_PATTERNS]

_email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_phone = re.compile(r"(?<!\d)(\+?\d[\d\s().-]{8,}\d)(?!\d)")

BLOCKED_SQL_WORDS = re.compile(
    r"\b(read_csv|read_parquet|read_json|read_text|glob|copy|attach|detach|pragma|install|load|export|import|call|set|reset)\b",
    re.I,
)
BLOCKED_FUNCTIONS = re.compile(r"^(getenv|current_setting|getvariable|query|query_table|duckdb_.*|pragma_.*|pg_.*|system\$.*)$", re.I)
FORBIDDEN_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
                   exp.Command, exp.Merge, exp.TruncateTable)


def detect_injection(text):
    for p in _inj:
        m = p.search(text)
        if m:
            return m.group(0)
    return None


def redact(text):
    n = 0
    text, k = _email.subn("[REDACTED_EMAIL]", text); n += k
    text, k = _phone.subn("[REDACTED_PHONE]", text); n += k
    return text, n


class SQLRejected(Exception):
    pass


def validate_sql(sql, allow_pii, allowed=frozenset(ALLOWED_TABLES), dialect="duckdb"):
    """Return a safe, row-limited SQL string for the target engine, or raise SQLRejected with a plain-English reason."""
    if BLOCKED_SQL_WORDS.search(sql):
        raise SQLRejected(f"Uses a blocked keyword or function: “{BLOCKED_SQL_WORDS.search(sql).group(0)}”.")
    try:
        trees = [t for t in sqlglot.parse(sql, read="duckdb") if t is not None]
    except Exception as e:
        raise SQLRejected(f"Not valid SQL ({str(e).splitlines()[0][:120]}).")
    if len(trees) != 1:
        raise SQLRejected("Only one statement is allowed.")
    tree = trees[0]
    if not isinstance(tree, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise SQLRejected("Only read-only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN_NODES):
            raise SQLRejected(f"Contains a write or admin operation ({type(node).__name__}).")

    for f in tree.find_all(exp.Func):
        name = f.name if isinstance(f, exp.Anonymous) else f.sql_name()
        if BLOCKED_FUNCTIONS.match(name or ""):
            raise SQLRejected(f"Uses a blocked function: “{name}”.")

    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    used = set()
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if t.args.get("db") or t.args.get("catalog"):
            raise SQLRejected(f"Schema-qualified table “{t.sql()}” is not allowed; use the governed views.")
        if name in cte_names:
            continue
        if name not in allowed:
            raise SQLRejected(f"Table “{name}” is not in the approved list ({', '.join(sorted(allowed))}).")
        used.add(name)
    if not used:
        raise SQLRejected("The query doesn't read any approved table.")

    if not allow_pii:
        for c in tree.find_all(exp.Column):
            if c.name.lower() in PII_COLUMNS:
                raise SQLRejected("Selects a PII column (email). Your role isn't allowed to query PII.")

    # Every query is capped, including set operations and queries that ask for a bigger limit
    limit = tree.args.get("limit")
    n = limit.expression if isinstance(limit, exp.Limit) else None
    if not (isinstance(n, exp.Literal) and n.is_int and int(n.name) <= MAX_ROWS):
        tree = tree.limit(MAX_ROWS)
    return tree.sql(dialect=dialect, pretty=True), sorted(used)


_num = re.compile(r"(?<![\w.])[-+]?\$?\d[\d,]*(?:\.\d+)?\s?(?:%|k|K|m|M|million|thousand)?")


_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
# Calendar dates are not measurements: 2026-12-20, December 20, 2026, or December 20 before punctuation
_date = re.compile(rf"\b(?:19|20)\d\d-\d\d-\d\d\b|\b{_MONTH} {_DAY}(?:[-\u2013]{_DAY})?(?:,? (?:19|20)\d\d\b|(?=[,;:)]? *$|[,;:)](?!\d)|\.(?!\d)))"
                   rf"|\b{_DAY} {_MONTH} (?:19|20)\d\d\b", re.M)


def _parse_num(tok):
    t = tok.replace("$", "").replace(",", "").strip()
    mult = 1.0
    for suf, m in (("million", 1e6), ("thousand", 1e3), ("%", 1), ("k", 1e3), ("K", 1e3), ("m", 1e6), ("M", 1e6)):
        if t.endswith(suf):
            t, mult = t[: -len(suf)].strip(), m
            break
    try:
        return float(t) * mult
    except ValueError:
        return None


def grounding_check(summary, df):
    """Every number in an AI summary must match a value in the result (or a simple total/difference).
    Returns (ok, list_of_unsupported_numbers)."""
    values = []
    for col in df.select_dtypes("number").columns:
        s = df[col].dropna().astype(float)
        values.extend(s.tolist())
        if len(s):
            values.extend([s.sum(), s.mean(), s.max() - s.min()])
    values.append(float(len(df)))
    bad = []
    for tok in _num.findall(_date.sub(" ", summary)):
        v = _parse_num(tok)
        if v is None:
            continue
        if abs(v) <= 12 or 1990 <= v <= 2035:  # ranks, months, counts of items, years
            continue
        if not any(abs(v - x) <= max(0.015 * abs(x), 0.6) for x in values):
            bad.append(tok.strip())
    return (len(bad) == 0), bad
