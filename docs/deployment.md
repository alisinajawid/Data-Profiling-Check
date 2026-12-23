# Deployment (A9)

Three parts: the website on Vercel, the API as a container, and Supabase for sign-in and the
database (already set up). Each step that signs in to a provider is done by the project owner.

## 1. Database (Supabase)

From `backend/`, with `DATABASE_URL` pointing at Supabase:

```bash
.venv/bin/python -m alembic upgrade head
```

Run it again after every release that adds a migration.

## 2. API (container)

```bash
cd backend
docker build -t tidyset-api .
docker run --rm -p 8000:8000 --env-file .env tidyset-api   # local test only
```

Host it on any container service with HTTPS (AWS Lightsail containers or App Runner, Render,
Fly.io). Set these environment variables in the host's settings, not in the image:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` (refuses `AUTH_MODE=dev`) |
| `AUTH_MODE` | `supabase` |
| `SUPABASE_URL` | the project URL |
| `DATABASE_URL` | Supabase session pooler connection string |
| `CORS_ORIGINS` | the Vercel address, e.g. `https://your-app.vercel.app` |
| `LLM_CHAIN`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` | AI providers (optional) |
| `AI_DAILY_LIMIT` | AI requests per user per 24 h (default 50; 0 = no limit) |
| `MAX_UPLOAD_MB`, `DATASET_TTL_HOURS` | upload size and how long working copies are kept |

Working copies of uploads live in `/data` inside the container. On a host without a disk they
disappear on restart; reports stay in the database. Health check: `GET /api/health`.

## 3. Website (Vercel)

Import the repository, set the root directory to `frontend`, and set:

| Variable | Value |
|---|---|
| `BACKEND_URL` | the API's HTTPS address (the site forwards `/api` to it) |
| `NEXT_PUBLIC_API_BASE_URL` | `/api` |
| `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | from Supabase -> Project Settings -> API |
| `NEXT_PUBLIC_MAX_UPLOAD_MB` | same as the API's `MAX_UPLOAD_MB` |

In Supabase -> Authentication -> URL configuration, add the Vercel address as the site URL.

## Limits that protect the free tiers

- AI: `AI_DAILY_LIMIT` per user per day, counted over suggestions, plans, suggested rules and
  questions (429 `ai_limit_reached`); a failed provider rests for `LLM_COOLDOWN_S` seconds.
- Uploads: `MAX_UPLOAD_MB`, row and column checks on every file; working copies expire after
  `DATASET_TTL_HOURS`.
