"""SQLAlchemy 2.0 session & engine factory (provider-neutral: Docker, Render Postgres, or Neon)."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import Settings, get_settings


class Base(DeclarativeBase):
    pass


_ENGINES: dict[str, Engine] = {}
_SESSIONMAKERS: dict[str, sessionmaker[Session]] = {}


def get_engine(settings: Settings | None = None) -> Engine:
    cfg = settings or get_settings()
    url = cfg.normalized_database_url
    if url not in _ENGINES:
        connect_args: dict[str, object] = {}
        if cfg.database_ssl_mode and "sslmode=" not in url and not url.startswith("sqlite"):
            connect_args["sslmode"] = cfg.database_ssl_mode
        _ENGINES[url] = create_engine(
            url,
            pool_size=cfg.db_pool_size,
            max_overflow=cfg.db_max_overflow,
            pool_pre_ping=True,
            pool_recycle=300,
            connect_args=connect_args,
        )
        _SESSIONMAKERS[url] = sessionmaker(bind=_ENGINES[url], autoflush=False, autocommit=False, expire_on_commit=False)
    return _ENGINES[url]


def get_sessionmaker(settings: Settings | None = None) -> sessionmaker[Session]:
    cfg = settings or get_settings()
    get_engine(cfg)
    return _SESSIONMAKERS[cfg.normalized_database_url]


def get_db() -> Generator[Session, None, None]:
    factory = get_sessionmaker()
    db = factory()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope(settings: Settings | None = None) -> Generator[Session, None, None]:
    factory = get_sessionmaker(settings)
    db = factory()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def set_tenant_context(db: Session, organization_id: UUID) -> None:
    """Set transaction-local tenant GUC used by PostgreSQL RLS policies as defense-in-depth."""
    db.execute(text("SELECT set_config('app.current_organization_id', :org, true)"), {"org": str(organization_id)})
