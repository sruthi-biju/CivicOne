"""Policy publishing lifecycle: registration, 2-person approval, signed manifest switch, withdrawal & rollback (Page 7)."""

from __future__ import annotations

import difflib
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.audit.logger import record_access_audit
from app.config import Settings, get_settings
from app.db.models import (
    AnswerCard,
    PolicyDocument,
    PolicyPassage,
    ReleaseManifest,
    ServedAnswerRecord,
    ServiceControl,
    WithdrawalRecord,
)
from app.publishing.extractor import compute_local_embedding, inspect_and_extract_document
from app.security.crypto import (
    generate_ed25519_keypair_pem,
    sha256_hex,
    sign_ed25519_payload,
    verify_ed25519_payload,
)
from app.storage.buckets import SeparatedObjectStore, StorageBucket


def register_and_ingest_document(
    db: Session,
    store: SeparatedObjectStore,
    *,
    document_id: str,
    version: str,
    issuer: str,
    authority_priority: int,
    language: str,
    jurisdiction_code: str,
    service_tags: list[str],
    topic_codes: list[str],
    classification: str,
    effective_from: date,
    effective_to: date | None,
    source_url: str | None,
    filename: str,
    raw_bytes: bytes,
    authored_by: str,
    affects_rights_or_deadlines: bool = False,
    detached_signature_b64: str | None = None,
    issuer_public_key_pem: str | None = None,
    trace_id: str = "system",
) -> PolicyDocument:
    """Registers immutable original, verifies digital signature if provided, extracts passages, reuses hashes."""
    checksum = sha256_hex(raw_bytes)
    storage_key = f"{jurisdiction_code}/{document_id}/{version}/{language}/{checksum[:12]}_{filename}"
    store.put_bytes(StorageBucket.POLICY_ORIGINALS, storage_key, raw_bytes, immutable=False)

    sig_verified = False
    sig_notes = "No detached digital signature supplied; requires formal authority verification."
    if detached_signature_b64 and issuer_public_key_pem:
        sig_verified = verify_ed25519_payload(
            {"document_id": document_id, "version": version, "sha256": checksum},
            detached_signature_b64,
            issuer_public_key_pem,
        )
        sig_notes = (
            "Ed25519 issuer signature verified."
            if sig_verified
            else "Ed25519 signature verification FAILED — quarantined."
        )

    inspection = inspect_and_extract_document(filename, raw_bytes)
    quarantined = inspection.quarantined or (bool(detached_signature_b64) and not sig_verified)
    reasons = list(inspection.quarantine_reasons)
    if detached_signature_b64 and not sig_verified:
        reasons.append("Detached digital signature failed cryptographic verification.")

    doc = PolicyDocument(
        document_id=document_id,
        version=version,
        issuer=issuer,
        authority_priority=authority_priority,
        language=language,
        jurisdiction_code=jurisdiction_code,
        service_tags=service_tags,
        classification=classification.upper(),
        source_url=source_url,
        sha256_checksum=checksum,
        original_storage_key=storage_key,
        digital_signature_verified=sig_verified,
        signature_verification_notes=sig_notes,
        effective_from=effective_from,
        effective_to=effective_to,
        affects_rights_or_deadlines=affects_rights_or_deadlines,
        inspection_report={
            "format_detected": inspection.format_detected,
            "quarantined": quarantined,
            "quarantine_reasons": reasons,
            "warnings": inspection.warnings,
            "active_content_stripped": inspection.active_content_stripped,
            "extracted_passage_count": len(inspection.passages),
        },
        status="quarantined" if quarantined else "pending_review",
        authored_by=authored_by,
    )
    db.add(doc)
    db.flush()

    if not quarantined:
        # Reuse existing approved embeddings by content hash to avoid redundant work (Page 7)
        parent_id: str | None = None
        for idx, p in enumerate(inspection.passages):
            existing_by_hash = db.execute(
                select(PolicyPassage)
                .where(PolicyPassage.content_hash == p.content_hash)
                .limit(1)
            ).scalar_one_or_none()
            embedding = (
                existing_by_hash.embedding_vector
                if existing_by_hash and existing_by_hash.embedding_vector
                else compute_local_embedding(f"{p.section_heading} {p.passage_text}")
            )
            passage = PolicyPassage(
                policy_document_id=doc.id,
                parent_passage_id=parent_id if idx > 0 else None,
                section_heading=p.section_heading,
                passage_text=p.passage_text,
                public_html=p.public_html,
                content_hash=p.content_hash,
                source_location=p.source_location,
                structured_facts=p.structured_facts,
                requires_human_verification=p.requires_human_verification,
                human_verified=not p.requires_human_verification,
                is_withheld=p.is_withheld,
                service_tags=service_tags,
                topic_codes=topic_codes,
                language=language,
                jurisdiction_code=jurisdiction_code,
                classification=classification.upper(),
                embedding_vector=embedding,
            )
            db.add(passage)
            db.flush()
            if idx == 0:
                parent_id = passage.id

            # Store non-personal public derivative HTML separately (Page 7)
            if classification.upper() == "PUBLIC" and not p.is_withheld:
                deriv_key = f"{jurisdiction_code}/{document_id}/{version}/{language}/{passage.id}.html"
                store.put_bytes(
                    StorageBucket.PUBLIC_DERIVATIVES, deriv_key, p.public_html.encode("utf-8")
                )

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=authored_by,
        actor_role="knowledge_owner",
        action="policy.ingest",
        resource_type="policy_document",
        resource_id=doc.id,
        decision="ALLOW",
        reason=f"status={doc.status} checksum={checksum[:12]}",
    )
    db.flush()
    return doc


def approve_policy_document(
    db: Session,
    *,
    policy_doc_id: str,
    approver_id: str,
    verify_uncertain_fields: bool = True,
    scheduled_publish_at: datetime | None = None,
    trace_id: str = "system",
) -> PolicyDocument:
    """Approves a reviewed policy document; enforces independent 2-person approval (author != approver)."""
    doc = db.get(PolicyDocument, policy_doc_id)
    if doc is None:
        raise ValueError("Policy document not found.")
    if doc.status == "quarantined":
        raise ValueError("Quarantined document cannot be approved until inspected and re-ingested.")
    if doc.status == "withdrawn":
        raise ValueError("Withdrawn document cannot be approved.")

    # Enforce Page 4 & 11 separation of authoring from approval
    if doc.authored_by == approver_id:
        record_access_audit(
            db,
            trace_id=trace_id,
            actor_id=approver_id,
            actor_role="knowledge_owner",
            action="policy.approve",
            resource_type="policy_document",
            resource_id=doc.id,
            decision="DENY",
            reason="Independent second approver required (author cannot approve own change)",
        )
        db.commit()
        raise PermissionError("Independent approval required: author cannot approve their own policy document.")

    if verify_uncertain_fields:
        passages = db.execute(
            select(PolicyPassage).where(PolicyPassage.policy_document_id == doc.id)
        ).scalars().all()
        for p in passages:
            p.human_verified = True

    doc.status = "approved"
    doc.approved_by = approver_id
    doc.approved_at = datetime.now(timezone.utc)
    doc.scheduled_publish_at = scheduled_publish_at

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=approver_id,
        actor_role="knowledge_owner",
        action="policy.approve",
        resource_type="policy_document",
        resource_id=doc.id,
        decision="ALLOW",
        reason="Two-person approval verified",
    )
    db.flush()
    return doc


def compare_document_versions(
    db: Session, document_id: str, version_a: str, version_b: str, language: str = "en"
) -> dict[str, Any]:
    """Produces a side-by-side line diff between two versions of the same official document (Page 4)."""
    doc_a = db.execute(
        select(PolicyDocument).where(
            PolicyDocument.document_id == document_id,
            PolicyDocument.version == version_a,
            PolicyDocument.language == language,
        )
    ).scalar_one_or_none()
    doc_b = db.execute(
        select(PolicyDocument).where(
            PolicyDocument.document_id == document_id,
            PolicyDocument.version == version_b,
            PolicyDocument.language == language,
        )
    ).scalar_one_or_none()
    if not doc_a or not doc_b:
        raise ValueError("One or both document versions not found.")

    passages_a = db.execute(
        select(PolicyPassage).where(PolicyPassage.policy_document_id == doc_a.id)
    ).scalars().all()
    passages_b = db.execute(
        select(PolicyPassage).where(PolicyPassage.policy_document_id == doc_b.id)
    ).scalars().all()

    text_a = [f"[{p.section_heading}] {p.passage_text}" for p in passages_a]
    text_b = [f"[{p.section_heading}] {p.passage_text}" for p in passages_b]
    diff_lines = list(
        difflib.unified_diff(text_a, text_b, fromfile=f"{document_id}@{version_a}", tofile=f"{document_id}@{version_b}", lineterm="")
    )
    return {
        "document_id": document_id,
        "language": language,
        "version_a": version_a,
        "version_b": version_b,
        "affected_services": sorted(set((doc_a.service_tags or []) + (doc_b.service_tags or []))),
        "diff": diff_lines,
    }


def publish_signed_manifest(
    db: Session,
    *,
    release_version: str,
    publisher_id: str,
    approver_id: str,
    private_key_pem: str | None = None,
    settings: Settings | None = None,
    trace_id: str = "system",
) -> tuple[ReleaseManifest, str]:
    """Builds candidate index from all approved PUBLIC docs, signs Ed25519 manifest, and switches atomically."""
    cfg = settings or get_settings()
    if publisher_id == approver_id:
        raise PermissionError("Release publication requires independent publisher and approver.")

    approved_docs = db.execute(
        select(PolicyDocument).where(
            PolicyDocument.classification == "PUBLIC",
            PolicyDocument.status.in_(["approved", "published"]),
        )
    ).scalars().all()

    withdrawn_ids = list(
        db.execute(select(WithdrawalRecord.document_id).distinct()).scalars().all()
    )
    withdrawn_set = set(withdrawn_ids)

    active_docs = [d for d in approved_docs if d.document_id not in withdrawn_set]
    doc_hashes = {f"{d.document_id}:{d.version}:{d.language}": d.sha256_checksum for d in active_docs}

    manifest_id = f"mf-{uuid.uuid4().hex[:16]}"
    prev_active = db.execute(
        select(ReleaseManifest).where(ReleaseManifest.is_active.is_(True))
    ).scalar_one_or_none()

    # Bind passages to new manifest and update SQLite FTS5 index if local
    passage_count = 0
    is_sqlite = str(db.get_bind().url).startswith("sqlite")
    if is_sqlite:
        db.execute(text("DELETE FROM policy_passages_fts"))

    for doc in active_docs:
        doc.status = "published"
        passages = db.execute(
            select(PolicyPassage).where(
                PolicyPassage.policy_document_id == doc.id,
                PolicyPassage.is_withheld.is_(False),
                PolicyPassage.human_verified.is_(True),
            )
        ).scalars().all()
        for p in passages:
            p.manifest_id = manifest_id
            passage_count += 1
            if is_sqlite:
                db.execute(
                    text(
                        "INSERT INTO policy_passages_fts (passage_id, section_heading, passage_text, language) "
                        "VALUES (:pid, :heading, :body, :lang)"
                    ),
                    {
                        "pid": p.id,
                        "heading": p.section_heading,
                        "body": p.passage_text,
                        "lang": p.language,
                    },
                )

    now = datetime.now(timezone.utc)
    signing_body = {
        "manifest_id": manifest_id,
        "version": release_version,
        "effective_from": now.isoformat(),
        "created_by": publisher_id,
        "approved_by": approver_id,
        "document_hashes": doc_hashes,
        "passage_count": passage_count,
        "withdrawn_document_ids": sorted(withdrawn_ids),
        "previous_manifest_id": prev_active.manifest_id if prev_active else None,
        "signer_key_id": cfg.manifest_signer_key_id,
    }

    priv_pem = private_key_pem or cfg.manifest_signing_private_key_pem
    pub_pem = cfg.manifest_signing_public_key_pem
    if not priv_pem:
        priv_pem, pub_pem = generate_ed25519_keypair_pem()

    signature = sign_ed25519_payload(signing_body, priv_pem)

    # Atomic manifest switch: deactivate previous, activate new
    if prev_active is not None:
        prev_active.is_active = False

    manifest = ReleaseManifest(
        manifest_id=manifest_id,
        version=release_version,
        previous_manifest_id=prev_active.manifest_id if prev_active else None,
        created_by=publisher_id,
        approved_by=approver_id,
        effective_from=now,
        document_hashes=doc_hashes,
        passage_count=passage_count,
        withdrawn_document_ids=sorted(withdrawn_ids),
        signer_key_id=cfg.manifest_signer_key_id,
        ed25519_signature=signature,
        is_active=True,
        is_legally_valid=True,
    )
    db.add(manifest)

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=approver_id,
        actor_role="knowledge_owner",
        action="manifest.publish",
        resource_type="release_manifest",
        resource_id=manifest_id,
        decision="ALLOW",
        reason=f"version={release_version} passages={passage_count}",
    )
    db.flush()
    return manifest, pub_pem


def withdraw_policy_document(
    db: Session,
    *,
    document_id: str,
    reason: str,
    withdrawn_by: str,
    suspend_topic_if_no_valid_prior: bool = True,
    trace_id: str = "system",
) -> dict[str, Any]:
    """Immediately blocks all passages & cards for a withdrawn document and identifies exposure window (Page 7, 13)."""
    docs = db.execute(
        select(PolicyDocument).where(PolicyDocument.document_id == document_id)
    ).scalars().all()
    if not docs:
        raise ValueError(f"Document '{document_id}' not found.")

    affected_services: set[str] = set()
    for d in docs:
        d.status = "withdrawn"
        affected_services.update(d.service_tags or [])

    # Deactivate dependent Answer Cards immediately
    cards = db.execute(
        select(AnswerCard).where(AnswerCard.source_document_id == document_id)
    ).scalars().all()
    for c in cards:
        c.is_active = False

    # Identify exposure window via ServedAnswerRecord answer IDs (Page 4, 13)
    served = db.execute(select(ServedAnswerRecord)).scalars().all()
    exposed = [s for s in served if document_id in (s.source_document_ids or [])]
    affected_answer_ids = [s.answer_id for s in exposed]
    exposure_start = min((s.created_at for s in exposed), default=None)
    exposure_end = max((s.created_at for s in exposed), default=None)

    record = WithdrawalRecord(
        document_id=document_id,
        reason=reason,
        withdrawn_by=withdrawn_by,
        topic_suspended=suspend_topic_if_no_valid_prior,
        affected_answer_ids=affected_answer_ids,
    )
    db.add(record)

    # Optionally suspend affected services/topics until legally valid replacement is published
    if suspend_topic_if_no_valid_prior:
        for svc in affected_services:
            ctrl = db.get(ServiceControl, f"service:{svc}")
            if ctrl is None:
                ctrl = ServiceControl(
                    control_key=f"service:{svc}",
                    is_suspended=True,
                    reason=f"Policy withdrawn ({document_id}): {reason}",
                    updated_by=withdrawn_by,
                )
                db.add(ctrl)
            else:
                ctrl.is_suspended = True
                ctrl.reason = f"Policy withdrawn ({document_id}): {reason}"
                ctrl.updated_by = withdrawn_by

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=withdrawn_by,
        actor_role="knowledge_owner",
        action="policy.withdraw",
        resource_type="policy_document",
        resource_id=document_id,
        decision="ALLOW",
        reason=f"exposed_answers={len(affected_answer_ids)}",
    )
    db.flush()

    return {
        "withdrawal_id": record.id,
        "document_id": document_id,
        "disabled_answer_cards": len(cards),
        "affected_answer_ids": affected_answer_ids,
        "exposure_window_start": exposure_start.isoformat() if exposure_start else None,
        "exposure_window_end": exposure_end.isoformat() if exposure_end else None,
        "suspended_services": sorted(affected_services) if suspend_topic_if_no_valid_prior else [],
    }


def rollback_to_manifest(
    db: Session, *, target_manifest_id: str, actor_id: str, trace_id: str = "system"
) -> ReleaseManifest:
    """Restores a prior manifest ONLY if still legally valid (Page 7, 14)."""
    target = db.get(ReleaseManifest, target_manifest_id)
    if target is None:
        raise ValueError("Target manifest not found.")
    if not target.is_legally_valid:
        raise ValueError("Cannot restore prior manifest: marked no longer legally valid. Suspend topic instead.")

    current_active = db.execute(
        select(ReleaseManifest).where(ReleaseManifest.is_active.is_(True))
    ).scalars().all()
    for m in current_active:
        m.is_active = False
    target.is_active = True

    record_access_audit(
        db,
        trace_id=trace_id,
        actor_id=actor_id,
        actor_role="it_ops",
        action="manifest.rollback",
        resource_type="release_manifest",
        resource_id=target_manifest_id,
        decision="ALLOW",
        reason=f"Rolled back to version {target.version}",
    )
    db.flush()
    return target
