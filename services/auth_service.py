"""
Authentication, first-run administrator setup, role/permission management, and audit logging.
"""
from __future__ import annotations

import json
import socket
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.orm import Session, joinedload

from database.connection import session_scope
from database.models import AuditLog, LoginActivity, Role, User
from utils.security import UserSession, hash_password, validate_password_strength, verify_password
from utils.validators import require_non_empty, validate_email


def log_audit(
    session: Session,
    user: Optional[UserSession],
    action: str,
    entity_type: str,
    entity_id: Optional[str | int] = None,
    details: Optional[Dict[str, Any]] = None,
) -> None:
    session.add(
        AuditLog(
            user_id=user.user_id if user else None,
            username=user.username if user else "system",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            details_json=json.dumps(details, default=str) if details else None,
            created_at=datetime.now(timezone.utc),
        )
    )


def needs_first_run_admin() -> bool:
    with session_scope() as session:
        return session.scalar(select(User.id).limit(1)) is None


def create_first_run_admin(username: str, full_name: str, email: Optional[str], password: str) -> User:
    uname = require_non_empty(username, "Username").lower()
    fname = require_non_empty(full_name, "Full Name")
    cleaned_email = validate_email(email, required=False)
    err = validate_password_strength(password)
    if err:
        raise ValueError(err)

    with session_scope() as session:
        if session.scalar(select(User.id).limit(1)) is not None:
            raise ValueError("Administrator account already exists. Please sign in.")
        admin_role = session.scalar(select(Role).where(Role.name == "Administrator"))
        if not admin_role:
            raise RuntimeError("Administrator role missing. Run database initialization first.")

        user = User(
            username=uname,
            full_name=fname,
            email=cleaned_email,
            password_hash=hash_password(password),
            role_id=admin_role.id,
            is_active=True,
            must_change_password=False,
        )
        session.add(user)
        session.flush()
        log_audit(session, None, "FIRST_RUN_ADMIN_CREATED", "User", user.id, {"username": uname})
        return user


def authenticate_user(username: str, password: str) -> UserSession:
    uname = require_non_empty(username, "Username").lower()
    pwd = require_non_empty(password, "Password")
    machine = socket.gethostname()

    with session_scope() as session:
        user = session.scalar(
            select(User).options(joinedload(User.role)).where(User.username == uname)
        )
        if not user:
            session.add(
                LoginActivity(
                    user_id=None,
                    username_attempted=uname,
                    success=False,
                    machine_name=machine,
                    failure_reason="Unknown username",
                )
            )
            raise ValueError("Invalid username or password.")

        if not user.is_active:
            session.add(
                LoginActivity(
                    user_id=user.id,
                    username_attempted=uname,
                    success=False,
                    machine_name=machine,
                    failure_reason="Account deactivated",
                )
            )
            raise ValueError("This account has been deactivated. Contact an administrator.")

        if not verify_password(pwd, user.password_hash):
            session.add(
                LoginActivity(
                    user_id=user.id,
                    username_attempted=uname,
                    success=False,
                    machine_name=machine,
                    failure_reason="Incorrect password",
                )
            )
            raise ValueError("Invalid username or password.")

        user.last_login_at = datetime.now(timezone.utc)
        session.add(
            LoginActivity(
                user_id=user.id,
                username_attempted=uname,
                success=True,
                machine_name=machine,
            )
        )
        perms = json.loads(user.role.permissions_json or "{}")
        user_session = UserSession(
            user_id=user.id,
            username=user.username,
            full_name=user.full_name,
            role_name=user.role.name,
            permissions=perms,
        )
        log_audit(session, user_session, "USER_LOGIN", "User", user.id)
        return user_session


def change_password(user_session: UserSession, current_password: str, new_password: str) -> None:
    err = validate_password_strength(new_password)
    if err:
        raise ValueError(err)

    with session_scope() as session:
        user = session.get(User, user_session.user_id)
        if not user:
            raise ValueError("User account not found.")
        if not verify_password(current_password, user.password_hash):
            raise ValueError("Current password is incorrect.")
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        log_audit(session, user_session, "PASSWORD_CHANGED", "User", user.id)


def list_roles() -> List[Role]:
    with session_scope() as session:
        return list(session.scalars(select(Role).order_by(Role.id)).all())


def update_role_permissions(actor: UserSession, role_id: int, permissions: Dict[str, bool]) -> Role:
    if not actor.has_permission("manage_users"):
        raise PermissionError("You do not have permission to configure roles.")
    with session_scope() as session:
        role = session.get(Role, role_id)
        if not role:
            raise ValueError("Role not found.")
        if role.name == "Administrator":
            permissions["all"] = True
        role.permissions_json = json.dumps(permissions)
        log_audit(session, actor, "ROLE_PERMISSIONS_UPDATED", "Role", role.id, permissions)
        return role


def list_users() -> List[User]:
    with session_scope() as session:
        return list(session.scalars(select(User).options(joinedload(User.role)).order_by(User.id)).all())


def create_user(
    actor: UserSession,
    username: str,
    full_name: str,
    email: Optional[str],
    password: str,
    role_id: int,
) -> User:
    if not actor.has_permission("manage_users"):
        raise PermissionError("Administrator permission required to create users.")
    uname = require_non_empty(username, "Username").lower()
    fname = require_non_empty(full_name, "Full Name")
    cleaned_email = validate_email(email, required=False)
    err = validate_password_strength(password)
    if err:
        raise ValueError(err)

    with session_scope() as session:
        if session.scalar(select(User).where(User.username == uname)):
            raise ValueError(f"Username '{uname}' already exists.")
        role = session.get(Role, role_id)
        if not role:
            raise ValueError("Selected role does not exist.")
        user = User(
            username=uname,
            full_name=fname,
            email=cleaned_email,
            password_hash=hash_password(password),
            role_id=role.id,
            is_active=True,
        )
        session.add(user)
        session.flush()
        log_audit(session, actor, "USER_CREATED", "User", user.id, {"username": uname, "role": role.name})
        return user


def toggle_user_active(actor: UserSession, target_user_id: int, active: bool) -> None:
    if not actor.has_permission("manage_users"):
        raise PermissionError("Administrator permission required.")
    if actor.user_id == target_user_id and not active:
        raise ValueError("You cannot deactivate your own currently signed-in account.")
    with session_scope() as session:
        user = session.get(User, target_user_id)
        if not user:
            raise ValueError("User not found.")
        user.is_active = active
        log_audit(session, actor, "USER_STATUS_CHANGED", "User", user.id, {"is_active": active})


def reset_user_password(actor: UserSession, target_user_id: int, new_password: str) -> None:
    if not actor.has_permission("manage_users"):
        raise PermissionError("Administrator permission required.")
    err = validate_password_strength(new_password)
    if err:
        raise ValueError(err)
    with session_scope() as session:
        user = session.get(User, target_user_id)
        if not user:
            raise ValueError("User not found.")
        user.password_hash = hash_password(new_password)
        log_audit(session, actor, "USER_PASSWORD_RESET", "User", user.id)


def list_login_activity(limit: int = 100) -> List[LoginActivity]:
    with session_scope() as session:
        return list(
            session.scalars(select(LoginActivity).order_by(desc(LoginActivity.logged_at)).limit(limit)).all()
        )


def list_audit_logs(limit: int = 200, action_filter: Optional[str] = None) -> List[AuditLog]:
    with session_scope() as session:
        stmt = select(AuditLog).order_by(desc(AuditLog.created_at))
        if action_filter:
            stmt = stmt.where(AuditLog.action.ilike(f"%{action_filter}%"))
        return list(session.scalars(stmt.limit(limit)).all())
