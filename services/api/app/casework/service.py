"""Casework service: one-use handoff, drafts, idempotent POST /cases, outbox, SLA clocks, webhooks (Page 3, 9, 10)."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.logger import record_access_audit, record_private_case_audit
from app.config import get_settings
from app.db.models import (
    CaseDraft,
    CaseSubmission,
    HandoffToken,
    InboundWebhookEvent,
    NotificationDelivery,
    NotificationPreference,
    OutboxEvent,
    ReleaseManifest,
    SavedConversation,
    ServiceDirectoryEntry,
    WorkQueueItem,
)
from app.security.auth import AuthenticatedPrincipal
from app.security.crypto import payload_sha256
from app.security.rbac import verify_case_access


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def compute_sla_deadline(
    started_at: datetime,
    business_hours: int = 48,
    holiday_dates: set[str] | None = None,
) -> datetime:
    """Computes SLA deadline respecting weekends and official municipal holidays (Page 9)."""
    holidays = holiday_dates or set()
    cursor = _as_utc(started_at)
    remaining = business_hours
    while remaining > 0:
        cursor += timedelta(hours=1)
        if cursor.weekday() >= 5 or cursor.date().isoformat() in holidays:
            continue
        remaining -= 1
    return cursor


def create_one_use_handoff_token(
    db: Session,
    *,
    service_code: str,
    approved_public_context: dict[str, Any],
    locale: str,
) -> HandoffToken:
    """Carries ONLY selected service and approved public context across sign-in (Page 3)."""
    settings = get_settings()
    allowed_keys = {"service_code", "topic_code", "jurisdiction_code", "consulted_answer_ids", "consulted_sources"}
    sanitized_context = {k: v for k, v in approved_public_context.items() if k in allowed_keys}
    now = datetime.now(timezone.utc)
    token = HandoffToken(
        token_id=secrets.token_urlsafe(24),
        service_code=service_code,
        approved_public_context=sanitized_context,
        locale=locale,
        expires_at=now + timedelta(seconds=settings.handoff_token_ttl_seconds),
    )
    db.add(token)
    db.flush()
    return token


def consume_one_use_handoff_token(
    db: Session, *, token_id: str, principal: AuthenticatedPrincipal
) -> HandoffToken:
    token = db.get(HandoffToken, token_id)
    now = datetime.now(timezone.utc)
    if token is None:
        raise HTTPException(status_code=404, detail="Handoff reference not found.")
    if token.consumed_at is not None:
        raise HTTPException(status_code=410, detail="One-use handoff reference has already been consumed.")
    if _as_utc(token.expires_at) <= now:
        raise HTTPException(status_code=410, detail="One-use handoff reference has expired.")

    token.consumed_at = now
    token.consumed_by_identity_id = principal.identity_id
    db.flush()
    return token


def reopen_saved_conversation_with_version_check(
    db: Session, *, conversation_id: str, principal: AuthenticatedPrincipal
) -> dict[str, Any]:
    """Reopens saved chat and marks any turns grounded in superseded policy manifests (Page 3)."""
    conv = db.get(SavedConversation, conversation_id)
    if conv is None or conv.is_deleted or conv.identity_id != principal.identity_id:
        raise HTTPException(status_code=404, detail="Saved conversation not found.")

    active_manifest = db.execute(
        select(ReleaseManifest).where(ReleaseManifest.is_active.is_(True))
    ).scalar_one_or_none()
    active_ver = active_manifest.version if active_manifest else None

    superseded = bool(active_ver and conv.policy_manifest_version and conv.policy_manifest_version != active_ver)
    annotated_turns = []
    for turn in conv.turns or []:
        t_copy = dict(turn)
        t_ver = t_copy.get("manifest_version") or conv.policy_manifest_version
        t_copy["is_superseded"] = bool(active_ver and t_ver and t_ver != active_ver)
        annotated_turns.append(t_copy)

    return {
        "id": conv.id,
        "title": conv.title,
        "service_code": conv.service_code,
        "jurisdiction_code": conv.jurisdiction_code,
        "locale": conv.locale,
        "saved_manifest_version": conv.policy_manifest_version,
        "current_manifest_version": active_ver,
        "has_superseded_answers": superseded or any(t["is_superseded"] for t in annotated_turns),
        "official_records_notice": (
            "Deleting this chat removes your saved conversation history here, "
            "but official submitted applications and case records remain retained separately by the agency."
        ),
        "turns": annotated_turns,
    }


def submit_case_idempotently(
    db: Session,
    *,
    principal: AuthenticatedPrincipal,
    draft_id: str,
    draft_revision: int,
    idempotency_key: str,
    trace_id: str,
) -> tuple[CaseSubmission, bool]:
    """Implements Page 10 POST /cases contract.

    - Derives resident identity strictly from authenticated session.
    - Checks existing idempotency_key and compares canonical payload SHA-256 hash.
    - Rejects mutated payload under same key with 409 Conflict.
    - Freezes approved draft revision, persists CaseSubmission + OutboxEvent + WorkQueueItem atomically.
    - Returns 202 tracking reference while CRM acknowledgement is pending.
    """
    draft = db.get(CaseDraft, draft_id)
    if draft is None or draft.owner_identity_id != principal.identity_id:
        raise HTTPException(status_code=404, detail="Approved draft not found for current resident.")
    if draft.revision != draft_revision:
        raise HTTPException(
            status_code=409,
            detail=f"Draft revision mismatch (expected {draft.revision}, received {draft_revision}). Review latest draft before submitting.",
        )

    canonical_payload = {
        "draft_id": draft.id,
        "draft_revision": draft.revision,
        "owner_identity_id": principal.identity_id,
        "service_code": draft.service_code,
        "jurisdiction_code": draft.jurisdiction_code,
        "locale": draft.locale,
        "confirmed_facts": draft.confirmed_facts,
        "unresolved_question": draft.unresolved_question,
        "preferred_channel": draft.preferred_channel,
        "selected_attachment_ids": sorted(draft.selected_attachment_ids or []),
    }
    digest = payload_sha256(canonical_payload)

    # Check idempotency key first
    existing = db.execute(
        select(CaseSubmission).where(CaseSubmission.idempotency_key == idempotency_key)
    ).scalar_one_or_none()
    if existing is not None:
        if existing.payload_sha256 != digest:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key reused with a different payload. Create a new submission key.",
            )
        return existing, False

    now = datetime.now(timezone.utc)
    draft.is_frozen = True
    draft.frozen_at = now

    tracking_ref = f"TRK-{now.strftime('%Y%m%d')}-{secrets.token_hex(4).upper()}"
    sla_due = compute_sla_deadline(now, business_hours=48)

    svc = db.get(ServiceDirectoryEntry, draft.service_code)
    department_code = svc.department_code if svc else "CENTRAL_TRIAGE"
    assigned_team = f"{department_code}_{draft.locale.upper()}" if svc else "CENTRAL_TRIAGE"

    submission = CaseSubmission(
        tracking_reference=tracking_ref,
        draft_id=draft.id,
        draft_revision=draft.revision,
        owner_identity_id=principal.identity_id,
        service_code=draft.service_code,
        jurisdiction_code=draft.jurisdiction_code,
        locale=draft.locale,
        idempotency_key=idempotency_key,
        payload_sha256=digest,
        submission_state="pending_crm_ack",
        official_crm_case_id=None,  # Displayed ONLY after CRM acknowledgement (Page 10)
        public_status="PENDING_CRM_CONFIRMATION",
        responsible_office=draft.recipients_display,
        next_action="Your submission is queued for authoritative CRM confirmation. You will receive an official Case ID once acknowledged.",
        published_due_date=sla_due,
        completed_steps=["Draft reviewed and frozen by resident", "Submission queued durably"],
        transition_history=[
            {"state": "PENDING_CRM_CONFIRMATION", "at": now.isoformat(), "reason": "Submitted by resident"}
        ],
        source_timestamp=now,
        sla_started_at=now,
    )
    db.add(submission)

    # Atomic durable outbox event (Page 10)
    outbox = OutboxEvent(
        event_type="crm.case.submit",
        aggregate_id=tracking_ref,
        idempotency_key=idempotency_key,
        payload=canonical_payload,
        status="pending",
    )
    db.add(outbox)

    # Route into staffed queue (or central triage if unmapped) (Page 9)
    queue_item = WorkQueueItem(
        case_tracking_ref=tracking_ref,
        service_code=draft.service_code,
        jurisdiction_code=draft.jurisdiction_code,
        department_code=department_code,
        language=draft.locale,
        assigned_team=assigned_team,
        urgency_level=1,
        referral_reason=draft.unresolved_question[:300],
        previous_steps=["Citizen reviewed public guidance", "Submitted editable case draft"],
        citizen_approved_context={
            "confirmed_facts": draft.confirmed_facts,
            "sources_consulted": draft.sources_consulted,
            "preferred_channel": draft.preferred_channel,
        },
        sla_due_at=sla_due,
    )
    db.add(queue_item)

    record_private_case_audit(
        db,
        trace_id=trace_id,
        case_ref=tracking_ref,
        actor_id=principal.identity_id,
        action="case.submit",
        outcome="queued_202",
    )
    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=principal.identity_id,
        actor_role=",".join(principal.roles) or "citizen",
        action="case.submit",
        resource_type="case_submission",
        resource_id=tracking_ref,
        decision="ALLOW",
        reason=f"draft_rev={draft.revision}",
    )
    db.flush()
    return submission, True


def get_case_status_sanitized(
    db: Session,
    *,
    case_identifier: str,
    principal: AuthenticatedPrincipal,
    trace_id: str,
    crm_available: bool,
) -> dict[str, Any]:
    """GET /cases/{id} checking ownership/delegation on EVERY read and stripping restricted notes (Page 10)."""
    sub = db.get(CaseSubmission, case_identifier)
    if sub is None:
        sub = db.execute(
            select(CaseSubmission).where(CaseSubmission.official_crm_case_id == case_identifier)
        ).scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=404, detail="Case not found.")

    svc = db.get(ServiceDirectoryEntry, sub.service_code)
    verify_case_access(
        db,
        principal=principal,
        owner_identity_id=sub.owner_identity_id,
        service_code=sub.service_code,
        department_code=svc.department_code if svc else None,
        trace_id=trace_id,
        resource_id=sub.tracking_reference,
    )

    return {
        "tracking_reference": sub.tracking_reference,
        "official_case_id": sub.official_crm_case_id,  # None until CRM confirms
        "submission_state": sub.submission_state,
        "public_status": sub.public_status,
        "responsible_office": sub.responsible_office,
        "completed_steps": sub.completed_steps,
        "next_action": sub.next_action,
        "published_due_date": sub.published_due_date.isoformat() if sub.published_due_date else None,
        "source_timestamp": sub.source_timestamp.isoformat() if sub.source_timestamp else None,
        "transition_history": sub.transition_history,
        "reopen_and_appeal_path": "If you disagree with a decision or closure, submit an appeal or complaint via Speak to staff.",
        "is_last_known_cached_state": not crm_available,
        "live_confirmation_actions_disabled": not crm_available,
    }


def enqueue_generic_notification(
    db: Session,
    *,
    identity_id: str,
    dedup_key: str,
    portal_path: str,
    generic_message: str = "There is an update on your municipal inquiry. Sign in to the secure portal to view details.",
) -> NotificationDelivery:
    """Queues generic portal-pointing notification respecting quiet hours and dedup (Page 9)."""
    existing = db.execute(
        select(NotificationDelivery).where(NotificationDelivery.dedup_key == dedup_key)
    ).scalar_one_or_none()
    if existing:
        return existing

    pref = db.execute(
        select(NotificationPreference).where(
            NotificationPreference.identity_id == identity_id,
            NotificationPreference.verified.is_(True),
        )
    ).scalar_one_or_none()

    settings = get_settings()
    channel = pref.channel if pref else "portal"
    now_ist_hour = (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).hour
    in_quiet_hours = (
        pref is not None
        and pref.quiet_hours_enabled
        and (now_ist_hour >= settings.quiet_hours_start_hour or now_ist_hour < settings.quiet_hours_end_hour)
    )

    delivery = NotificationDelivery(
        identity_id=identity_id,
        dedup_key=dedup_key,
        channel=channel,
        generic_message=generic_message,
        portal_path=portal_path,
        status="deferred_quiet_hours" if (in_quiet_hours and channel != "portal") else "queued",
        missed_surfaced_in_portal=(channel == "portal"),
    )
    db.add(delivery)
    db.flush()
    return delivery


def ingest_authenticated_webhook_event(
    db: Session,
    *,
    event_id: str,
    sender_id: str,
    schema_version: str,
    aggregate_id: str,
    event_timestamp: datetime,
    new_public_status: str,
    next_action: str | None = None,
    official_crm_case_id: str | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """Deduplicates event IDs, rejects stale transitions, preserves original SLA clock (Page 9, 10)."""
    existing = db.get(InboundWebhookEvent, event_id)
    if existing is not None:
        return {"status": "duplicate_ignored", "event_id": event_id}

    sub = db.get(CaseSubmission, aggregate_id)
    if sub is None and official_crm_case_id:
        sub = db.execute(
            select(CaseSubmission).where(CaseSubmission.official_crm_case_id == official_crm_case_id)
        ).scalar_one_or_none()
    if sub is None:
        raise HTTPException(status_code=404, detail="Target case not found for webhook event.")

    ev_ts = _as_utc(event_timestamp)
    if sub.source_timestamp and ev_ts < _as_utc(sub.source_timestamp):
        return {"status": "stale_transition_rejected", "event_id": event_id}

    # Never auto-close solely because assistant replied (Page 9)
    if new_public_status.upper() == "CLOSED" and (reason or "").lower().strip() == "assistant_replied":
        raise HTTPException(
            status_code=400,
            detail="Cases cannot be closed solely because the assistant replied.",
        )

    db.add(
        InboundWebhookEvent(
            event_id=event_id,
            sender_id=sender_id,
            schema_version=schema_version,
            aggregate_id=sub.tracking_reference,
            event_timestamp=ev_ts,
        )
    )

    if official_crm_case_id and not sub.official_crm_case_id:
        sub.official_crm_case_id = official_crm_case_id
        sub.submission_state = "confirmed"

    sub.public_status = new_public_status
    if next_action:
        sub.next_action = next_action
    sub.source_timestamp = ev_ts
    history = list(sub.transition_history or [])
    history.append({"state": new_public_status, "at": ev_ts.isoformat(), "reason": reason or "CRM update"})
    sub.transition_history = history

    enqueue_generic_notification(
        db,
        identity_id=sub.owner_identity_id,
        dedup_key=f"case_event:{event_id}",
        portal_path=f"/en/private/cases/{sub.tracking_reference}",
    )
    db.flush()
    return {"status": "applied", "tracking_reference": sub.tracking_reference, "public_status": sub.public_status}
