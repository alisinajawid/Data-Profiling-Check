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
  configs/               the rules (AnalysisConfig) used for each fixture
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
- [ ] Day 6 — anomaly detection
