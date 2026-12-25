"""Database engine and session handling.

SQLAlchemy 2.0 style. One engine per process, one session per request. The
session is handed to routes by FastAPI's dependency system, which guarantees it
is closed even if the route raises.
"""

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """Parent of every ORM model. Alembic reads its metadata to autogenerate
    migrations, so every model module must be imported before migrations run
    (see app/models/__init__.py)."""


_settings = get_settings()

_is_sqlite = _settings.database_url.startswith("sqlite")

engine = create_engine(
    _settings.database_url,
    # SQLite is a file, so there is no connection to go stale. For a network
    # database this drops dead connections instead of failing a request.
    pool_pre_ping=not _is_sqlite,
    # FastAPI serves requests on a thread pool, and SQLite objects to being
    # used from a thread other than the one that created them unless told
    # otherwise. Safe here because SQLAlchemy gives each session its own
    # connection.
    connect_args={"check_same_thread": False} if _is_sqlite else {},
    echo=False,
    future=True,
)


def create_tables_if_missing() -> None:
    """Create the schema on SQLite, where there is no migration step.

    PostgreSQL deployments run Alembic, which keeps a version history and can
    migrate existing data. SQLite here is for local development, where the
    file is disposable and the point is that the application starts without
    the user running anything first.

    Deliberately only does this for SQLite: silently creating tables on a
    production PostgreSQL database would bypass migrations and hide schema
    drift.
    """
    if not _is_sqlite:
        return
    from app import models  # noqa: F401  (registers every model on Base)

    Base.metadata.create_all(bind=engine)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: `db: Session = Depends(get_db)`."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
