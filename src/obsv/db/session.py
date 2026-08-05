from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from obsv.core.settings import Settings, get_settings
from obsv.db.models import Base

_engines: dict[str, Engine] = {}


def utcnow_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _apply_pragmas(dbapi_conn, _record) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA busy_timeout=5000")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


def get_engine(settings: Settings | None = None, *, url: str | None = None) -> Engine:
    settings = settings or get_settings()
    db_url = url or settings.db_url
    if db_url in _engines:
        return _engines[db_url]

    if db_url.startswith("sqlite") and ":memory:" not in db_url:
        path = db_url.split("///", 1)[-1]
        Path(path).parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(db_url, future=True)
    event.listen(engine, "connect", _apply_pragmas)
    _engines[db_url] = engine
    return engine


def get_sessionmaker(engine: Engine | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=engine or get_engine(), future=True, expire_on_commit=False)


@contextmanager
def session_scope(engine: Engine | None = None) -> Iterator[Session]:
    factory = get_sessionmaker(engine)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def create_all(engine: Engine | None = None) -> None:
    """Cria o schema direto do metadata.

    Usado por testes e por `obsv init`. O caminho oficial de producao e o
    Alembic (`obsv db upgrade`), que parte da mesma metadata.
    """
    Base.metadata.create_all(engine or get_engine())
