"""
Password hashing, verification, and active user session state for LibraryPro.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass, field
from typing import Dict, Optional


PBKDF2_ITERATIONS = 600_000


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a 16-byte random salt."""
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Constant-time verification of a password against a stored PBKDF2 hash."""
    try:
        scheme, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(computed, expected)
    except Exception:
        return False


def validate_password_strength(password: str) -> Optional[str]:
    """Return error message if password is weak, or None if acceptable."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not any(ch.isalpha() for ch in password):
        return "Password must include at least one letter."
    if not any(ch.isdigit() for ch in password):
        return "Password must include at least one digit."
    return None


@dataclass
class UserSession:
    user_id: int
    username: str
    full_name: str
    role_name: str
    permissions: Dict[str, bool] = field(default_factory=dict)

    def has_permission(self, key: str) -> bool:
        if self.permissions.get("all"):
            return True
        return bool(self.permissions.get(key, False))

    @property
    def initials(self) -> str:
        parts = [p[0].upper() for p in self.full_name.split() if p]
        return "".join(parts[:2]) or self.username[:2].upper()
