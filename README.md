# Self-Service Data Quality Assessment Platform

Senior thesis prototype (AUCA, Computer Software Engineering). A user uploads a CSV or
Excel file and receives a dataset profile, rule-based quality findings (completeness,
uniqueness, validity, consistency), and possible numeric anomalies (IQR baseline),
each with an explanation.

## Repository layout

```
backend/        FastAPI + Pandas API
  app/
    api/        routers and endpoints
    core/       settings, logging, error handling, request middleware
    schemas/    request/response models (the API contract)
    services/   uploads, profiling, quality checks, anomaly detection
  tests/        pytest tests
frontend/       Next.js + TypeScript dashboard
evaluation/     labelled synthetic fixtures, ground truth, results (Phase 1.5)
  generate_fixtures.py   recreates fixtures/, ground_truth/ and samples/invalid/
  configs/               the settings (AnalysisConfig) used for each fixture
docs/           API contract (api-contract.md), JSON examples, thesis notes
```

## Requirements

- Python 3.10 or newer (`python3 --version`)
- Node.js 20.9 or newer, with npm (`node --version`)
- PostgreSQL (from Phase 7)

All commands below start in the **`Coding`** folder (the one that contains this README).
The backend and frontend each need their own terminal window.

## Run the backend

### First time only: create the virtual environment

```bash
cd backend
python3 -m venv .venv               # creates backend/.venv
source .venv/bin/activate           # prompt now starts with (.venv)
python -m pip install -r requirements.txt
cp .env.example .env                # local settings; edit if needed
```

### Every time

```bash
cd backend
source .venv/bin/activate
python -m uvicorn app.main:app --reload
```

- Health check: http://localhost:8000/api/health
- API docs: http://localhost:8000/docs
- Tests (with the environment activated, inside `backend`): `python -m pytest`
- Stop the server with `Ctrl+C`; leave the environment with `deactivate`.

`python -m uvicorn` and `python -m pytest` always use the Python of the active
environment, so they keep working even if a script in `.venv/bin` is out of date.

### Troubleshooting the virtual environment

A virtual environment stores its full folder path. **If the project folder is moved or
renamed, the old `.venv` stops working**, with errors such as
`.venv/bin/uvicorn: … python3.12: No such file or directory`.
Running `python3 -m venv .venv` again does not repair it. Delete it and create it again:

```bash
cd backend
deactivate 2>/dev/null              # leave any active environment first
rm -rf .venv
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Use only `backend/.venv`. If an older `.venv` exists directly in `Coding`, you can delete it.

### Settings

Settings are read from environment variables or `backend/.env`
(see `backend/.env.example`): `ENVIRONMENT`, `LOG_LEVEL`, `LOG_FORMAT` (text or json),
`CORS_ORIGINS` (comma-separated), `MAX_UPLOAD_MB`, and `DATABASE_URL` (from Phase 7).

## Try an upload

With both servers running, open http://localhost:3000 and upload
`evaluation/fixtures/quality_records.csv` (or `.xlsx`). Open "Quality rules" and click
"Load the rules for quality_records" to run the full set of checks. The files in
`evaluation/samples/invalid/` show each error message. From a terminal:

```bash
curl -F "file=@evaluation/fixtures/quality_records.csv" http://localhost:8000/api/analyses

# with the evaluation rules
curl -F "file=@evaluation/fixtures/quality_records.csv" \
     -F "config=<evaluation/configs/quality_records.json" http://localhost:8000/api/analyses
```

To regenerate the sample files: `python evaluation/generate_fixtures.py`
(from the `Coding` folder, with the backend environment active).

## Accounts and database (A1)

Without any setup the app runs in **dev mode**: no sign-in, a local SQLite database
(`backend/dev.db`) and one dev user. To use real accounts:

1. **Supabase project** (a new one for this app): copy the Project URL, the publishable
   (anon) key, and the database "Session pooler" connection string.
2. **Google sign-in:** create an OAuth client in Google Cloud and enter its client ID and
   secret under Supabase → Authentication → Sign In / Providers → Google.
3. **Email links through Resend:** create a Resend API key and verify a sending domain,
   then enter Resend's SMTP details under Supabase → Authentication → Emails → SMTP settings.
4. Supabase → Authentication → URL Configuration: add `http://localhost:3000` (and later
   the Vercel address) to the redirect URLs.
5. `backend/.env`: `AUTH_MODE=supabase`, `SUPABASE_URL=…`, `DATABASE_URL=…`, then create the tables:
   ```bash
   cd backend && source .venv/bin/activate
   python -m pip install -r requirements.txt
   python -m alembic upgrade head
   ```
   Run `python -m alembic upgrade head` again whenever a new migration is added
   (A2 adds `0003`, the table of applied cleaning steps; A3 adds `0004`, the recommendations; A4 adds `0005`, the log of AI calls; A5 adds `0006`, the AI runs and their guardrail results).
6. `frontend/.env.local`: `NEXT_PUBLIC_SUPABASE_URL=…`, `NEXT_PUBLIC_SUPABASE_ANON_KEY=…`,
   then `npm install` and restart both servers.

Keys and passwords go only in the two `.env` files, which git ignores.

## AI providers (A4)

AI is optional: with no keys the product works with the rule-based suggestions only.

1. Create free keys at Groq, Google AI Studio (Gemini) and OpenRouter.
2. Put them **only** in `backend/.env` (never in chat, never in the frontend, never in git):
   ```
   LLM_CHAIN=groq,gemini,openrouter
   GROQ_API_KEY=...
   GEMINI_API_KEY=...
   OPENROUTER_API_KEY=...
   ```
   The order is the preference order. Free tiers change models often: if a provider reports
   `bad_request`, check the model name in its dashboard and set `GROQ_MODEL`, `GEMINI_MODEL` or
   `OPENROUTER_MODEL`. `ollama` (a model on your own computer, no key) can be added to the chain.
3. Test each key: `python scripts/check_ai.py` (prints OK or the reason, never the key).
4. Signed in, `GET /api/ai/status` shows what is ready and your usage; `POST /api/ai/ping` sends a tiny test.

For offline development use `LLM_CHAIN=fake`. Real calls record the provider, model and prompt
version in the `llm_calls` table, never the prompt or answer text.

## AI recommendations and guardrails (A5)

On the **Clean** tab, **Ask AI** sends the model a masked summary of the findings (column names,
types, counts, value shapes and masked examples, never the file). The model proposes steps from
the operation registry; `backend/app/services/ai_guardrails.py` checks every suggestion with code
and the real data before anyone sees it: real finding, allowed operation, valid parameters,
existing columns, only the finding's columns, suitable column type, no invented values, runs and
changes something, never removes more than half of the rows. Suggestions that pass appear marked
**AI** next to the rule-based ones and go through the same preview → approve → apply flow;
blocked ones are listed with the reason. If no provider answers, the rule-based suggestions are
shown. Each AI suggestion records the provider, model and prompt version.

Guardrail evaluation (E3, offline, about 40 cases including prompt injection in cells and provider
failures):

```bash
cd backend
python ../evaluation/evaluate_guardrails.py   # writes evaluation/results/guardrails.csv
```

The same cases run in `pytest`, so a change that weakens a guardrail fails the tests.

## Plain-language commands, export and recipes (A6, A8)

On the **Clean** tab, say what you want ("remove the empty rows and make all dates YYYY-MM-DD").
The model only proposes steps; code checks them and you approve the preview. The plan is requested
in JSON mode and validated by the backend (provider tool calling is not used). Without a provider
key, `LLM_CHAIN=fake` gives an offline demo that matches a few keywords and is not a language model.

The **Data** tab downloads any current version as CSV or XLSX. **History** saves the applied steps
as a recipe, which the Clean tab of a later upload can preview and apply.

Recipes need one new table: run `alembic upgrade head` in `backend/` (migration 0007).

## Suggested rules, questions and limits (A7, A9)

On the **Quality** tab, **Suggest rules with AI** fills the rules box with rules that code has
checked against the table (existing columns, numbers only for ranges, known date formats); the
ones left out are listed with the reason. Nothing runs until you check again. The **Overview**
tab has **Ask about this data**, answered from a summary of the checks, never the rows.

Each user gets `AI_DAILY_LIMIT` AI requests per 24 hours (default 50). Deployment steps are in
[docs/deployment.md](docs/deployment.md).

## Evaluation (A10)

From `Coding/`:

```bash
backend/.venv/bin/python -m evaluation.run
```

Runs E1 (issue detection), E2 (planning, offline models only), E3 (guardrails), E5
(transformations), E6 (before and after) and E7 (performance) and writes `evaluation/results/`.
For E2 on real models set the keys in `backend/.env`, then add
`--experiment e2 --models groq,gemini`. In E2, `reference` only checks that the hand-written plans
are valid and `fake` is the keyword demo: neither is a model result. E6 counts fewer rule
violations, which does not show that the data is factually correct.

## API contract

Request and response formats are defined in `backend/app/schemas/`, mirrored in
`frontend/src/lib/types.ts`, and described in `docs/api-contract.md`.
Every error has the shape `{"error": {"code", "message", "details", "request_id"}}`,
and every response carries an `X-Request-ID` header that also appears in the server log.

## Deployment plan

- Frontend: Vercel (Hobby)
- Backend: AWS (Lightsail or Lambda), HTTPS required
- Database: Supabase PostgreSQL (report results only; raw uploads are never stored)

## Run the frontend

In a second terminal, starting in the `Coding` folder:

```bash
cd frontend
cp .env.example .env.local          # first time only
npm install                         # first time, and after package.json changes
npm run dev
```

Open http://localhost:3000. With the backend running, the "Backend status" panel turns
green and shows a request ID. If you move or rename the project folder, delete
`frontend/node_modules` and `frontend/.next`, then run `npm install` again.

## Status

- [x] Day 1 — specification, dataset and evaluation plan, comparable tools
- [x] Phase 2.1 — repository and folder structure
- [x] Phase 2.2 — FastAPI backend and Next.js frontend skeletons
- [x] Phase 2.3 — frontend calls the backend health check
- [x] Phase 2.4 — API request/response formats
- [x] Phase 2.5 — configuration, logging, error handling
- [x] Day 3 — safe CSV and Excel upload (`POST /api/analyses`)
- [x] Phase 4.1–4.2 — row/column counts and column type inference (with reasons)
- [x] Phase 4.3–4.4 — numeric statistics and the full profile response
- [x] Day 5 — data quality checks with evidence (finds all 5 labelled issues, no false positives)
- [x] Day 6 — anomaly detection: IQR baseline + optional Isolation Forest (both find all 3 injected anomalies)
- [x] A1 — accounts, workspaces, database, dataset sessions with versions and expiry
- [x] A2 — transformation engine: 10 operations, preview, approval, apply with version check, new versions
- [x] A3 — rule-based recommendations: findings → proposed steps with explanation and risks, approval required
- [x] A4 — LLM provider layer: one call path for every AI task, fallback chain, prompt templates, tracing
- [x] UI redesign — landing page, sign-in page, sidebar app, dataset pages with tabs (Overview, Data, Quality, Anomalies, Clean, History), problem map and charts
- [x] A5 — AI recommendations with a guardrail validator (37 E3 cases: 0 unsafe suggestions shown, all failures fall back)
- [x] A6 — plain-language commands: request → checked plan → preview → approval
- [x] A7 — AI-suggested rules and questions about the data
- [x] A8 — export (CSV, XLSX, formula-injection protection) and recipes
- [ ] A9 — daily AI limit and deployment files done; hosting not set up yet
- [ ] A10 — evaluation runner and offline experiments done; real-model E2, E4 and review of the cases still open
