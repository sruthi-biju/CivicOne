"""Deny-by-default RBAC/ABAC authorization enforcing 4-role separation, delegation, and break-glass (Page 4, 11)."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.logger import record_access_audit
from app.db.models import DelegatedAuthority
from app.db.session import get_db
from app.security.auth import AuthenticatedPrincipal, require_authenticated


class Role(str, Enum):
    CITIZEN = "citizen"
    FRONTLINE_AGENT = "frontline_agent"
    DEPARTMENT_MANAGER = "department_manager"
    KNOWLEDGE_OWNER = "knowledge_owner"
    IT_OPS = "it_ops"
    SECURITY_LEAD = "security_lead"


PRIVILEGED_ROLES = {
    Role.DEPARTMENT_MANAGER.value,
    Role.KNOWLEDGE_OWNER.value,
    Role.IT_OPS.value,
    Role.SECURITY_LEAD.value,
}


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def require_roles(*allowed_roles: Role, require_phishing_resistant: bool = False):
    """FastAPI dependency enforcing deny-by-default role + staff MFA + phishing-resistant auth checks."""
    allowed_set = {r.value for r in allowed_roles}

    def _dependency(
        request: Request,
        principal: AuthenticatedPrincipal = Depends(require_authenticated),
        db: Session = Depends(get_db),
    ) -> AuthenticatedPrincipal:
        trace_id = getattr(request.state, "trace_id", "unknown")
        matched = set(principal.roles).intersection(allowed_set)

        if not matched:
            record_access_audit(
                db,
                trace_id=trace_id,
                actor_id=principal.identity_id,
                actor_role=",".join(principal.roles) or "none",
                action=f"{request.method}:{request.url.path}",
                resource_type="endpoint",
                resource_id=request.url.path,
                decision="DENY",
                reason="Role not authorized",
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: insufficient role permissions.",
            )

        # Workforce roles require MFA (Page 11)
        if principal.subject_type == "staff" and not principal.mfa_verified:
            record_access_audit(
                db,
                trace_id=trace_id,
                actor_id=principal.identity_id,
                actor_role=",".join(principal.roles),
                action=f"{request.method}:{request.url.path}",
                resource_type="endpoint",
                resource_id=request.url.path,
                decision="DENY",
                reason="Staff MFA required",
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Staff MFA verification is required.",
            )

        # Privileged roles require phishing-resistant authentication (WebAuthn/FIDO2/smartcard)
        if (require_phishing_resistant or matched.intersection(PRIVILEGED_ROLES)) and (
            principal.subject_type == "staff" and not principal.phishing_resistant_auth
        ):
            record_access_audit(
                db,
                trace_id=trace_id,
                actor_id=principal.identity_id,
                actor_role=",".join(principal.roles),
                action=f"{request.method}:{request.url.path}",
                resource_type="endpoint",
                resource_id=request.url.path,
                decision="DENY",
                reason="Phishing-resistant authentication required for privileged role",
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Phishing-resistant authentication is required for privileged roles.",
            )

        return principal

    return _dependency


def verify_case_access(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    owner_identity_id: str,
    service_code: str,
    department_code: str | None = None,
    trace_id: str = "unknown",
    resource_id: str = "case",
) -> str:
    """Enforces record-level ownership, verified delegation, or authorized frontline/manager access.

    Explicitly DENIES IT_OPS from routine case reading (Page 4, 11).
    Returns the authorization basis string or raises 403.
    """
    roles = set(principal.roles)

    # Hard invariant: Infrastructure / IT Operations access confers NO routine case-reading permission
    if Role.IT_OPS.value in roles and not roles.intersection(
        {Role.FRONTLINE_AGENT.value, Role.DEPARTMENT_MANAGER.value}
    ):
        record_access_audit(
            db,
            trace_id=trace_id,
            actor_id=principal.identity_id,
            actor_role=Role.IT_OPS.value,
            action="case.read",
            resource_type="case",
            resource_id=resource_id,
            decision="DENY",
            reason="IT operations has no routine case-reading permission",
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Infrastructure access confers no routine case-reading permission.",
        )

    # 1. Direct record owner
    if principal.identity_id == owner_identity_id:
        return "owner"

    # 2. Active, scoped, unexpired delegated representative
    now = datetime.now(timezone.utc)
    delegation = db.execute(
        select(DelegatedAuthority).where(
            DelegatedAuthority.principal_identity_id == owner_identity_id,
            DelegatedAuthority.representative_identity_id == principal.identity_id,
            DelegatedAuthority.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if delegation is not None and _as_utc(delegation.expires_at) > now:
        if not delegation.service_scope or service_code in delegation.service_scope:
            record_access_audit(
                db,
                trace_id=trace_id,
                actor_id=principal.identity_id,
                actor_role="delegated_representative",
                action="case.read",
                resource_type="case",
                resource_id=resource_id,
                decision="ALLOW",
                reason=f"Delegation ref {delegation.authority_document_ref}",
            )
            return "delegated_representative"

    # 3. Authorized frontline agent or department manager scoped to department
    if roles.intersection({Role.FRONTLINE_AGENT.value, Role.DEPARTMENT_MANAGER.value}):
        if department_code is None or department_code in principal.departments or "*" in principal.departments:
            record_access_audit(
                db,
                trace_id=trace_id,
                actor_id=principal.identity_id,
                actor_role=",".join(principal.roles),
                action="case.read",
                resource_type="case",
                resource_id=resource_id,
                decision="ALLOW",
                reason="Authorized departmental casework access",
            )
            return "departmental_staff"

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=principal.identity_id,
        actor_role=",".join(principal.roles) or "none",
        action="case.read",
        resource_type="case",
        resource_id=resource_id,
        decision="DENY",
        reason="Ownership, delegation, or department scope check failed",
    )
    db.commit()
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied to this case record.",
    )
