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

engine = create_engine(
    _settings.database_url,
    pool_pre_ping=True,  # drops dead connections instead of failing a request
    echo=False,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: `db: Session = Depends(get_db)`."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
