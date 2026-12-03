"""Durable Outbox Worker: CRM delivery, unknown-outcome reconciliation, manual-verification halt (Page 10)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.casework.service import enqueue_generic_notification
from app.db.models import CaseSubmission, OutboxEvent, WorkQueueItem
from app.integrations.adapters import AuthoritativeCrmClient
from app.security.crypto import payload_sha256


def process_outbox_batch(
    db: Session,
    *,
    crm_client: AuthoritativeCrmClient | None = None,
    max_attempts: int = 3,
) -> dict[str, int]:
    """Processes pending outbox events with safe timeout reconciliation (Page 10).

    - After a timeout / prior attempt, ALWAYS queries CRM by external reference BEFORE retrying.
    - Compares canonical payload hash before accepting reconciliation; halts into manual verification on conflict.
    - Stops automatic resubmission if CRM cannot reconcile safely after max_attempts.
    """
    client = crm_client or AuthoritativeCrmClient()
    now = datetime.now(timezone.utc)
    stmt = (
        select(OutboxEvent)
        .where(OutboxEvent.status == "pending", OutboxEvent.available_at <= now)
        .order_by(OutboxEvent.created_at.asc())
        .limit(20)
    )
    if str(db.get_bind().url).startswith("postgresql"):
        stmt = stmt.with_for_update(skip_locked=True)

    events = db.execute(stmt).scalars().all()
    stats = {"confirmed": 0, "reconciled": 0, "deferred": 0, "manual_verification": 0}

    for ev in events:
        sub = db.get(CaseSubmission, ev.aggregate_id)
        if sub is None:
            ev.status = "failed"
            ev.last_error = "Missing CaseSubmission aggregate"
            continue

        # 1. If a previous attempt timed out / had unknown outcome, query CRM by external ref BEFORE retry
        if ev.attempts > 0:
            found = client.query_by_external_reference(db, tracking_reference=sub.tracking_reference)
            if found and found.get("case_id"):
                remote_hash = found.get("payload_sha256")
                if remote_hash and remote_hash != sub.payload_sha256:
                    # Payload hash mismatch -> STOP automatic resubmission and escalate to manual verification
                    _escalate_manual_verification(db, ev, sub, "CRM payload hash mismatch during reconciliation.")
                    stats["manual_verification"] += 1
                    continue
                sub.official_crm_case_id = str(found["case_id"])
                sub.submission_state = "confirmed"
                sub.public_status = str(found.get("status", "RECEIVED"))
                sub.source_timestamp = now
                ev.status = "dispatched"
                stats["reconciled"] += 1
                continue

        # 2. Dispatch with original idempotency key
        ev.attempts += 1
        resp = client.submit_case(
            db,
            tracking_reference=sub.tracking_reference,
            idempotency_key=ev.idempotency_key,
            payload={**ev.payload, "payload_sha256": payload_sha256(ev.payload)},
        )

        if resp.outcome == "confirmed" and resp.official_crm_case_id:
            sub.official_crm_case_id = resp.official_crm_case_id
            sub.submission_state = "confirmed"
            sub.public_status = resp.public_status or "RECEIVED"
            if resp.responsible_office:
                sub.responsible_office = resp.responsible_office
            sub.source_timestamp = now
            steps = list(sub.completed_steps or [])
            steps.append(f"Confirmed by authoritative CRM ({resp.official_crm_case_id})")
            sub.completed_steps = steps
            ev.status = "dispatched"
            enqueue_generic_notification(
                db,
                identity_id=sub.owner_identity_id,
                dedup_key=f"crm_confirmed:{sub.tracking_reference}",
                portal_path=f"/en/private/cases/{sub.tracking_reference}",
            )
            stats["confirmed"] += 1
        elif resp.outcome == "unavailable":
            # CRM not configured yet; leave preserved durably for later replay
            ev.last_error = resp.error
            ev.available_at = now + timedelta(minutes=5)
            stats["deferred"] += 1
        elif resp.outcome == "rejected" or ev.attempts >= max_attempts:
            _escalate_manual_verification(
                db, ev, sub, resp.error or "CRM could not confirm or reconcile submission safely."
            )
            stats["manual_verification"] += 1
        else:
            ev.last_error = resp.error
            ev.available_at = now + timedelta(seconds=30 * ev.attempts)
            stats["deferred"] += 1

    db.commit()
    return stats


def _escalate_manual_verification(
    db: Session, ev: OutboxEvent, sub: CaseSubmission, reason: str
) -> None:
    ev.status = "manual_verification"
    ev.last_error = reason
    sub.submission_state = "manual_verification_required"
    sub.public_status = "PENDING_MANUAL_VERIFICATION"
    sub.next_action = (
        "Automatic CRM confirmation was paused to prevent duplicates. "
        "Operations staff have been assigned to verify your submission."
    )
    q = db.execute(
        select(WorkQueueItem).where(WorkQueueItem.case_tracking_ref == sub.tracking_reference)
    ).scalar_one_or_none()
    if q:
        q.urgency_level = max(q.urgency_level, 2)
        q.escalated_to_lead = True
        q.referral_reason = f"[MANUAL CRM RECONCILIATION REQUIRED] {reason}"
