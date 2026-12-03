"""IT Operations, Public Status Page, Deletion Evidence, and Legal Hold routes (Page 4, 6, 12, 13)."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.logger import record_access_audit, verify_audit_chain
from app.config import get_settings
from app.db.models import (
    AdapterRegistration,
    DeletionJob,
    LegalHold,
    OutboxEvent,
    ReleaseManifest,
    ServiceControl,
    TelemetrySample,
    WorkQueueItem,
)
from app.db.session import get_db
from app.integrations.adapters import register_adapter_contract
from app.publishing.service import rollback_to_manifest
from app.security.auth import AuthenticatedPrincipal, require_authenticated, require_step_up
from app.security.rbac import Role, require_roles
from app.storage.buckets import SeparatedObjectStore

# Import deletion worker helper cleanly via relative/sys path safe import
import sys
from pathlib import Path

_WORKERS_DIR = str(Path(__file__).resolve().parents[3] / "workers")
if _WORKERS_DIR not in sys.path:
    sys.path.append(_WORKERS_DIR)

from deletion_worker import execute_deletion_job, replay_deletion_tombstones_after_restore  # noqa: E402
from outbox_worker import process_outbox_batch  # noqa: E402

router = APIRouter(tags=["operations"])


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 2)


class ServiceControlUpdate(BaseModel):
    control_key: str = Field(..., min_length=3, max_length=80)
    is_suspended: bool
    reason: str = Field(..., min_length=3, max_length=500)
    rate_limit_rpm: int | None = Field(default=None, ge=1)


class DeletionRequestBody(BaseModel):
    scope: list[str] = Field(default=["conversations", "drafts", "attachments"])


class LegalHoldRequest(BaseModel):
    record_type: str = Field(..., pattern="^(saved_conversation|case_draft|citizen_attachment)$")
    record_id: str
    authority_ref: str = Field(..., min_length=3)
    review_date: date


# ---- Independent Public Status Endpoint (Page 13) ----


@router.get("/api/v1/status")
def public_service_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Independent public status endpoint exposing only safe operational status & suspensions."""
    settings = get_settings()
    active_manifest = db.execute(
        select(ReleaseManifest).where(ReleaseManifest.is_active.is_(True))
    ).scalar_one_or_none()
    suspended = db.execute(
        select(ServiceControl).where(ServiceControl.is_suspended.is_(True))
    ).scalars().all()

    return {
        "status": "degraded" if suspended else "operational",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "jurisdiction_country": settings.jurisdiction_country,
        "municipality_code": settings.municipality_code,
        "active_policy_release": active_manifest.version if active_manifest else None,
        "active_suspensions": [
            {"control_key": s.control_key, "reason": s.reason} for s in suspended
        ],
        "integrations": settings.adapter_status_map(),
    }


# ---- IT Operations Workspace (Redacted traces only; NO routine case reading) ----


@router.get("/api/v1/ops/dashboard")
def get_it_ops_dashboard(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    # Latency p50/p95/p99 by route & cost per confirmed resolution (Page 12)
    samples = db.execute(select(TelemetrySample).order_by(TelemetrySample.created_at.desc()).limit(2000)).scalars().all()
    by_route: dict[str, list[float]] = {}
    total_cost = 0.0
    confirmed_resolutions = 0
    unknown_outcomes = 0
    for s in samples:
        by_route.setdefault(s.route_name, []).append(s.latency_ms)
        total_cost += s.cost_usd
        if s.verified_resolution is True:
            confirmed_resolutions += 1
        elif s.verified_resolution is None:
            unknown_outcomes += 1

    latency_summary = {}
    for route, vals in by_route.items():
        sv = sorted(vals)
        latency_summary[route] = {
            "count": len(sv),
            "p50_ms": _percentile(sv, 50),
            "p95_ms": _percentile(sv, 95),
            "p99_ms": _percentile(sv, 99),
        }

    # Index freshness & release history
    manifests = db.execute(
        select(ReleaseManifest).order_by(ReleaseManifest.created_at.desc()).limit(10)
    ).scalars().all()
    active_manifest = next((m for m in manifests if m.is_active), None)

    # Queue age & pending outbox count (aggregate only — zero case payload!)
    pending_outbox = db.execute(
        select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == "pending")
    ).scalar_one()
    manual_reconcile = db.execute(
        select(func.count()).select_from(OutboxEvent).where(OutboxEvent.status == "manual_verification")
    ).scalar_one()
    open_queue = db.execute(
        select(func.count()).select_from(WorkQueueItem).where(WorkQueueItem.status.in_(["open", "claimed"]))
    ).scalar_one()

    controls = db.execute(select(ServiceControl)).scalars().all()
    adapters = db.execute(select(AdapterRegistration)).scalars().all()
    chain_ok, chain_len = verify_audit_chain(db)

    return {
        "dependency_status": settings.adapter_status_map(),
        "audit_chain_integrity": {"valid": chain_ok, "entries": chain_len},
        "index_freshness": {
            "active_manifest_id": active_manifest.manifest_id if active_manifest else None,
            "active_version": active_manifest.version if active_manifest else None,
            "published_at": active_manifest.created_at.isoformat() if active_manifest else None,
            "passage_count": active_manifest.passage_count if active_manifest else 0,
        },
        "queues": {
            "pending_outbox_events": pending_outbox,
            "manual_crm_reconciliation_pending": manual_reconcile,
            "open_staff_queue_items": open_queue,
        },
        "latency_by_route": latency_summary,
        "cost_model": {
            "measured_usage_usd": round(total_cost, 4),
            "confirmed_resolutions": confirmed_resolutions,
            "unknown_outcomes_reported_separately": unknown_outcomes,
            "cost_per_confirmed_resolution_usd": (
                round(total_cost / confirmed_resolutions, 4) if confirmed_resolutions > 0 else None
            ),
        },
        "service_controls": [
            {
                "control_key": c.control_key,
                "is_suspended": c.is_suspended,
                "reason": c.reason,
                "rate_limit_rpm": c.rate_limit_rpm,
                "updated_by": c.updated_by,
            }
            for c in controls
        ],
        "registered_adapters": [
            {
                "adapter_name": a.adapter_name,
                "adapter_type": a.adapter_type,
                "business_owner": a.business_owner,
                "is_enabled": a.is_enabled,
                "freshness_sla_seconds": a.freshness_sla_seconds,
            }
            for a in adapters
        ],
        "release_history": [
            {
                "manifest_id": m.manifest_id,
                "version": m.version,
                "is_active": m.is_active,
                "is_legally_valid": m.is_legally_valid,
                "created_at": m.created_at.isoformat(),
            }
            for m in manifests
        ],
        "case_reading_permission": False,
        "generated_at": now.isoformat(),
    }


@router.post("/api/v1/ops/controls")
def update_service_control(
    body: ServiceControlUpdate,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Scoped service suspension, generation kill-switch, or adaptive traffic control (Page 4, 11)."""
    ctrl = db.get(ServiceControl, body.control_key)
    if ctrl is None:
        ctrl = ServiceControl(
            control_key=body.control_key,
            is_suspended=body.is_suspended,
            reason=body.reason,
            rate_limit_rpm=body.rate_limit_rpm,
            updated_by=principal.identity_id,
        )
        db.add(ctrl)
    else:
        ctrl.is_suspended = body.is_suspended
        ctrl.reason = body.reason
        ctrl.rate_limit_rpm = body.rate_limit_rpm
        ctrl.updated_by = principal.identity_id
        ctrl.updated_at = datetime.now(timezone.utc)

    record_access_audit(
        db,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        actor_id=principal.identity_id,
        actor_role=Role.IT_OPS.value,
        action="ops.control_update",
        resource_type="service_control",
        resource_id=body.control_key,
        decision="ALLOW",
        reason=f"suspended={body.is_suspended} reason={body.reason}",
    )
    db.commit()
    return {"control_key": ctrl.control_key, "is_suspended": ctrl.is_suspended, "reason": ctrl.reason}


@router.post("/api/v1/ops/manifests/{manifest_id}/rollback")
def ops_rollback_manifest(
    manifest_id: str,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        m = rollback_to_manifest(
            db,
            target_manifest_id=manifest_id,
            actor_id=principal.identity_id,
            trace_id=getattr(request.state, "trace_id", "unknown"),
        )
        db.commit()
        return {"active_manifest_id": m.manifest_id, "version": m.version}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/v1/ops/outbox/replay")
def ops_replay_outbox(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return process_outbox_batch(db)


@router.post("/api/v1/ops/adapters", status_code=status.HTTP_201_CREATED)
def ops_register_adapter(
    contract: dict[str, Any],
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        reg = register_adapter_contract(db, contract)
        db.commit()
        return {"adapter_name": reg.adapter_name, "is_enabled": reg.is_enabled}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---- Resident Deletion Evidence & Legal Holds (Page 6, 13) ----


@router.post("/api/v1/private/deletions", status_code=status.HTTP_201_CREATED)
def request_resident_deletion(
    body: DeletionRequestBody,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Runs tracked erasure job and returns transparent evidence of removed vs retained items (Page 6)."""
    job = DeletionJob(
        identity_id=principal.identity_id,
        requested_scope=body.scope,
        status="queued",
    )
    db.add(job)
    db.flush()

    store = SeparatedObjectStore()
    completed = execute_deletion_job(db, store, job.id)
    record_access_audit(
        db,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        actor_id=principal.identity_id,
        actor_role="citizen",
        action="privacy.deletion_execute",
        resource_type="deletion_job",
        resource_id=completed.id,
        decision="ALLOW",
        reason=f"removed={len(completed.removed_summary)} retained={len(completed.retained_summary)}",
    )
    db.commit()
    return {
        "deletion_job_id": completed.id,
        "status": completed.status,
        "removed": completed.removed_summary,
        "retained": completed.retained_summary,
    }


@router.post("/api/v1/ops/legal-holds", status_code=status.HTTP_201_CREATED)
def place_legal_hold(
    body: LegalHoldRequest,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.SECURITY_LEAD, Role.DEPARTMENT_MANAGER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    hold = LegalHold(
        record_type=body.record_type,
        record_id=body.record_id,
        authority_ref=body.authority_ref,
        placed_by=principal.identity_id,
        review_date=body.review_date,
    )
    db.add(hold)
    db.commit()
    return {"legal_hold_id": hold.id, "review_date": hold.review_date.isoformat()}


@router.post("/api/v1/ops/restore/replay-deletions")
def ops_replay_deletions_after_restore(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.IT_OPS, Role.SECURITY_LEAD)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    store = SeparatedObjectStore()
    return replay_deletion_tombstones_after_restore(db, store)
