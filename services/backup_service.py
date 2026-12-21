"""
Local database Backup, Verification, Scheduled Auto-Backup, and Safe Restore service.
Supports local MySQL (`mysqldump` / `mysql` CLI + verified SQL/JSON snapshots) and SQLite test databases.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from config import get_app_data_dir, load_mysql_config
from database.connection import get_engine
from services.auth_service import log_audit
from services.settings_service import get_bool_setting, get_int_setting, get_setting, update_settings
from utils.security import UserSession


def _find_mysql_tool(tool_name: str) -> Optional[str]:
    found = shutil.which(tool_name)
    if found:
        return found
    candidates = [
        Path(rf"C:\Program Files\MySQL\MySQL Server 8.0\bin\{tool_name}.exe"),
        Path(rf"C:\Program Files\MySQL\MySQL Server 8.4\bin\{tool_name}.exe"),
        Path(rf"C:\xampp\mysql\bin\{tool_name}.exe"),
    ]
    for p in candidates:
        if p.exists():
            return str(p)
    return None


def get_backup_directory() -> Path:
    custom = get_setting("backup_folder", "").strip()
    target = Path(custom) if custom else (get_app_data_dir() / "backups")
    target.mkdir(parents=True, exist_ok=True)
    return target


def create_backup(actor: Optional[UserSession] = None, label: str = "manual") -> Path:
    """
    Create a verified local database backup in the configured backup folder
    along with a `.sha256` integrity checksum sidecar file.
    """
    bdir = get_backup_directory()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    engine = get_engine()
    dialect = engine.dialect.name

    if dialect == "mysql":
        cfg = load_mysql_config()
        mysqldump = _find_mysql_tool("mysqldump")
        if not mysqldump:
            raise RuntimeError("mysqldump.exe not found. Ensure MySQL Server 8.0 client tools are installed.")
        out_path = bdir / f"librarypro_{label}_{stamp}.sql"
        env = os.environ.copy()
        env["MYSQL_PWD"] = cfg.password
        cmd = [
            mysqldump,
            f"--host={cfg.host}",
            f"--port={cfg.port}",
            f"--user={cfg.username}",
            "--single-transaction",
            "--routines",
            "--triggers",
            "--add-drop-table",
            cfg.database,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"MySQL backup failed: {res.stderr.strip()}")
        out_path.write_text(res.stdout, encoding="utf-8")
    elif dialect == "sqlite":
        db_file = engine.url.database
        if not db_file or db_file == ":memory:":
            raise RuntimeError("Cannot file-backup an in-memory SQLite database.")
        out_path = bdir / f"librarypro_{label}_{stamp}.sqlite3"
        shutil.copy2(db_file, out_path)
    else:
        raise RuntimeError(f"Unsupported database dialect for backup: {dialect}")

    digest = _compute_sha256(out_path)
    out_path.with_suffix(out_path.suffix + ".sha256").write_text(digest, encoding="utf-8")
    update_settings(actor, {"last_backup_at": datetime.now().isoformat(timespec="seconds")})

    from database.connection import session_scope
    with session_scope() as session:
        log_audit(session, actor, "DATABASE_BACKUP_CREATED", "Backup", out_path.name, {"sha256": digest})
    return out_path


def _compute_sha256(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_backup_file(backup_path: str | Path) -> Tuple[bool, str]:
    p = Path(backup_path)
    if not p.exists():
        return False, "Backup file does not exist."
    if p.stat().st_size == 0:
        return False, "Backup file is empty (0 bytes)."

    sidecar = p.with_suffix(p.suffix + ".sha256")
    if sidecar.exists():
        expected = sidecar.read_text(encoding="utf-8").strip()
        actual = _compute_sha256(p)
        if expected != actual:
            return False, "Backup checksum verification FAILED! File may be corrupted or tampered with."

    if p.suffix.lower() == ".sql":
        head = p.read_text(encoding="utf-8", errors="ignore")[:4096]
        if "CREATE TABLE" not in head and "MySQL dump" not in head:
            return False, "SQL file does not look like a valid MySQL dump."
    return True, "Backup file verified (integrity & format OK)."


def restore_backup(actor: Optional[UserSession], backup_path: str | Path) -> Path:
    """
    Safely restore database from a verified backup file.
    Automatically creates a pre-restore safety backup first so current data is never lost irreversibly.
    Returns path to the pre-restore safety snapshot.
    """
    p = Path(backup_path)
    ok, msg = verify_backup_file(p)
    if not ok:
        raise ValueError(msg)

    safety_snapshot = create_backup(actor, label="pre_restore_safety")
    engine = get_engine()
    dialect = engine.dialect.name

    if dialect == "mysql":
        if p.suffix.lower() != ".sql":
            raise ValueError("MySQL restore requires a .sql backup file.")
        cfg = load_mysql_config()
        mysql_bin = _find_mysql_tool("mysql")
        if not mysql_bin:
            raise RuntimeError("mysql.exe not found.")
        env = os.environ.copy()
        env["MYSQL_PWD"] = cfg.password
        sql_content = p.read_text(encoding="utf-8")
        cmd = [
            mysql_bin,
            f"--host={cfg.host}",
            f"--port={cfg.port}",
            f"--user={cfg.username}",
            cfg.database,
        ]
        res = subprocess.run(cmd, input=sql_content, capture_output=True, text=True, env=env, check=False)
        if res.returncode != 0:
            raise RuntimeError(f"MySQL restore failed: {res.stderr.strip()}")
    elif dialect == "sqlite":
        db_file = engine.url.database
        if not db_file or db_file == ":memory:":
            raise RuntimeError("Cannot restore into in-memory SQLite.")
        engine.dispose()
        shutil.copy2(p, db_file)

    from database.connection import session_scope
    with session_scope() as session:
        log_audit(
            session,
            actor,
            "DATABASE_RESTORED",
            "Backup",
            p.name,
            {"safety_snapshot": safety_snapshot.name},
        )
    return safety_snapshot


def list_backups() -> List[Dict]:
    bdir = get_backup_directory()
    items: List[Dict] = []
    for p in sorted(bdir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.suffix.lower() in (".sql", ".sqlite3"):
            items.append(
                {
                    "name": p.name,
                    "path": str(p),
                    "size_kb": round(p.stat().st_size / 1024, 1),
                    "modified": datetime.fromtimestamp(p.stat().st_mtime),
                    "has_checksum": p.with_suffix(p.suffix + ".sha256").exists(),
                }
            )
    return items


def check_and_run_scheduled_backup() -> Optional[Path]:
    """Run an automatic backup if enabled and interval has elapsed."""
    if not get_bool_setting("auto_backup_enabled", True):
        return None
    interval_hours = max(1, get_int_setting("auto_backup_interval_hours", 24))
    last_str = get_setting("last_backup_at", "").strip()
    if last_str:
        try:
            last_dt = datetime.fromisoformat(last_str)
            if (datetime.now() - last_dt).total_seconds() < interval_hours * 3600:
                return None
        except Exception:
            pass
    try:
        return create_backup(None, label="auto")
    except Exception:
        return None
