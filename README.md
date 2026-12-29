# Clarity: a governed AI analyst for your data warehouse

Ask a business question in plain English and get a chart, a short summary and the exact SQL behind it, inside guardrails a data team can trust.

**Live demo:** https://clarity-arshia.streamlit.app

[![tests](https://github.com/arshia-shaik/clarity/actions/workflows/tests.yml/badge.svg)](https://github.com/arshia-shaik/clarity/actions/workflows/tests.yml)

![Ask your data](docs/screenshot.png)

| Finds problems by itself | Bring your own file |
|---|---|
| ![Insights](docs/insights.png) | ![Your data](docs/your-data.png) |
| **Interactive dashboard, light and dark** | **One query, three roles** |
| ![Dashboard](docs/dashboard.png) | ![Compare roles](docs/compare-roles.png) |

## Why

Business users want answers from the warehouse without writing SQL. Letting an AI loose on company data raises three questions: **is the answer right, who is allowed to see what, and what does it cost?** Clarity answers all three with deterministic code around the model.

> The model drafts, deterministic code checks it, and governance is enforced by the data layer, not by trusting the AI.

## Features

- **From problem to decision:** the home page opens with the biggest problem Clarity found by itself and what it cost, then four steps: see what happened, find out why, decide what to do, share it.
- **Ask your data:** plain-English questions → chart, answer, SQL, CSV download.
- **AI analyst:** ask *why*. Claude plans several queries, each one passes the same guardrails, and the answer is withheld if it contains a number the results don't.
- **My board:** pin any answer to a live board. It stores questions, not results, so it re-runs with the viewer's own access. Share it by link, or ask Claude for a fact-checked briefing on the whole board.
- **What if:** replay the year's real orders with fewer returns, fewer cancellations, different prices or without the October dip, or work backwards from a revenue target.
- **Your data:** drop in any CSV or Excel file. In seconds Clarity cleans it, masks likely personal details, picks what to measure, builds a dashboard and reports what stands out: a store that broke away from its peers, a channel that scores badly, a mix that is slowly shifting. Then ask Claude why. There is also a chart builder and guarded SQL. Each file lives in its own in-memory database for one session.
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
- **Streamlit X-ray:** a sidebar switch that shows how Streamlit ran each page: whether the whole app or one fragment reran and why, what came from the cache, session state, and the code.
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
| Clean layer (dedupe) | `base.orders_clean` view | `RAW.ORDERS_CLEAN` dynamic table with `QUALIFY` |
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
clarity/board.py          # pinned questions, ready-made boards, share links
clarity/whatif.py         # the what-if arithmetic
clarity/upload.py         # bring-your-own CSV or Excel: cleaning, masking, isolation
clarity/autopilot.py      # works out what matters in any uploaded file, without AI
clarity/style.py          # the small amount of CSS the theme can't express
clarity/charts.py         # Altair charts and table formatting
clarity/snowflake_io.py   # optional live Snowflake connection
clarity/xray.py           # the Streamlit X-ray panel
clarity/journey.py        # the Snowflake page: one question, three people
tests/                    # attack cases, every vetted query per role, headless app runs
setup_snowflake.py        # keys, data load and access checks for live mode
snowflake/setup.sql       # Snowflake warehouse, tables, roles, policies, service user
samples/                  # a messy CSV to try on the Your data page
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

## Optional: switch on Claude

Create a key at [platform.claude.com](https://platform.claude.com), set a monthly spend limit there, then add `ANTHROPIC_API_KEY` to the app's secrets. The app adds its own caps: 40 calls per visitor session and 300 a day across all visitors (`AI_CALL_LIMIT`, `AI_DAILY_LIMIT`).

## Optional: live Snowflake mode

1. Start a Snowflake trial and choose the **Enterprise** edition (masking and row access policies need it).
2. `python setup_snowflake.py keys MYORG-MYACCOUNT` creates a key pair, the app's secrets, and `snowflake/setup_ready.sql` with your public key filled in.
3. Paste `setup_ready.sql` into a Snowsight SQL file and run all of it.
4. `python setup_snowflake.py load` loads the demo data, then checks that every role sees exactly what it should.
5. In Snowsight, run `REVOKE ROLE CLARITY_LOADER FROM USER CLARITY_APP;` so the app is read-only.
6. Copy the `[snowflake]` section of `.streamlit/secrets.toml` into the deployed app's secrets.

In the app, open **Snowflake → Watch it happen live**, then switch the sidebar engine to **Snowflake (live)**.

## Running it for real users

In place: a 5-second limit on every query, a memory cap, no file or network access from the database, upload size limits, per-session isolation of uploads, errors logged but not shown to visitors, an AI call budget, and tests on every push.

Needed before real company data goes in: a real login. The role picker is a demo control, so anyone can choose any role. Streamlit's `st.login` (OpenID Connect) would map each signed-in person to a role. Also a persistent audit log and a private deployment.

## Limitations

- The demo data is synthetic.
- Personal-detail detection in uploads is pattern-based and can miss things.
- Automated tests run live Snowflake mode against a stand-in. `python setup_snowflake.py load` checks a real account.
- What if is a replay with your assumptions, not a forecast. Effects are calculated separately and added up.
- A board lives in its link or browser session. Questions written by AI aren't included in the link.
- Regex redaction is pattern-based, not a named-entity model.
- Question matching is keyword-based. It recognises a fixed list of filters and dimensions, so unusual phrasing can still be missed.
- The injection check is deliberately strict: it refuses genuine questions containing words like "drop" or "update".
- The audit log is per session; a production build would write it to a table.

## Next steps

- Persist the audit log to Snowflake.
- Use Cortex Analyst with a semantic view as an alternative SQL engine.
- Deploy as Streamlit in Snowflake for internal clients.
- Add an evaluation set of questions with known answers, run in CI.
