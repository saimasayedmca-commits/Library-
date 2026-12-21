"""
Application-wide configuration, local AppData paths, and DPAPI secret protection for LibraryPro.
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

APP_NAME = "LibraryPro"
APP_VERSION = "1.0.0"
DEFAULT_DB_HOST = "127.0.0.1"
DEFAULT_DB_PORT = 3306
DEFAULT_DB_NAME = "librarypro_db"


def get_app_data_dir() -> Path:
    """Return dedicated persistent local application data directory (never temp)."""
    override = os.environ.get("LIBRARYPRO_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        base = Path(local_app_data) / APP_NAME
    else:
        base = Path.home() / ".local" / "share" / APP_NAME

    base.mkdir(parents=True, exist_ok=True)
    for sub in ("backups", "logs", "exports", "ebooks", "photos", "barcodes"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base


def get_resource_path(relative_path: str) -> Path:
    """Resolve bundled asset paths both in dev mode and PyInstaller onefile/onedir."""
    if hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / relative_path
    return Path(__file__).resolve().parent / relative_path


# --- Windows DPAPI Secret Encryption (Per-User Local Protection) ---

class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def protect_secret(plaintext: str) -> str:
    """Encrypt a sensitive string using Windows DPAPI (CryptProtectData)."""
    if not plaintext:
        return ""
    if sys.platform != "win32":
        return "b64:" + base64.b64encode(plaintext.encode("utf-8")).decode("ascii")

    raw = plaintext.encode("utf-8")
    blob_in = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
    blob_out = _DATA_BLOB()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    if not crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        "LibraryProSecret",
        None,
        None,
        None,
        0,
        ctypes.byref(blob_out),
    ):
        raise OSError("Windows DPAPI CryptProtectData failed.")
    try:
        encrypted = ctypes.string_at(blob_out.pbData, blob_out.cbData)
        return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
    finally:
        kernel32.LocalFree(blob_out.pbData)


def unprotect_secret(ciphertext: str) -> str:
    """Decrypt a DPAPI-protected string."""
    if not ciphertext:
        return ""
    if ciphertext.startswith("b64:"):
        return base64.b64decode(ciphertext[4:]).decode("utf-8")
    if ciphertext.startswith("dpapi:"):
        if sys.platform != "win32":
            raise OSError("Cannot decrypt Windows DPAPI secret on non-Windows platform.")
        raw = base64.b64decode(ciphertext[6:])
        blob_in = _DATA_BLOB(len(raw), ctypes.create_string_buffer(raw, len(raw)))
        blob_out = _DATA_BLOB()
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        if not crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            None,
            None,
            None,
            0,
            ctypes.byref(blob_out),
        ):
            raise OSError("Windows DPAPI CryptUnprotectData failed.")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData).decode("utf-8")
        finally:
            kernel32.LocalFree(blob_out.pbData)
    return ciphertext


@dataclass
class MySQLConfig:
    host: str = DEFAULT_DB_HOST
    port: int = DEFAULT_DB_PORT
    database: str = DEFAULT_DB_NAME
    username: str = ""
    password_encrypted: str = ""

    @property
    def password(self) -> str:
        return unprotect_secret(self.password_encrypted)

    @password.setter
    def password(self, value: str) -> None:
        self.password_encrypted = protect_secret(value)

    def is_configured(self) -> bool:
        return bool(self.host and self.database and self.username)

    def build_server_uri(self) -> str:
        from urllib.parse import quote_plus
        user = quote_plus(self.username)
        pwd = quote_plus(self.password)
        return f"mysql+pymysql://{user}:{pwd}@{self.host}:{int(self.port)}/?charset=utf8mb4"

    def build_database_uri(self) -> str:
        from urllib.parse import quote_plus
        user = quote_plus(self.username)
        pwd = quote_plus(self.password)
        return f"mysql+pymysql://{user}:{pwd}@{self.host}:{int(self.port)}/{self.database}?charset=utf8mb4"


def get_db_config_path() -> Path:
    return get_app_data_dir() / "db_config.json"


def load_mysql_config() -> MySQLConfig:
    path = get_db_config_path()
    if not path.exists():
        return MySQLConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    return MySQLConfig(
        host=data.get("host", DEFAULT_DB_HOST),
        port=int(data.get("port", DEFAULT_DB_PORT)),
        database=data.get("database", DEFAULT_DB_NAME),
        username=data.get("username", ""),
        password_encrypted=data.get("password_encrypted", ""),
    )


def save_mysql_config(cfg: MySQLConfig) -> None:
    # Enforce local-only policy
    if cfg.host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("LibraryPro only permits local MySQL connections (127.0.0.1 or localhost).")
    path = get_db_config_path()
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")


@dataclass
class SMTPConfig:
    enabled: bool = False
    host: str = ""
    port: int = 587
    use_tls: bool = True
    use_ssl: bool = False
    username: str = ""
    password_encrypted: str = ""
    sender_name: str = "College Library"
    sender_email: str = ""

    @property
    def password(self) -> str:
        return unprotect_secret(self.password_encrypted)

    @password.setter
    def password(self, value: str) -> None:
        self.password_encrypted = protect_secret(value)


def get_smtp_config_path() -> Path:
    return get_app_data_dir() / "smtp_config.json"


def load_smtp_config() -> SMTPConfig:
    path = get_smtp_config_path()
    if not path.exists():
        return SMTPConfig()
    data = json.loads(path.read_text(encoding="utf-8"))
    return SMTPConfig(**data)


def save_smtp_config(cfg: SMTPConfig) -> None:
    path = get_smtp_config_path()
    path.write_text(json.dumps(asdict(cfg), indent=2), encoding="utf-8")
