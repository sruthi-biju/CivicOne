"""Tracked Deletion Evidence, Legal Hold enforcement, and Restore Tombstone Replay worker (Page 6, 13)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    CaseDraft,
    CaseSubmission,
    CitizenAttachment,
    DeletionJob,
    DeletionTombstone,
    LegalHold,
    SavedConversation,
)
from app.storage.buckets import SeparatedObjectStore, StorageBucket


def _active_legal_hold(db: Session, record_type: str, record_id: str) -> LegalHold | None:
    return db.execute(
        select(LegalHold).where(
            LegalHold.record_type == record_type,
            LegalHold.record_id == record_id,
            LegalHold.released_at.is_(None),
        )
    ).scalar_one_or_none()


def execute_deletion_job(
    db: Session, store: SeparatedObjectStore, job_id: str
) -> DeletionJob:
    """Purges eligible chats, drafts, and attachments while honoring legal holds and recording tombstones."""
    job = db.get(DeletionJob, job_id)
    if job is None:
        raise ValueError("Deletion job not found.")

    removed: list[dict[str, str]] = []
    retained: list[dict[str, str]] = []
    now = datetime.now(timezone.utc)

    # 1. Saved Conversations
    if "conversations" in (job.requested_scope or []):
        convs = db.execute(
            select(SavedConversation).where(
                SavedConversation.identity_id == job.identity_id,
                SavedConversation.is_deleted.is_(False),
            )
        ).scalars().all()
        for c in convs:
            hold = _active_legal_hold(db, "saved_conversation", c.id)
            if hold:
                retained.append(
                    {
                        "record_type": "saved_conversation",
                        "record_id": c.id,
                        "reason": f"Retained under active legal hold ({hold.authority_ref}) until review {hold.review_date.isoformat()}",
                    }
                )
            else:
                c.turns = []
                c.title = "[PURGED]"
                c.is_deleted = True
                db.add(
                    DeletionTombstone(
                        record_type="saved_conversation",
                        record_id=c.id,
                        deletion_job_id=job.id,
                        deleted_at=now,
                    )
                )
                removed.append({"record_type": "saved_conversation", "record_id": c.id})

    # 2. Unsubmitted Case Drafts
    if "drafts" in (job.requested_scope or []):
        drafts = db.execute(
            select(CaseDraft).where(
                CaseDraft.owner_identity_id == job.identity_id,
                CaseDraft.is_frozen.is_(False),
            )
        ).scalars().all()
        for d in drafts:
            hold = _active_legal_hold(db, "case_draft", d.id)
            if hold:
                retained.append(
                    {
                        "record_type": "case_draft",
                        "record_id": d.id,
                        "reason": f"Retained under legal hold ({hold.authority_ref})",
                    }
                )
            else:
                db.delete(d)
                db.add(
                    DeletionTombstone(
                        record_type="case_draft",
                        record_id=d.id,
                        deletion_job_id=job.id,
                        deleted_at=now,
                    )
                )
                removed.append({"record_type": "case_draft", "record_id": d.id})

    # 3. Citizen Attachments (not linked to active legal holds)
    if "attachments" in (job.requested_scope or []):
        atts = db.execute(
            select(CitizenAttachment).where(
                CitizenAttachment.owner_identity_id == job.identity_id,
                CitizenAttachment.quarantine_status != "deleted",
            )
        ).scalars().all()
        for a in atts:
            hold = _active_legal_hold(db, "citizen_attachment", a.id)
            if hold:
                retained.append(
                    {
                        "record_type": "citizen_attachment",
                        "record_id": a.id,
                        "reason": f"Retained under legal hold ({hold.authority_ref})",
                    }
                )
            else:
                store.delete_object(StorageBucket.CITIZEN_ATTACHMENTS, a.storage_key)
                if a.preview_storage_key:
                    store.delete_object(StorageBucket.CITIZEN_ATTACHMENTS, a.preview_storage_key)
                a.quarantine_status = "deleted"
                a.extracted_fields = {}
                db.add(
                    DeletionTombstone(
                        record_type="citizen_attachment",
                        record_id=a.id,
                        deletion_job_id=job.id,
                        deleted_at=now,
                    )
                )
                removed.append({"record_type": "citizen_attachment", "record_id": a.id})

    # 4. Always transparently explain separately retained official submitted case records (Page 3, 6)
    official_cases = db.execute(
        select(CaseSubmission).where(CaseSubmission.owner_identity_id == job.identity_id)
    ).scalars().all()
    for sub in official_cases:
        retained.append(
            {
                "record_type": "official_case_record",
                "record_id": sub.official_crm_case_id or sub.tracking_reference,
                "reason": "Official submitted municipal case records are governed by statutory public-records retention schedules and cannot be erased via chat deletion.",
            }
        )

    job.removed_summary = removed
    job.retained_summary = retained
    job.status = "partial_legal_hold" if any("legal hold" in r["reason"].lower() for r in retained) else "completed"
    job.completed_at = now
    db.flush()
    return job


def replay_deletion_tombstones_after_restore(
    db: Session, store: SeparatedObjectStore
) -> dict[str, int]:
    """Replays all DeletionTombstone records after backup restoration before reopening access (Page 6, 13)."""
    tombstones = db.execute(select(DeletionTombstone)).scalars().all()
    replayed = 0
    for ts in tombstones:
        if ts.record_type == "saved_conversation":
            conv = db.get(SavedConversation, ts.record_id)
            if conv and not conv.is_deleted:
                conv.turns = []
                conv.title = "[PURGED_ON_RESTORE_REPLAY]"
                conv.is_deleted = True
                replayed += 1
        elif ts.record_type == "case_draft":
            draft = db.get(CaseDraft, ts.record_id)
            if draft:
                db.delete(draft)
                replayed += 1
        elif ts.record_type == "citizen_attachment":
            att = db.get(CitizenAttachment, ts.record_id)
            if att and att.quarantine_status != "deleted":
                store.delete_object(StorageBucket.CITIZEN_ATTACHMENTS, att.storage_key)
                if att.preview_storage_key:
                    store.delete_object(StorageBucket.CITIZEN_ATTACHMENTS, att.preview_storage_key)
                att.quarantine_status = "deleted"
                att.extracted_fields = {}
                replayed += 1
    db.commit()
    return {"tombstones_checked": len(tombstones), "records_repurged": replayed}
