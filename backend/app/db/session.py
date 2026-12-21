"""Database engine and per-request sessions."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.db.models import Base


def make_engine(settings: Settings) -> Engine:
    url = settings.sqlalchemy_url
    if url.startswith("sqlite"):
        in_memory = url in ("sqlite://", "sqlite:///:memory:")  # tests: one shared connection
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool if in_memory else None,
        )

        @event.listens_for(engine, "connect")
        def _sqlite_foreign_keys(connection, _record):  # SQLite ignores FKs unless asked
            connection.execute("PRAGMA foreign_keys=ON")

        return engine
    # pool_pre_ping: drop connections the Supabase pooler closed while idle.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def prepare_database(engine: Engine) -> None:
    """SQLite (dev/tests): create tables directly. PostgreSQL: run `alembic upgrade head`."""
    if engine.dialect.name == "sqlite":
        Base.metadata.create_all(engine)


def get_db(request: Request) -> Iterator[Session]:
    """One session per request; committed by the route, always closed."""
    session: Session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
