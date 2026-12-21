"""Pytest fixtures for LibraryPro end-to-end integration tests."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from database.connection import dispose_engine, init_engine
from database.migrations.schema_manager import initialize_schema_and_seed
from services.auth_service import authenticate_user, create_first_run_admin


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch):
    """
    Create an isolated AppData directory and file-backed database for each test,
    verifying real transactions, persistence across engine restarts, and backup/restore.
    """
    data_dir = tmp_path / "appdata"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("LIBRARYPRO_DATA_DIR", str(data_dir))

    mysql_uri = os.environ.get("LIBRARYPRO_TEST_MYSQL_URI")
    if mysql_uri:
        db_uri = mysql_uri
    else:
        db_file = tmp_path / "librarypro_test.sqlite3"
        db_uri = f"sqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("LIBRARYPRO_DB_URI", db_uri)
    init_engine(db_uri=db_uri)
    initialize_schema_and_seed()
    create_first_run_admin("admin_test", "Chief Librarian", "admin@college.edu", "AdminPass123")
    session = authenticate_user("admin_test", "AdminPass123")

    yield {"data_dir": data_dir, "db_uri": db_uri, "admin": session}

    dispose_engine()
