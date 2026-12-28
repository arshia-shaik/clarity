"""Bring your own CSV. Each upload lives in its own in-memory database for one browser session.

Nothing is written to disk or shared between visitors, and personal details are masked
before the data reaches the database, so no later query can reveal them.
"""
import csv
import io
import re

import duckdb
import pandas as pd

from .data import harden, run_timed
from .guard import _email, _phone

TABLE = "your_data"
MAX_ROWS, MAX_COLUMNS = 200_000, 100
PII_NAME = re.compile(r"(^|_)(e_?mail|phone|mobile|tel|ssn|passport|iban|date_of_birth|dob|address)(_|$)")
ID_NAME = re.compile(r"(^|_)(id|key|code|zip|postcode|number|no)$")


class UploadError(Exception):
    """A problem the visitor can fix, in plain English."""


def read_csv(raw):
    if not raw.strip():
        raise UploadError("The file is empty.")
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise UploadError("The file isn't readable text. Export it as CSV (UTF-8) and try again.")
    if "\x00" in text:
        raise UploadError("This looks like a spreadsheet or binary file. Export it as CSV and try again.")
    try:
        sep = csv.Sniffer().sniff(text[:20_000].split("\n", 1)[0], delimiters=",;\t|").delimiter
    except csv.Error:
        sep = ","
    try:
        df = pd.read_csv(io.StringIO(text), sep=sep, nrows=MAX_ROWS + 1, low_memory=False)
    except Exception as e:
        raise UploadError(f"The file couldn't be read as CSV: {str(e).splitlines()[0]}") from e
    if df.empty:
        raise UploadError("The file has a header but no rows.")
    if len(df) > MAX_ROWS or df.shape[1] > MAX_COLUMNS:
        raise UploadError(f"The limit is {MAX_ROWS:,} rows and {MAX_COLUMNS} columns for this shared app.")
    return df


def _names(columns):
    """Safe, unique SQL names: 'Total Amount ($)' becomes total_amount."""
    out = []
    for i, c in enumerate(columns):
        base = re.sub(r"[^a-z0-9]+", "_", str(c).lower()).strip("_") or f"column_{i + 1}"
        base = f"c_{base}" if base[0].isdigit() else base
        name, n = base, 2
        while name in out:
            name, n = f"{base}_{n}", n + 1
        out.append(name)
    return out


def _is_text(s):
    return pd.api.types.is_object_dtype(s) or pd.api.types.is_string_dtype(s)


def _typed(s):
    """Turn text that is really money, percentages or dates into proper types."""
    if not _is_text(s):
        return s
    text = s.dropna().astype(str).str.strip()
    if text.empty:
        return s
    if text.str.fullmatch(r"-?[$€£]?\s?-?[\d,]*\.?\d+\s?%?").mean() > 0.95 and not text.str.fullmatch(r"0\d+").any():
        return pd.to_numeric(s.astype(str).str.replace(r"[$€£,%\s]", "", regex=True), errors="coerce")
    if text.str.contains(r"\d{1,4}[-/. ]\w{1,9}[-/. ]\d{1,4}").mean() > 0.95:
        parsed = pd.to_datetime(s, errors="coerce", format="mixed")
        if parsed.notna().sum() >= 0.95 * len(text):
            return parsed.dt.tz_localize(None) if parsed.dt.tz is not None else parsed
    return s


def _looks_personal(name, s):
    if PII_NAME.search(name):
        return True
    if not _is_text(s):
        return False
    sample = s.dropna().astype(str).head(500)
    return len(sample) > 0 and sample.map(lambda v: bool(_email.search(v) or _phone.fullmatch(v.strip()))).mean() > 0.3


def _mask(v):
    if pd.isna(v):
        return None
    v = str(v)
    return "****@" + v.split("@", 1)[1] if _email.fullmatch(v.strip()) else "****"


def prepare(raw):
    """Returns (clean dataframe, masked column names, number of duplicate rows)."""
    df = read_csv(raw)
    df.columns = _names(df.columns)
    duplicates = int(df.duplicated().sum())
    masked = []
    for c in df:
        typed = _typed(df[c])  # first, because a date like 2026-01-04 also looks like a phone number
        if _looks_personal(c, typed):
            masked.append(c)
            typed = df[c].map(_mask).astype("object")
        df[c] = typed
    return df, masked, duplicates


def connect(df):
    con = duckdb.connect(":memory:")
    con.register("tmp_df", df)
    con.execute(f"CREATE TABLE {TABLE} AS SELECT * FROM tmp_df")
    con.unregister("tmp_df")
    harden(con)
    return con


def query(con, sql):
    return run_timed(con.cursor(), sql)


def profile(df, masked):
    rows = []
    for c in df:
        s = df[c]
        kind = ("Personal (masked)" if c in masked else "Date" if pd.api.types.is_datetime64_any_dtype(s)
                else "Yes/no" if pd.api.types.is_bool_dtype(s) else "Number" if pd.api.types.is_numeric_dtype(s) else "Text")
        example = s.dropna().iloc[0] if s.notna().any() else ""
        rows.append({"Column": c, "Type": kind, "Filled": 100 * s.notna().mean(), "Distinct values": s.nunique(),
                     "Example": f"{example:%Y-%m-%d}" if kind == "Date" and example != "" else str(example)[:60]})
    return pd.DataFrame(rows)


def roles(df, masked):
    """Which columns can be measured, split by, or used as a timeline."""
    usable = [c for c in df if c not in masked]
    dates = [c for c in usable if pd.api.types.is_datetime64_any_dtype(df[c]) and df[c].nunique() > 1]
    numbers = [c for c in usable if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
               and not ID_NAME.search(c) and df[c].nunique() > 1]
    groups = [c for c in usable if c not in dates and 2 <= df[c].nunique() <= 50 and (c not in numbers or df[c].nunique() <= 12)]
    # Money-like columns first: they are usually what people want to see
    numbers.sort(key=lambda c: not re.search(r"revenue|sales|amount|total|price|cost|value", c))
    return dates, numbers, groups


def build_sql(measure, how, by, grain=None):
    """The chart builder's SQL. Every name comes from the cleaned column list."""
    value = "COUNT(*)" if how == "Count" else f'ROUND({ {"Total": "SUM", "Average": "AVG"}[how] }("{measure}"), 2)'
    name = "row_count" if how == "Count" else f"{ {'Total': 'total', 'Average': 'avg'}[how] }_{measure}"
    x = f"DATE_TRUNC('{grain}', \"{by}\")" if grain else f'"{by}"'
    order = "1" if grain else f'"{name}" DESC'
    return f'SELECT {x} AS "{by}", {value} AS "{name}"\nFROM {TABLE}\nWHERE "{by}" IS NOT NULL\nGROUP BY 1\nORDER BY {order}' + ("" if grain else "\nLIMIT 25")


def context(df, masked):
    """Schema for the AI: names, types and category values. Never rows, never masked columns."""
    _, _, groups = roles(df, masked)
    lines = ["Tables (DuckDB SQL):", f"- {TABLE}: data uploaded by the user."]
    for c in df:
        if c not in masked:
            vals = f", values such as {', '.join(map(str, df[c].dropna().unique()[:8]))}" if c in groups and _is_text(df[c]) else ""
            lines.append(f"    {c}: {df[c].dtype}{vals}")
    return "\n".join(lines)


SAMPLE = """Invoice Date,Client,Contact Email,Service,Region,Hours,Amount
""" + "\n".join(
    f"2026-{m:02d}-{d:02d},{client},{client.split()[0].lower()}@example.com,{service},{region},{hours},\"${hours * rate:,.2f}\""
    for m in range(1, 13)
    for i, (d, client, service, region, rate) in enumerate((
        (4, "Northwind Foods", "Consulting", "Europe", 150), (9, "Bluebird Clinic", "Support", "Americas", 95),
        (15, "Harbor Logistics", "Data engineering", "Europe", 175), (21, "Juniper Hotels", "Training", "Asia", 120),
        (26, "Bluebird Clinic", "Consulting", "Americas", 150)))
    for hours in [8 + (m * 7 + i * 11) % 30])
