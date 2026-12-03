"""Tamper-evident hash-chained audit logging & separated CERT-In 180-day ICT logs (Page 11, 13, 15)."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AccessAuditLog, CertInIctLog, PrivateCaseAuditLog

GENESIS_HASH = "0" * 64

# Patterns that must never leak into audit reasons or logs
_SENSITIVE_PATTERNS = (
    re.compile(r"https?://[^\s]*?(token|sig|grant|signature)=[^\s&]+", re.IGNORECASE),
    re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),  # 12-digit ID pattern
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
)


def sanitize_log_text(text: str | None) -> str | None:
    if text is None:
        return None
    result = text
    for pat in _SENSITIVE_PATTERNS:
        result = pat.sub("[REDACTED]", result)
    return result[:300]


def hash_client_ip(ip: str | None) -> str:
    raw = (ip or "unknown").encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def record_access_audit(
    db: Session,
    *,
    trace_id: str,
    actor_id: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    decision: str,
    reason: str | None = None,
) -> AccessAuditLog:
    """Appends a hash-chained audit entry. Tampering breaks subsequent entry_hash verification."""
    last = db.execute(select(AccessAuditLog).order_by(desc(AccessAuditLog.seq)).limit(1)).scalar_one_or_none()
    prev_hash = last.entry_hash if last else GENESIS_HASH
    clean_reason = sanitize_log_text(reason)
    now = datetime.now(timezone.utc)

    material = "|".join(
        [
            prev_hash,
            trace_id,
            actor_id,
            actor_role,
            action,
            resource_type,
            resource_id,
            decision,
            clean_reason or "",
            now.isoformat(),
        ]
    )
    entry_hash = hashlib.sha256(material.encode("utf-8")).hexdigest()

    entry = AccessAuditLog(
        trace_id=trace_id,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        decision=decision,
        reason=clean_reason,
        prev_hash=prev_hash,
        entry_hash=entry_hash,
        created_at=now,
    )
    db.add(entry)
    db.flush()
    return entry


def verify_audit_chain(db: Session) -> tuple[bool, int]:
    """Verifies the full tamper-evident hash chain across AccessAuditLog."""
    rows = db.execute(select(AccessAuditLog).order_by(AccessAuditLog.seq.asc())).scalars().all()
    expected_prev = GENESIS_HASH
    for row in rows:
        if row.prev_hash != expected_prev:
            return False, row.seq
        created = row.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        material = "|".join(
            [
                row.prev_hash,
                row.trace_id,
                row.actor_id,
                row.actor_role,
                row.action,
                row.resource_type,
                row.resource_id,
                row.decision,
                row.reason or "",
                created.isoformat(),
            ]
        )
        recomputed = hashlib.sha256(material.encode("utf-8")).hexdigest()
        if recomputed != row.entry_hash:
            return False, row.seq
        expected_prev = row.entry_hash
    return True, len(rows)


def record_private_case_audit(
    db: Session,
    *,
    trace_id: str,
    case_ref: str,
    actor_id: str,
    action: str,
    outcome: str,
) -> PrivateCaseAuditLog:
    entry = PrivateCaseAuditLog(
        trace_id=trace_id,
        case_ref=case_ref,
        actor_id=actor_id,
        action=action,
        outcome=outcome,
    )
    db.add(entry)
    db.flush()
    return entry


def record_cert_in_ict_log(
    db: Session,
    *,
    trace_id: str,
    http_method: str,
    route_template: str,
    status_code: int,
    client_ip: str | None,
    event_category: str = "http_access",
) -> CertInIctLog:
    """Stores 180-day CERT-In ICT security logs strictly separated from chat/case content."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    entry = CertInIctLog(
        trace_id=trace_id,
        http_method=http_method[:10],
        route_template=route_template[:200],
        status_code=status_code,
        client_ip_hash=hash_client_ip(client_ip),
        event_category=event_category,
        retain_until=now + timedelta(days=settings.cert_in_log_retention_days),
        created_at=now,
    )
    db.add(entry)
    db.flush()
    return entry
