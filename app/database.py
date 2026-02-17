from __future__ import annotations

from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from .models import Base

DB_PATH = Path(__file__).parent.parent / "data" / "papers.db"


def _set_wal_mode(dbapi_connection, connection_record):
    """Enable WAL mode so readers and the scheduler writer don't block each other."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def run_migrations(engine):
    """Add new columns to existing tables. Errors are silently ignored (column already exists)."""
    migrations = [
        "ALTER TABLE papers ADD COLUMN topic_scores TEXT",
        "ALTER TABLE papers ADD COLUMN primary_topic TEXT",
        "ALTER TABLE papers ADD COLUMN raw_score REAL",
        "ALTER TABLE papers ADD COLUMN is_boosted INTEGER DEFAULT 0",
    ]
    with engine.connect() as conn:
        for sql in migrations:
            try:
                conn.execute(text(sql))
                conn.commit()
            except Exception:
                pass  # column already exists — safe to ignore


def create_db_engine(db_path: Path | None = None):
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
    )
    event.listen(engine, "connect", _set_wal_mode)
    Base.metadata.create_all(engine)
    run_migrations(engine)
    return engine


_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = create_db_engine()
    return _engine


def get_session_factory():
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), autocommit=False, autoflush=False)
    return _SessionLocal


def get_db() -> Session:
    """FastAPI dependency — yields a session and closes it after the request."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
