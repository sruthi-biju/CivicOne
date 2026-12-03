"""Isolated policy publishing worker for scheduled publications & candidate index validation (Page 5, 7)."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import PolicyDocument
from app.publishing.service import publish_signed_manifest


def run_scheduled_publishing_once(db: Session) -> list[str]:
    """Publishes any independently approved documents whose scheduled_publish_at has arrived."""
    now = datetime.now(timezone.utc)
    due_docs = db.execute(
        select(PolicyDocument).where(
            PolicyDocument.status == "approved",
            PolicyDocument.approved_by.is_not(None),
            PolicyDocument.scheduled_publish_at.is_not(None),
            PolicyDocument.scheduled_publish_at <= now,
        )
    ).scalars().all()

    if not due_docs:
        return []

    # Group publication under a single atomic signed release manifest
    version_tag = f"sched-{now.strftime('%Y%m%d%H%M%S')}"
    approver_id = due_docs[0].approved_by or "system-approver"
    manifest, _ = publish_signed_manifest(
        db,
        release_version=version_tag,
        publisher_id="publishing-worker",
        approver_id=approver_id,
        trace_id=f"worker-{version_tag}",
    )
    db.commit()
    return [manifest.manifest_id]
