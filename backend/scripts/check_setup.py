"""Check the A1 setup (Supabase database, sign-in keys, email links) from this computer.

Run from the backend folder with the virtual environment active:

    python scripts/check_setup.py                        # checks only
    python scripts/check_setup.py --migrate              # also create/update the tables
    python scripts/check_setup.py --send-link you@x.com  # also send a sign-in link

It never prints passwords or keys.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import Settings  # noqa: E402

OK, FAIL, INFO = "  ✅", "  ❌", "  ℹ️ "
problems = 0


def fail(message: str) -> None:
    global problems
    problems += 1
    print(f"{FAIL} {message}")


def frontend_env() -> dict[str, str]:
    """NEXT_PUBLIC_* values from frontend/.env.local or frontend/.env."""
    values: dict[str, str] = {}
    for name in (".env", ".env.local"):  # .env.local wins, as in Next.js
        path = BACKEND.parent / "frontend" / name
        if path.exists():
            for line in path.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    values[key.strip()] = value.strip().strip("\"'")
    return values


def check_settings() -> Settings | None:
    print("\n1. backend/.env")
    try:
        settings = Settings()
    except Exception as exc:  # noqa: BLE001
        fail(f"backend/.env does not load: {exc}")
        return None
    print(f"{OK} loads (AUTH_MODE={settings.auth_mode}, ENVIRONMENT={settings.environment})")
    if settings.database_url is None:
        fail("DATABASE_URL is not set (the app would use local SQLite)")
    if not settings.supabase_url:
        fail("SUPABASE_URL is not set")
    if settings.auth_mode != "supabase":
        print(f"{INFO} AUTH_MODE is still 'dev': switch to 'supabase' once everything below passes")
    return settings


def check_database(settings: Settings, migrate: bool) -> None:
    print("\n2. Database")
    if settings.database_url is None:
        return
    url = settings.sqlalchemy_url
    if ":6543/" in url or "pgbouncer" in url:
        fail("use the Session pooler (port 5432) without '?pgbouncer=true'")
    try:
        engine = create_engine(url, connect_args={"connect_timeout": 10})
        with engine.connect() as connection:
            connection.execute(text("select 1"))
        print(f"{OK} connected to {engine.url.host}")
    except Exception as exc:  # noqa: BLE001
        message = str(exc).splitlines()[0]
        fail(f"cannot connect: {message}")
        if "password authentication failed" in message:
            print(f"{INFO} check the password; remove any [ ] around it; special characters must be URL-encoded")
        return
    if migrate:
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND, capture_output=True, text=True,
        )
        if result.returncode:
            fail("alembic upgrade head failed:\n" + result.stderr[-800:])
            return
        print(f"{OK} migrations applied")
    with engine.connect() as connection:
        tables = {row[0] for row in connection.execute(text(
            "select tablename from pg_tables where schemaname = 'public'"))}
        expected = {
            "workspaces",
            "datasets",
            "dataset_versions",
            "analyses",
            "transformation_steps",
            "recommendations",
            "llm_calls",
            "ai_runs",
        }
        if expected <= tables:
            rls = dict(connection.execute(text(
                "select relname, relrowsecurity from pg_class where relname = any(:names)"),
                {"names": list(expected)}).all())
            print(f"{OK} tables exist; row-level security on: {all(rls.values())}")
        else:
            fail(f"missing tables {sorted(expected - tables)}: run with --migrate")


def check_auth(settings: Settings, env: dict[str, str], send_to: str | None) -> None:
    print("\n3. Supabase sign-in")
    url = (settings.supabase_url or "").rstrip("/")
    anon = env.get("NEXT_PUBLIC_SUPABASE_ANON_KEY", "")
    if env.get("NEXT_PUBLIC_SUPABASE_URL", "").rstrip("/") != url:
        fail("NEXT_PUBLIC_SUPABASE_URL (frontend) differs from SUPABASE_URL (backend)")
    if not anon:
        fail("NEXT_PUBLIC_SUPABASE_ANON_KEY is empty in the frontend env file")
        return
    with httpx.Client(timeout=20) as client:
        keys = client.get(f"{url}/auth/v1/.well-known/jwks.json").json().get("keys", [])
        if keys:
            print(f"{OK} signing keys published: {[k.get('alg') for k in keys]} (backend needs only SUPABASE_URL)")
        else:
            print(f"{INFO} no public signing keys: this project signs with the legacy secret,")
            print(f"{INFO} so add SUPABASE_JWT_SECRET (Project Settings -> JWT Keys -> legacy secret) to backend/.env")

        response = client.get(f"{url}/auth/v1/settings", headers={"apikey": anon})
        if response.status_code != 200:
            fail(f"auth settings: HTTP {response.status_code}; is the anon key from this project?")
            return
        auth = response.json()
        external = auth.get("external", {})
        (print(f"{OK} email sign-in enabled") if external.get("email") else fail("email sign-in is disabled"))
        (print(f"{OK} Google sign-in enabled") if external.get("google")
         else fail("Google is not enabled: Authentication -> Sign In / Providers -> Google"))
        if auth.get("disable_signup"):
            fail("new sign-ups are disabled, so new users cannot get an account")

        if send_to:
            sent = client.post(
                f"{url}/auth/v1/otp",
                params={"redirect_to": "http://localhost:3000"},
                headers={"apikey": anon, "Content-Type": "application/json"},
                json={"email": send_to, "create_user": True},
            )
            if sent.status_code == 200:
                print(f"{OK} sign-in link sent to {send_to}: check the inbox (and spam)")
            else:
                detail = sent.json().get("msg") or sent.json().get("error_description") or sent.text[:200]
                fail(f"sending the link failed (HTTP {sent.status_code}): {detail}")
                if sent.status_code == 429:
                    print(f"{INFO} rate limit: wait a minute, or check Authentication -> Rate Limits")
                elif sent.status_code >= 500:
                    print(f"{INFO} usually the SMTP settings: host smtp.resend.com, port 465, user 'resend',")
                    print(f"{INFO} password = Resend API key, sender on your verified Resend domain")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--migrate", action="store_true", help="run alembic upgrade head")
    parser.add_argument("--send-link", metavar="EMAIL", help="send a sign-in link to this address")
    args = parser.parse_args()

    settings = check_settings()
    if settings:
        check_database(settings, args.migrate)
        try:
            check_auth(settings, frontend_env(), args.send_link)
        except httpx.HTTPError as exc:
            fail(f"cannot reach Supabase: {exc}")
    print(f"\n{'All checks passed.' if problems == 0 else f'{problems} problem(s) found.'}")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
