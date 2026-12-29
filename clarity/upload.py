"""Bring your own CSV or Excel file. Each upload lives in its own in-memory database for one browser session.

Nothing is written to disk or shared between visitors, and personal details are masked
before the data reaches the database, so no later query can reveal them.
"""
import csv
import io
import re
import zipfile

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


def read_excel(raw):
    """The sheet with the most rows, starting from its real header even if there are title rows above it."""
    try:
        if sum(f.file_size for f in zipfile.ZipFile(io.BytesIO(raw)).infolist()) > 300_000_000:
            raise UploadError("This workbook is too large for this shared app.")
        sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, nrows=MAX_ROWS + 20, engine="openpyxl")
    except UploadError:
        raise
    except Exception as e:
        raise UploadError("This Excel file couldn't be opened. Save it again as .xlsx or CSV and try again.") from e
    df = max(sheets.values(), key=len).dropna(how="all").dropna(how="all", axis=1)
    if len(df) < 2:
        raise UploadError("No sheet in this workbook has a header and rows.")
    filled = df.head(15).notna().sum(axis=1)
    top = int((filled >= 0.8 * filled.max()).to_numpy().argmax())
    header, df = df.iloc[top], df.iloc[top + 1:]
    df.columns = ["" if pd.isna(h) else str(h) for h in header]
    return df.reset_index(drop=True).infer_objects()


def read(raw):
    if not raw.strip():
        raise UploadError("The file is empty.")
    df = read_excel(raw) if raw[:4] == b"PK\x03\x04" else read_csv(raw)
    if df.empty:
        raise UploadError("The file has a header but no rows.")
    if len(df) > MAX_ROWS or df.shape[1] > MAX_COLUMNS:
        raise UploadError(f"The limit is {MAX_ROWS:,} rows and {MAX_COLUMNS} columns for this shared app.")
    return df


def read_csv(raw):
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
    df = read(raw)
    df.columns = _names(df.columns)
    duplicates = int(df.duplicated().sum())
    masked = []
    for c in df:
        typed = _typed(df[c])  # first, because a date like 2026-01-04 also looks like a phone number
        if _looks_personal(c, typed):
            masked.append(c)
            typed = df[c].map(_mask).astype("object")
        if pd.api.types.is_object_dtype(typed):  # a spreadsheet column can mix numbers, dates and text
            typed = typed.map(lambda v: None if pd.isna(v) else str(v))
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
