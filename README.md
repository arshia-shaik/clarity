# Clarity: a governed AI analyst for your data warehouse

Ask a business question in plain English and get a chart, a short summary and the exact SQL behind it, inside guardrails a data team can trust.

**Live demo:** _add your Streamlit Community Cloud link here_

[![tests](https://github.com/arshia-shaik/clarity/actions/workflows/tests.yml/badge.svg)](https://github.com/arshia-shaik/clarity/actions/workflows/tests.yml)

![Ask your data](docs/screenshot.png)

| Finds problems by itself | Bring your own CSV |
|---|---|
| ![Insights](docs/insights.png) | ![Your data](docs/your-data.png) |
| **Interactive dashboard, light and dark** | **One query, three roles** |
| ![Dashboard](docs/dashboard.png) | ![Compare roles](docs/compare-roles.png) |

## Why

Business users want answers from the warehouse without writing SQL. Letting an AI loose on company data raises three questions: **is the answer right, who is allowed to see what, and what does it cost?** Clarity answers all three with deterministic code around the model.

> The model drafts, deterministic code checks it, and governance is enforced by the data layer, not by trusting the AI.

## Features

- **Ask your data:** plain-English questions → chart, answer, SQL, CSV download.
- **Your data:** upload a CSV and get typed columns, a quality report, automatic masking of likely personal details, a chart builder and guarded SQL. Each file lives in its own in-memory database for one session.
- **Insights:** a significance test flags regions, categories, channels or segments that move differently from their peers, explains the movement, and exports a one-page briefing.
- **SQL lab:** write any SQL, or load an attack, and see what the guardrail decides.
- **Why you can trust this:** every answer shows the SQL, the tables, the business definitions applied, the role in effect, and a step-by-step trace.
- **Semantic layer:** metrics like Revenue and Return rate are defined once, so every answer uses the same definitions.
- **Role-based governance:** Executive (all regions, emails masked), Regional analyst West (row-level filter, masked), Data steward (sees PII). The same question returns different, governed results.
- **Guardrails:** prompt-injection check, PII redaction, read-only SQL validation (sqlglot), approved tables only, no PII columns unless allowed, automatic row limit.
- **Fact-checked AI summaries:** an AI summary is discarded if any number in it isn't in the query result.
- **No AI when it isn't needed:** a vetted question library answers common questions with reviewed SQL: free, instant and repeatable. Works with no API key.
- **Precise matching:** a reviewed query only answers a question if it covers every filter in it. "Revenue by region in March" never gets the full-year figure; the app offers the closest reviewed questions instead.
- **Interactive dashboard:** period, category and channel filters, KPIs against the previous period, a calendar heatmap, and click-to-drill by region.
- **Compare roles:** the same SQL run side by side as all three roles.
- **Data quality:** duplicates, missing regions, referential integrity, ranges, accepted values; answers warn when an issue affects them.
- **Governance and cost:** session audit log, AI call budget, cache, token counts.
- **Snowflake mode:** the same questions run live on Snowflake under real Snowflake roles, masking policies and row access policies.

## Architecture

```
Question
  → injection check + PII redaction
  → vetted library match?  ── yes ─┐
        └ no → Claude writes SQL from the semantic layer
  → SQL safety check (read-only, approved tables, no PII, row limit)
  → run as the user's role (governed views / Snowflake policies)
  → chart + code-written summary (+ fact-checked AI summary)
  → audit log
```

| Layer | Demo (DuckDB) | Snowflake |
|---|---|---|
| Raw data | `base.*` tables | `CLARITY.RAW` |
| Clean layer (dedupe) | `base.orders_clean` view | Dynamic table with `QUALIFY` |
| Per-role access | One schema of views per role | Masking + row access policies on `CURRENT_ROLE()` |
| Roles | Sidebar selector | `CLARITY_EXEC`, `CLARITY_WEST`, `CLARITY_STEWARD` |
| App login | n/a | Service user, key-pair auth |
| Cost control | Session AI budget, cache | XS warehouse, auto-suspend 60 s, resource monitor |

## Project structure

```
streamlit_app.py          # UI: pages, sidebar, the answer() pipeline
clarity/data.py           # synthetic data + governed DuckDB views per role + quality checks
clarity/semantic.py       # tables, metric definitions, vetted question library
clarity/guard.py          # injection, redaction, SQL validation, summary fact-check
clarity/ai.py             # Claude: SQL generation and summaries
clarity/insights.py       # anomaly scan, explanations, HTML briefing
clarity/upload.py         # bring-your-own CSV: cleaning, masking, isolation
clarity/style.py          # the small amount of CSS the theme can't express
clarity/charts.py         # Altair charts and table formatting
clarity/snowflake_io.py   # optional live Snowflake connection
tests/                    # attack cases, every vetted query per role, headless app runs
snowflake/setup.sql       # Snowflake warehouse, data, roles, policies, service user
.streamlit/config.toml    # theme
.streamlit/secrets.toml.example
```

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

Works immediately with the vetted questions. For open questions, copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and add `ANTHROPIC_API_KEY`.

## Test

```bash
pip install pytest
pytest
```

Covers SQL attack cases, every vetted query under every role, and the running app (Streamlit `AppTest`), including the AI path with Claude stubbed out.

## Streamlit features used

Light and dark themes with custom fonts in `config.toml` · `st.navigation` sections · `st.file_uploader` · `st.status` live steps · `st.tabs` · `st.cache_data` per role · `st.fragment` for partial reruns · Altair click selections with `on_select` · `st.metric` sparklines · `st.pills` and `st.segmented_control` · `st.chat_input` · button callbacks and session state · `st.cache_resource` · `column_config` · `AppTest`

## Deploy (Streamlit Community Cloud, free)

1. Push this folder to a **public GitHub repo** (secrets.toml is git-ignored).
2. Go to share.streamlit.io → **Create app** → pick the repo, branch `main`, file `streamlit_app.py`.
3. **Advanced settings → Secrets:** paste your secrets (API key, optional Snowflake section).
4. Deploy. Put the link at the top of this README.

## Optional: live Snowflake mode

1. Start a Snowflake trial (Enterprise edition).
2. Create a key pair on your machine:
   ```bash
   openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out rsa_key.p8 -nocrypt
   openssl rsa -in rsa_key.p8 -pubout -out rsa_key.pub
   ```
3. Open `snowflake/setup.sql`, paste the contents of `rsa_key.pub` (without the BEGIN/END lines, on one line) into section 8, and run the whole script as ACCOUNTADMIN.
4. Add the `[snowflake]` section to secrets with your account identifier and the contents of `rsa_key.p8`.
5. In the app, open **Snowflake → Test the connection**, then switch the sidebar engine to **Snowflake (live)**.

## Running it for real users

In place: a 5-second limit on every query, a memory cap, no file or network access from the database, upload size limits, per-session isolation of uploads, errors logged but not shown to visitors, an AI call budget, and tests on every push.

Needed before real company data goes in: a real login. The role picker is a demo control, so anyone can choose any role. Streamlit's `st.login` (OpenID Connect) would map each signed-in person to a role. Also a persistent audit log and a private deployment.

## Limitations

- The demo data is synthetic.
- Personal-detail detection in uploads is pattern-based and can miss things.
- The Snowflake script generates its own data, so numbers differ from the demo.
- Regex redaction is pattern-based, not a named-entity model.
- Question matching is keyword-based. It recognises a fixed list of filters and dimensions, so unusual phrasing can still be missed.
- The injection check is deliberately strict: it refuses genuine questions containing words like "drop" or "update".
- The audit log is per session; a production build would write it to a table.

## Next steps

- Persist the audit log to Snowflake.
- Use Cortex Analyst with a semantic view as an alternative SQL engine.
- Deploy as Streamlit in Snowflake for internal clients.
- Add an evaluation set of questions with known answers, run in CI.
