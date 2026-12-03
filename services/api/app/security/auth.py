"""Session lifecycle, rotation, CSRF protection, and one-use private handoff tokens (Page 3, 11)."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuthSession, IdentityLink
from app.db.session import get_db

SESSION_COOKIE_NAME = "cia_session"
CSRF_COOKIE_NAME = "cia_csrf"


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    identity_id: str
    subject_type: str  # citizen | staff
    display_name: str
    roles: tuple[str, ...]
    departments: tuple[str, ...]
    mfa_verified: bool
    phishing_resistant_auth: bool
    session_id: str
    csrf_token: str
    shared_device_mode: bool
    step_up_verified_at: datetime | None
    session_expires_at: datetime


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def create_session(
    db: Session,
    identity: IdentityLink,
    *,
    shared_device_mode: bool = False,
    step_up_verified: bool = False,
) -> AuthSession:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    ttl = min(settings.session_ttl_seconds, 900) if shared_device_mode else settings.session_ttl_seconds
    session_row = AuthSession(
        session_id=secrets.token_urlsafe(32),
        identity_id=identity.id,
        csrf_token=secrets.token_urlsafe(24),
        shared_device_mode=shared_device_mode,
        step_up_verified_at=now if step_up_verified else None,
        issued_at=now,
        expires_at=now + timedelta(seconds=ttl),
    )
    db.add(session_row)
    db.flush()
    return session_row


def rotate_session(
    db: Session,
    old_session: AuthSession,
    identity: IdentityLink,
    *,
    shared_device_mode: bool | None = None,
    step_up_verified: bool = False,
) -> AuthSession:
    """Revokes previous session token and issues a freshly rotated session ID + CSRF token."""
    old_session.revoked_at = datetime.now(timezone.utc)
    new_mode = old_session.shared_device_mode if shared_device_mode is None else shared_device_mode
    new_session = create_session(
        db,
        identity,
        shared_device_mode=new_mode,
        step_up_verified=step_up_verified or (old_session.step_up_verified_at is not None),
    )
    db.flush()
    return new_session


def revoke_session(db: Session, session_id: str) -> None:
    row = db.get(AuthSession, session_id)
    if row and row.revoked_at is None:
        row.revoked_at = datetime.now(timezone.utc)
        db.flush()


def attach_session_cookies(response: Response, auth_session: AuthSession) -> None:
    settings = get_settings()
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=auth_session.session_id,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_seconds,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=auth_session.csrf_token,
        httponly=False,
        secure=settings.effective_cookie_secure,
        samesite="lax",
        path="/",
        max_age=settings.session_ttl_seconds,
    )
    # Prevent any private browser caching (especially required for shared-device mode)
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Pragma"] = "no-cache"


def clear_session_cookies(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    response.delete_cookie(CSRF_COOKIE_NAME, path="/")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Clear-Site-Data"] = '"cache", "storage"'


def resolve_principal(
    db: Session,
    session_id: str | None,
) -> AuthenticatedPrincipal | None:
    if not session_id:
        return None
    session_row = db.get(AuthSession, session_id)
    if session_row is None or session_row.revoked_at is not None:
        return None
    now = datetime.now(timezone.utc)
    if _as_utc(session_row.expires_at) <= now:
        return None
    identity = db.get(IdentityLink, session_row.identity_id)
    if identity is None or not identity.is_active:
        return None
    return AuthenticatedPrincipal(
        identity_id=identity.id,
        subject_type=identity.subject_type,
        display_name=identity.display_name,
        roles=tuple(identity.roles or ()),
        departments=tuple(identity.departments or ()),
        mfa_verified=identity.mfa_verified,
        phishing_resistant_auth=identity.phishing_resistant_auth,
        session_id=session_row.session_id,
        csrf_token=session_row.csrf_token,
        shared_device_mode=session_row.shared_device_mode,
        step_up_verified_at=session_row.step_up_verified_at,
        session_expires_at=_as_utc(session_row.expires_at),
    )


def get_optional_principal(
    cia_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal | None:
    return resolve_principal(db, cia_session)


def require_authenticated(
    request: Request,
    cia_session: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
    db: Session = Depends(get_db),
) -> AuthenticatedPrincipal:
    principal = resolve_principal(db, cia_session)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Sign in via the agency identity provider or use assisted access.",
        )
    # Enforce CSRF verification on all state-changing HTTP methods
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        if not x_csrf_token or not secrets.compare_digest(x_csrf_token, principal.csrf_token):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token missing or invalid.",
            )
    return principal


def require_step_up(
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
) -> AuthenticatedPrincipal:
    """Requires recent step-up authentication (within 15 minutes) for sensitive changes (Page 11)."""
    if principal.step_up_verified_at is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Step-up authentication is required for this sensitive operation.",
        )
    age = datetime.now(timezone.utc) - _as_utc(principal.step_up_verified_at)
    if age > timedelta(minutes=15):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Step-up authentication has expired. Please re-verify.",
        )
    return principal
