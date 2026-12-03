"""Frontline Queue, 3-Panel Agent Assistance, and Department Manager Oversight routes (Page 4, 9)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.logger import record_access_audit
from app.config import get_settings
from app.db.models import (
    CaseSubmission,
    FeedbackReport,
    PolicyDocument,
    PolicyPassage,
    ReleaseManifest,
    WorkQueueItem,
)
from app.db.session import get_db
from app.security.auth import AuthenticatedPrincipal
from app.security.rbac import Role, require_roles

router = APIRouter(prefix="/api/v1/staff", tags=["staff"])


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _suppress_small_group(count: int, threshold: int) -> int | str:
    """Enforces agency small-group disclosure suppression rule (Page 4)."""
    if 0 < count < threshold:
        return f"<{threshold} (suppressed)"
    return count


class QueueActionRequest(BaseModel):
    expected_version: int = Field(..., ge=1)
    action: str = Field(
        ...,
        pattern="^(claim|callback|interpreter_request|transfer|accept_transfer|escalate|resolve)$",
    )
    target_team: str | None = None
    reason: str | None = None


class ManagerReassignRequest(BaseModel):
    expected_version: int = Field(..., ge=1)
    new_team: str = Field(..., min_length=2, max_length=100)
    reason: str = Field(..., min_length=5, max_length=500)


class AgentDraftReviewRequest(BaseModel):
    queue_item_id: str
    draft_public_guidance: str = Field(..., min_length=10)
    cited_passage_ids: list[str] = Field(..., min_length=1)
    agent_reviewed: bool
    correction_notes: str | None = None


# ---- 1. Frontline Queue (Ordered by urgency, deadline, age + Optimistic Locking) ----


@router.get("/frontline/queue")
def get_frontline_queue(
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.FRONTLINE_AGENT, Role.DEPARTMENT_MANAGER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(WorkQueueItem).where(
        WorkQueueItem.status.in_(["open", "claimed", "pending_transfer", "escalated"])
    )
    items = db.execute(stmt).scalars().all()
    if "*" not in principal.departments and principal.departments:
        items = [i for i in items if i.department_code in principal.departments or i.department_code == "CENTRAL_TRIAGE"]

    now = datetime.now(timezone.utc)
    # Order by approved urgency DESC, approaching deadline ASC, age (created_at ASC)
    items.sort(key=lambda i: (-i.urgency_level, _as_utc(i.sla_due_at), _as_utc(i.created_at)))

    return {
        "queue": [
            {
                "id": i.id,
                "case_tracking_ref": i.case_tracking_ref,
                "service_code": i.service_code,
                "department_code": i.department_code,
                "language": i.language,
                "assigned_team": i.assigned_team,
                "claimed_by_staff_id": i.claimed_by_staff_id,
                "pending_transfer_team": i.pending_transfer_team,
                "urgency_level": i.urgency_level,
                "referral_reason": i.referral_reason,
                "previous_steps": i.previous_steps,
                "status": i.status,
                "interpreter_requested": i.interpreter_requested,
                "callback_requested": i.callback_requested,
                "remaining_response_minutes": int((_as_utc(i.sla_due_at) - now).total_seconds() // 60),
                "sla_due_at": _as_utc(i.sla_due_at).isoformat(),
                "version": i.version,
            }
            for i in items
        ]
    }


@router.post("/frontline/queue/{item_id}/action")
def perform_queue_action(
    item_id: str,
    body: QueueActionRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.FRONTLINE_AGENT, Role.DEPARTMENT_MANAGER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Mutates queue item with strict optimistic concurrency lock (`expected_version`) (Page 4)."""
    item = db.get(WorkQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")

    if item.version != body.expected_version:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Concurrent edit conflict: expected version {body.expected_version}, current version is {item.version}. Refresh before retrying.",
        )

    if body.action == "claim":
        item.claimed_by_staff_id = principal.identity_id
        item.status = "claimed"
    elif body.action == "callback":
        item.callback_requested = True
    elif body.action == "interpreter_request":
        item.interpreter_requested = True
    elif body.action == "transfer":
        if not body.target_team:
            raise HTTPException(status_code=400, detail="target_team is required for transfer.")
        # Retain ownership until transfer acceptance (Page 9)
        item.pending_transfer_team = body.target_team
        item.status = "pending_transfer"
    elif body.action == "accept_transfer":
        if not item.pending_transfer_team:
            raise HTTPException(status_code=400, detail="No pending transfer to accept.")
        item.assigned_team = item.pending_transfer_team
        item.pending_transfer_team = None
        item.claimed_by_staff_id = principal.identity_id
        item.transfer_count += 1
        item.status = "claimed"
    elif body.action == "escalate":
        item.escalated_to_lead = True
        item.urgency_level = max(item.urgency_level, 2)
        item.status = "escalated"
    elif body.action == "resolve":
        item.status = "resolved"

    item.version += 1
    item.updated_at = datetime.now(timezone.utc)

    record_access_audit(
        db,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        actor_id=principal.identity_id,
        actor_role=",".join(principal.roles),
        action=f"queue.{body.action}",
        resource_type="work_queue_item",
        resource_id=item.id,
        decision="ALLOW",
        reason=body.reason or f"new_version={item.version}",
    )
    db.commit()
    return {
        "id": item.id,
        "status": item.status,
        "assigned_team": item.assigned_team,
        "pending_transfer_team": item.pending_transfer_team,
        "version": item.version,
    }


# ---- 2. Agent Assistance (3 Strictly Separated Panels: Citizen Context | Verified Sources | Live Case Facts) ----


@router.get("/frontline/assist/{item_id}")
def get_agent_assist_panels(
    item_id: str,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.FRONTLINE_AGENT, Role.DEPARTMENT_MANAGER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    item = db.get(WorkQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")

    active_manifest = db.execute(
        select(ReleaseManifest).where(ReleaseManifest.is_active.is_(True))
    ).scalar_one_or_none()

    # Verified public source excerpts from the same authoritative pool as citizen chat (Page 4)
    verified_excerpts: list[dict[str, Any]] = []
    if active_manifest:
        passages = db.execute(
            select(PolicyPassage).where(
                PolicyPassage.manifest_id == active_manifest.manifest_id,
                PolicyPassage.classification == "PUBLIC",
                PolicyPassage.is_withheld.is_(False),
                PolicyPassage.language.in_([item.language, "en"]),
            )
        ).scalars().all()
        for p in passages:
            if item.service_code in (p.service_tags or []):
                doc = db.get(PolicyDocument, p.policy_document_id)
                verified_excerpts.append(
                    {
                        "passage_id": p.id,
                        "document_id": doc.document_id if doc else "",
                        "version": doc.version if doc else "",
                        "issuer": doc.issuer if doc else "",
                        "section_heading": p.section_heading,
                        "excerpt": p.passage_text,
                    }
                )

    case_sub = (
        db.get(CaseSubmission, item.case_tracking_ref) if item.case_tracking_ref else None
    )
    live_case_facts = (
        {
            "tracking_reference": case_sub.tracking_reference,
            "official_crm_case_id": case_sub.official_crm_case_id,
            "submission_state": case_sub.submission_state,
            "public_status": case_sub.public_status,
            "responsible_office": case_sub.responsible_office,
            "sla_started_at": _as_utc(case_sub.sla_started_at).isoformat(),
            "published_due_date": _as_utc(case_sub.published_due_date).isoformat()
            if case_sub.published_due_date
            else None,
            "transition_history": case_sub.transition_history,
        }
        if case_sub
        else None
    )

    return {
        "queue_item_id": item.id,
        "version": item.version,
        "panel_1_citizen_approved_context": item.citizen_approved_context,
        "panel_2_verified_source_excerpts": verified_excerpts[:10],
        "panel_3_live_case_facts": live_case_facts,
        "review_policy": "Personal fields may only be merged in the authoritative case application. Agent review is mandatory before sending.",
    }


@router.post("/frontline/assist/review-send")
def record_reviewed_agent_guidance(
    body: AgentDraftReviewRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(
        require_roles(Role.FRONTLINE_AGENT, Role.DEPARTMENT_MANAGER)
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if not body.agent_reviewed:
        raise HTTPException(
            status_code=400, detail="Explicit agent review confirmation is required before sending."
        )
    record_access_audit(
        db,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        actor_id=principal.identity_id,
        actor_role=",".join(principal.roles),
        action="agent_assist.reviewed_send",
        resource_type="work_queue_item",
        resource_id=body.queue_item_id,
        decision="ALLOW",
        reason=f"citations={len(body.cited_passage_ids)} corrected={bool(body.correction_notes)}",
    )
    db.commit()
    return {
        "recorded": True,
        "queue_item_id": body.queue_item_id,
        "correction_logged": bool(body.correction_notes),
    }


# ---- 3. Department Manager Oversight (Small-Group Suppression, Reassign, Escalations, Disputed Closures) ----


@router.get("/manager/overview")
def get_department_manager_overview(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.DEPARTMENT_MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    k = settings.small_group_suppression_threshold
    now = datetime.now(timezone.utc)

    items = db.execute(select(WorkQueueItem)).scalars().all()
    if "*" not in principal.departments and principal.departments:
        items = [i for i in items if i.department_code in principal.departments]

    open_items = [i for i in items if i.status not in {"resolved", "closed"}]
    unassigned = [i for i in open_items if i.claimed_by_staff_id is None]
    overdue = [i for i in open_items if _as_utc(i.sla_due_at) < now]
    transfer_loops = [i for i in open_items if i.transfer_count >= 2]
    disputed = [i for i in items if i.disputed_closure]
    escalations = [i for i in open_items if i.escalated_to_lead]

    lang_counts = Counter(i.language for i in open_items)
    team_counts = Counter(i.assigned_team for i in open_items)

    complaints = db.execute(
        select(FeedbackReport).where(
            FeedbackReport.routed_to_role == "supervisor",
            FeedbackReport.status == "open",
        )
    ).scalars().all()

    return {
        "disclosure_suppression_threshold": k,
        "metrics": {
            "open_backlog_count": _suppress_small_group(len(open_items), k),
            "unassigned_count": _suppress_small_group(len(unassigned), k),
            "overdue_count": _suppress_small_group(len(overdue), k),
            "transfer_loops_count": _suppress_small_group(len(transfer_loops), k),
            "escalations_count": _suppress_small_group(len(escalations), k),
            "disputed_closures_count": _suppress_small_group(len(disputed), k),
            "by_language": {lang: _suppress_small_group(cnt, k) for lang, cnt in lang_counts.items()},
            "by_team": {team: _suppress_small_group(cnt, k) for team, cnt in team_counts.items()},
        },
        "supervisor_complaints": [
            {
                "id": c.id,
                "report_type": c.report_type,
                "service_code": c.service_code,
                "language": c.language,
                "summary": c.summary,
                "due_at": _as_utc(c.due_at).isoformat(),
            }
            for c in complaints
        ],
    }


@router.post("/manager/queue/{item_id}/reassign")
def manager_reassign_queue_item(
    item_id: str,
    body: ManagerReassignRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.DEPARTMENT_MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Reassigns work with mandatory reason while preserving original SLA clock (Page 4, 9)."""
    item = db.get(WorkQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found.")
    if item.version != body.expected_version:
        raise HTTPException(status_code=409, detail="Concurrent edit conflict on queue item.")

    previous_team = item.assigned_team
    item.assigned_team = body.new_team
    item.claimed_by_staff_id = None
    item.pending_transfer_team = None
    item.transfer_count += 1
    item.version += 1
    item.updated_at = datetime.now(timezone.utc)
    # Note: item.sla_due_at is explicitly preserved!

    record_access_audit(
        db,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        actor_id=principal.identity_id,
        actor_role=Role.DEPARTMENT_MANAGER.value,
        action="manager.reassign",
        resource_type="work_queue_item",
        resource_id=item.id,
        decision="ALLOW",
        reason=f"{previous_team}->{body.new_team}: {body.reason}",
    )
    db.commit()
    return {
        "id": item.id,
        "assigned_team": item.assigned_team,
        "sla_due_at_preserved": _as_utc(item.sla_due_at).isoformat(),
        "version": item.version,
    }
