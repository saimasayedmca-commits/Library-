"""
Database engine, session management, and MySQL connectivity helpers for LibraryPro.
Supports local MySQL 8.0 (127.0.0.1:3306) and isolated SQLite URI for unit test harnesses.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Generator, Optional, Tuple
import os

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from config import MySQLConfig, load_mysql_config

_engine: Optional[Engine] = None
_SessionFactory: Optional[sessionmaker[Session]] = None


def _configure_engine_events(engine: Engine) -> None:
    dialect = engine.dialect.name

    if dialect == "mysql":
        @event.listens_for(engine, "connect")
        def _set_mysql_pragmas(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("SET SESSION sql_mode='STRICT_TRANS_TABLES,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION'")
            cursor.execute("SET FOREIGN_KEY_CHECKS=1")
            cursor.close()
    elif dialect == "sqlite":
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()


def test_mysql_server_connection(cfg: MySQLConfig) -> Tuple[bool, str]:
    """
    Test connection to the local MySQL Server (without requiring the target DB to exist yet).
    Returns (success, message).
    """
    if cfg.host not in ("127.0.0.1", "localhost", "::1"):
        return False, "Only local MySQL connections (127.0.0.1 or localhost) are allowed."
    try:
        server_engine = create_engine(
            cfg.build_server_uri(),
            pool_pre_ping=True,
            connect_args={"connect_timeout": 5},
        )
        with server_engine.connect() as conn:
            version = conn.execute(text("SELECT VERSION()")).scalar()
            db_exists = conn.execute(
                text("SELECT SCHEMA_NAME FROM INFORMATION_SCHEMA.SCHEMATA WHERE SCHEMA_NAME = :db"),
                {"db": cfg.database},
            ).scalar()
        server_engine.dispose()
        if db_exists:
            return True, f"Connected to MySQL {version}. Database '{cfg.database}' is ready."
        return True, f"Connected to MySQL {version}. Database '{cfg.database}' will be created on initialization."
    except OperationalError as exc:
        err_msg = str(exc.orig) if hasattr(exc, "orig") and exc.orig else str(exc)
        if "Access denied" in err_msg:
            return False, f"MySQL authentication failed for user '{cfg.username}': {err_msg}"
        if "Can't connect" in err_msg or "2003" in err_msg:
            return (
                False,
                f"Cannot reach local MySQL Server at {cfg.host}:{cfg.port}. "
                "Please verify the MySQL80 Windows service is running.",
            )
        return False, f"MySQL connection error: {err_msg}"
    except Exception as exc:
        return False, f"Unexpected database connection error: {exc}"


def ensure_mysql_database_exists(cfg: MySQLConfig) -> None:
    """Create `librarypro_db` with utf8mb4 collation if it does not already exist."""
    if cfg.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Remote MySQL hosts are blocked by LibraryPro local-only policy.")
    db_name = cfg.database.strip()
    if not db_name.replace("_", "").isalnum():
        raise ValueError("Invalid database name.")

    server_engine = create_engine(cfg.build_server_uri(), pool_pre_ping=True)
    try:
        with server_engine.connect() as conn:
            conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
            conn.commit()
    finally:
        server_engine.dispose()


def init_engine(db_uri: Optional[str] = None, cfg: Optional[MySQLConfig] = None) -> Engine:
    """Initialize global SQLAlchemy engine and session factory."""
    global _engine, _SessionFactory

    if _engine is not None:
        _engine.dispose()
        _engine = None
        _SessionFactory = None

    env_uri = os.environ.get("LIBRARYPRO_DB_URI")
    uri = db_uri or env_uri
    if uri:
        connect_args = {"check_same_thread": False} if uri.startswith("sqlite") else {"connect_timeout": 8}
        engine = create_engine(uri, pool_pre_ping=True, future=True, connect_args=connect_args)
    else:
        mysql_cfg = cfg or load_mysql_config()
        if not mysql_cfg.is_configured():
            raise RuntimeError("MySQL connection is not configured yet.")
        ensure_mysql_database_exists(mysql_cfg)
        engine = create_engine(
            mysql_cfg.build_database_uri(),
            pool_pre_ping=True,
            pool_recycle=1800,
            pool_size=10,
            max_overflow=10,
            future=True,
            connect_args={"connect_timeout": 8},
        )

    _configure_engine_events(engine)
    _engine = engine
    _SessionFactory = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        return init_engine()
    return _engine


def dispose_engine() -> None:
    global _engine, _SessionFactory
    if _engine is not None:
        _engine.dispose()
        _engine = None
        _SessionFactory = None


def get_session_factory() -> sessionmaker[Session]:
    global _SessionFactory
    if _SessionFactory is None:
        init_engine()
    assert _SessionFactory is not None
    return _SessionFactory


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    """Transactional session scope that commits on success and rolls back on exception."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
