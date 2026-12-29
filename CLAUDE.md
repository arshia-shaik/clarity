# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is
Clarity is a Streamlit app: a governed AI analyst over a retail data warehouse. Users ask plain-English questions; the app returns a chart, a summary and the SQL. It's a portfolio demo for a data consultancy that builds Streamlit + Snowflake solutions, so **reliability of the public demo matters more than features**.

## Run
```bash
pip install -r requirements.txt
streamlit run streamlit_app.py
```
Quick test without a browser:
```bash
python -c "from streamlit.testing.v1 import AppTest; at=AppTest.from_file('streamlit_app.py', default_timeout=60).run(); print(at.exception)"
```

## Architecture
- `streamlit_app.py`: pages (Ask, My board, AI analyst, Insights, What if, Your data, Dashboard, Compare roles, SQL lab, Data quality, Governance & cost, Snowflake, How it works) and `answer()`, the request pipeline.
- `clarity/data.py`: generates synthetic data (seed 42) into in-memory DuckDB. Base tables in schema `base`; one schema of views per role (`exec`, `west`, `steward`) applies masking and row filters. `run_query()` sets the schema per request.
- `clarity/semantic.py`: table and metric definitions, plus `LIBRARY` of vetted questions with reviewed SQL. `match_library()` routes questions.
- `clarity/insights.py`: peer-comparison anomaly scan, plain-language explanations and the HTML briefing. No AI.
- `clarity/board.py`: pinned questions and share links. A board stores questions, never results; links carry reviewed questions only, never SQL.
- `clarity/whatif.py`: what-if arithmetic on real orders. A replay, not a forecast: keep that wording.
- `clarity/autopilot.py`: reads any uploaded file: picks date, measure and dimensions, then finds breaks, score gaps and mix shifts. No AI. `test_random_data_stays_quiet` guards against false alarms: keep it passing.
- `clarity/upload.py`: visitor CSV and Excel files. Mask before loading; one in-memory DuckDB per session, never the shared one.
- `clarity/style.py` and `.streamlit/config.toml`: look and feel. Prefer theme options over CSS; check light and dark.
- `clarity/charts.py`: Altair charts and `table()` formatting. Use these rather than `st.bar_chart` / `st.line_chart`.
- `clarity/guard.py`: deterministic guardrails. `validate_sql()` uses sqlglot: one SELECT, tables in `ALLOWED_TABLES`, no schema-qualified tables, blocked functions, PII columns, adds `LIMIT`. `grounding_check()` verifies numbers in AI summaries.
- `clarity/ai.py`: Claude calls (SQL as JSON, summaries, and `investigate()`, the analyst's tool loop). Use `for_model()` for any data sent to Claude. Every call goes through `spend_ai()`. Model from secrets `CLAUDE_MODEL`.
- `clarity/xray.py`: the Streamlit X-ray (sidebar switch, off by default). Use `@xray.cached(st.cache_data(...))` for new caches, `@xray.watch` under `@st.fragment`, and add new pages to the map at the end of `streamlit_app.py`.
- `clarity/journey.py`: visuals for the Snowflake page (one question asked as three roles). Written for end users: no setup scripts or jargon there.
- `clarity/snowflake_io.py`: optional live Snowflake via key-pair auth; `USE ROLE` per request.
- `setup_snowflake.py`: creates keys, loads the demo data into Snowflake and checks each role.
- `snowflake/setup.sql`: Snowflake objects, roles, masking and row access policies.

## Rules for changes
- **Never weaken a guardrail** in `guard.py` to make a query pass. Fix the SQL or the library instead.
- **Every new vetted question** goes in `LIBRARY` with portable SQL (works in DuckDB and Snowflake: `DATE_TRUNC`, `EXTRACT`, `CASE`, `NULLIF`, `ROUND`; no `strftime`).
- **Each `LIBRARY` item lists `covers`**: the filters and dimensions its SQL handles. `match_library()` refuses a match if the question mentions anything else.
- **Run `pytest` after every change** (`tests/`).
- **The app must work with no secrets** (library mode). Guard every optional feature.
- **Use metric definitions from `METRICS`**; revenue is completed orders only.
- **Page errors are hidden from visitors** by `survive_outage()`. Set `CLARITY_DEBUG=1` (the tests do) to see them.
- **No real data, no secrets in git.** `secrets.toml` and keys are git-ignored.
- Use `width="stretch"` instead of the deprecated `use_container_width`.
- Keep the UI polished and readable; teal `#1f6f78` is the accent colour (`#4fb3bf` in dark mode).

## Good next tasks
1. Persist the audit log to a DuckDB table (and a Snowflake table in live mode).
2. Add an "Explain this chart" button using the fact-checked summary path.
3. Add a Cortex Analyst option on the Snowflake page.
