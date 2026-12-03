"""Dual-mode SQLAlchemy engine and session management (PostgreSQL production + SQLite local)."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db.models import Base

_engine: Engine | None = None
_public_ro_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None
_PublicROSessionLocal: sessionmaker[Session] | None = None


def _ensure_sqlite_dir(database_url: str) -> None:
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        raw_path = database_url.replace("sqlite:///", "", 1)
        Path(raw_path).parent.mkdir(parents=True, exist_ok=True)


def create_app_engine(database_url: str) -> Engine:
    _ensure_sqlite_dir(database_url)
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    engine = create_engine(database_url, future=True, pool_pre_ping=True, connect_args=connect_args)

    if database_url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.close()

    return engine


def init_db(settings: Settings | None = None) -> Engine:
    global _engine, _public_ro_engine, _SessionLocal, _PublicROSessionLocal
    cfg = settings or get_settings()
    _engine = create_app_engine(cfg.database_url)
    Base.metadata.create_all(bind=_engine)

    # Create SQLite FTS5 virtual table if running locally on SQLite
    if cfg.database_url.startswith("sqlite"):
        with _engine.begin() as conn:
            conn.execute(
                text(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS policy_passages_fts
                    USING fts5(passage_id UNINDEXED, section_heading, passage_text, language UNINDEXED);
                    """
                )
            )

    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)

    ro_url = cfg.public_readonly_database_url or cfg.database_url
    _public_ro_engine = create_app_engine(ro_url)
    _PublicROSessionLocal = sessionmaker(
        bind=_public_ro_engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    return _engine


def reset_engine_for_tests(database_url: str) -> Engine:
    """Re-initializes engine cleanly for isolated test runs."""
    global _engine, _public_ro_engine, _SessionLocal, _PublicROSessionLocal
    if _engine is not None:
        _engine.dispose()
    if _public_ro_engine is not None:
        _public_ro_engine.dispose()
    cfg = Settings(database_url=database_url, environment="test")
    return init_db(cfg)


def get_db() -> Generator[Session, None, None]:
    if _SessionLocal is None:
        init_db()
    assert _SessionLocal is not None
    db = _SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_public_readonly_db() -> Generator[Session, None, None]:
    """Read-only database session for Public Answer Service (separate credentials in production)."""
    if _PublicROSessionLocal is None:
        init_db()
    assert _PublicROSessionLocal is not None
    db = _PublicROSessionLocal()
    try:
        yield db
    finally:
        db.close()
