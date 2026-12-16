"""SQLite database connection and initialization."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from sqlalchemy.engine import URL, Engine
from sqlmodel import Session, SQLModel, create_engine

# Import models so they register in SQLModel.metadata before create_all
import src.storage.models  # noqa: F401

# Cache engines per database path
_engines: dict[Path, Engine] = {}
_engine_lock = Lock()


def _get_engine(db_path: Path) -> Engine:
    """Get or create a SQLAlchemy engine for the given database path."""
    path = db_path if str(db_path) == ":memory:" else db_path.resolve()
    with _engine_lock:
        if path not in _engines:
            url = URL.create("sqlite", database=str(path))
            _engines[path] = create_engine(url, hide_parameters=True)
        return _engines[path]


def init_db(db_path: Path) -> None:
    """Initialize the database, creating tables if they don't exist.

    Args:
        db_path: Path to the SQLite database file.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = _get_engine(db_path)
    with _engine_lock:
        SQLModel.metadata.create_all(engine)


@contextmanager
def get_session(db_path: Path) -> Generator[Session, None, None]:
    """Get a database session as a context manager.

    Args:
        db_path: Path to the SQLite database file.

    Yields:
        A SQLModel Session.
    """
    engine = _get_engine(db_path)
    with Session(engine) as session:
        yield session


@contextmanager
def transaction(db_path: Path, *, write: bool = False) -> Generator[Session, None, None]:
    """Use one SQLite snapshot, reserving the writer before read-modify-write.

    SQLite's legacy driver does not begin transactions on SELECT. An explicit
    BEGIN keeps key verification and subsequent reads in the same snapshot.
    BEGIN IMMEDIATE also serializes writers from separate app instances.
    """
    with get_session(db_path) as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
        yield session
        if write:
            try:
                session.commit()
            except BaseException:
                # A failed SQLite COMMIT can leave a transaction open even when
                # SQLAlchemy has marked it inactive. Discard this connection so
                # no future reader can inherit uncommitted ciphertext.
                session.invalidate()
                raise
