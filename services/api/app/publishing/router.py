"""Knowledge Owner & Policy Publishing API routes (Page 4, 7)."""

from __future__ import annotations

import base64
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AnswerCard,
    EmergencyBundle,
    FeedbackReport,
    PolicyDocument,
    PolicyPassage,
    PublicNotice,
    ReleaseManifest,
    ServiceDirectoryEntry,
    TaxonomyCode,
)
from app.db.session import get_db
from app.publishing.service import (
    approve_policy_document,
    compare_document_versions,
    publish_signed_manifest,
    register_and_ingest_document,
    withdraw_policy_document,
)
from app.security.auth import AuthenticatedPrincipal
from app.security.rbac import Role, require_roles
from app.storage.buckets import SeparatedObjectStore

router = APIRouter(prefix="/api/v1/publishing", tags=["publishing"])


class PolicyIngestRequest(BaseModel):
    document_id: str = Field(..., min_length=2, max_length=100)
    version: str = Field(..., min_length=1, max_length=64)
    issuer: str = Field(..., min_length=2, max_length=200)
    authority_priority: int = Field(default=100, ge=1, le=1000)
    language: str = Field(..., pattern="^(en|hi|ml)$")
    jurisdiction_code: str = Field(..., pattern="^[A-Z0-9_-]{2,32}$")
    service_tags: list[str] = Field(..., min_length=1)
    topic_codes: list[str] = Field(default_factory=list)
    classification: str = Field(default="PUBLIC", pattern="^(PUBLIC|RESTRICTED)$")
    effective_from: date
    effective_to: date | None = None
    source_url: str | None = None
    filename: str
    content_base64: str
    affects_rights_or_deadlines: bool = False
    detached_signature_b64: str | None = None
    issuer_public_key_pem: str | None = None


class ApproveDocumentRequest(BaseModel):
    verify_uncertain_fields: bool = True
    scheduled_publish_at: datetime | None = None


class PublishManifestRequest(BaseModel):
    release_version: str = Field(..., pattern="^[a-zA-Z0-9._-]{1,64}$")
    publisher_id: str


class WithdrawRequest(BaseModel):
    reason: str = Field(..., min_length=5)
    suspend_topic_if_no_valid_prior: bool = True


class ServiceDirectoryCreate(BaseModel):
    service_code: str = Field(..., pattern="^[A-Z0-9_]{2,40}$")
    department_code: str = Field(..., pattern="^[A-Z0-9_]{2,40}$")
    name_en: str
    name_hi: str
    name_ml: str
    description_en: str
    description_hi: str
    description_ml: str
    jurisdiction_codes: list[str]
    official_alternative: dict[str, Any]
    requires_authentication: bool = False


class TaxonomyCreate(BaseModel):
    service_code: str = Field(..., pattern="^[A-Z0-9_]{2,40}$")
    topic_code: str = Field(..., pattern="^[A-Z0-9_]{2,64}$")
    label_en: str
    label_hi: str
    label_ml: str
    curated_query_terms: dict[str, list[str]] = Field(default_factory=dict)
    trigger_keywords: dict[str, list[str]] = Field(default_factory=dict)


class AnswerCardCreate(BaseModel):
    service_code: str
    topic_code: str
    jurisdiction_code: str
    language: str = Field(..., pattern="^(en|hi|ml)$")
    conditions_key: str = "default"
    release_version: str
    source_document_id: str
    source_document_version: str
    source_passage_id: str
    issuer: str
    effective_date: date
    next_action: str
    conditions: list[str] = Field(default_factory=list)
    exceptions: list[str] = Field(default_factory=list)
    fees: str | None = None
    deadlines: str | None = None
    excerpt: str
    is_verified_translation: bool = True
    original_language: str = "en"


class NoticeCreate(BaseModel):
    service_code: str | None = None
    jurisdiction_code: str
    severity: str = Field(default="info", pattern="^(info|advisory|urgent)$")
    title_en: str
    title_hi: str
    title_ml: str
    body_en: str
    body_hi: str
    body_ml: str
    source_office: str
    source_url: str | None = None
    expires_at: datetime


@router.get("/inbox")
def get_knowledge_inbox(
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Knowledge Owner review inbox: pending/quarantined docs, expiring notices, policy feedback."""
    docs = db.execute(
        select(PolicyDocument).where(PolicyDocument.status.in_(["pending_review", "quarantined", "approved"]))
    ).scalars().all()
    notices = db.execute(
        select(PublicNotice).where(PublicNotice.is_withdrawn.is_(False))
    ).scalars().all()
    reports = db.execute(
        select(FeedbackReport).where(
            FeedbackReport.routed_to_role == "knowledge_owner",
            FeedbackReport.status == "open",
        )
    ).scalars().all()
    manifests = db.execute(
        select(ReleaseManifest).order_by(ReleaseManifest.created_at.desc()).limit(10)
    ).scalars().all()

    return {
        "documents": [
            {
                "id": d.id,
                "document_id": d.document_id,
                "version": d.version,
                "issuer": d.issuer,
                "language": d.language,
                "jurisdiction_code": d.jurisdiction_code,
                "service_tags": d.service_tags,
                "status": d.status,
                "authored_by": d.authored_by,
                "approved_by": d.approved_by,
                "affects_rights_or_deadlines": d.affects_rights_or_deadlines,
                "inspection_report": d.inspection_report,
            }
            for d in docs
        ],
        "notices": [
            {
                "id": n.id,
                "title_en": n.title_en,
                "source_office": n.source_office,
                "expires_at": n.expires_at.isoformat(),
                "is_paused": n.is_paused,
            }
            for n in notices
        ],
        "feedback_reports": [
            {
                "id": r.id,
                "report_type": r.report_type,
                "answer_id": r.answer_id,
                "service_code": r.service_code,
                "language": r.language,
                "summary": r.summary,
                "due_at": r.due_at.isoformat(),
            }
            for r in reports
        ],
        "manifests": [
            {
                "manifest_id": m.manifest_id,
                "version": m.version,
                "is_active": m.is_active,
                "is_legally_valid": m.is_legally_valid,
                "passage_count": m.passage_count,
                "created_at": m.created_at.isoformat(),
            }
            for m in manifests
        ],
    }


@router.post("/documents", status_code=status.HTTP_201_CREATED)
def ingest_document(
    body: PolicyIngestRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        raw_bytes = base64.b64decode(body.content_base64)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid base64 content: {exc}")

    store = SeparatedObjectStore()
    doc = register_and_ingest_document(
        db,
        store,
        document_id=body.document_id,
        version=body.version,
        issuer=body.issuer,
        authority_priority=body.authority_priority,
        language=body.language,
        jurisdiction_code=body.jurisdiction_code,
        service_tags=body.service_tags,
        topic_codes=body.topic_codes,
        classification=body.classification,
        effective_from=body.effective_from,
        effective_to=body.effective_to,
        source_url=body.source_url,
        filename=body.filename,
        raw_bytes=raw_bytes,
        authored_by=principal.identity_id,
        affects_rights_or_deadlines=body.affects_rights_or_deadlines,
        detached_signature_b64=body.detached_signature_b64,
        issuer_public_key_pem=body.issuer_public_key_pem,
        trace_id=getattr(request.state, "trace_id", "unknown"),
    )
    db.commit()
    return {
        "id": doc.id,
        "document_id": doc.document_id,
        "version": doc.version,
        "status": doc.status,
        "sha256_checksum": doc.sha256_checksum,
        "digital_signature_verified": doc.digital_signature_verified,
        "inspection_report": doc.inspection_report,
    }


@router.get("/documents/{policy_doc_id}/preview")
def preview_public_excerpts(
    policy_doc_id: str,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    doc = db.get(PolicyDocument, policy_doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    passages = db.execute(
        select(PolicyPassage).where(PolicyPassage.policy_document_id == doc.id)
    ).scalars().all()
    return {
        "document_id": doc.document_id,
        "version": doc.version,
        "status": doc.status,
        "passages": [
            {
                "id": p.id,
                "section_heading": p.section_heading,
                "public_html": p.public_html,
                "source_location": p.source_location,
                "structured_facts": p.structured_facts,
                "requires_human_verification": p.requires_human_verification,
                "human_verified": p.human_verified,
                "is_withheld": p.is_withheld,
            }
            for p in passages
        ],
    }


@router.get("/documents/{document_id}/diff")
def diff_document_versions(
    document_id: str,
    version_a: str,
    version_b: str,
    language: str = "en",
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return compare_document_versions(db, document_id, version_a, version_b, language)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/documents/{policy_doc_id}/approve")
def approve_document_route(
    policy_doc_id: str,
    body: ApproveDocumentRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        doc = approve_policy_document(
            db,
            policy_doc_id=policy_doc_id,
            approver_id=principal.identity_id,
            verify_uncertain_fields=body.verify_uncertain_fields,
            scheduled_publish_at=body.scheduled_publish_at,
            trace_id=getattr(request.state, "trace_id", "unknown"),
        )
        db.commit()
        return {"id": doc.id, "status": doc.status, "approved_by": doc.approved_by}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/manifests/publish")
def publish_manifest_route(
    body: PublishManifestRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        manifest, _ = publish_signed_manifest(
            db,
            release_version=body.release_version,
            publisher_id=body.publisher_id,
            approver_id=principal.identity_id,
            trace_id=getattr(request.state, "trace_id", "unknown"),
        )
        db.commit()
        return {
            "manifest_id": manifest.manifest_id,
            "version": manifest.version,
            "passage_count": manifest.passage_count,
            "signer_key_id": manifest.signer_key_id,
            "ed25519_signature": manifest.ed25519_signature,
        }
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))


@router.post("/documents/{document_id}/withdraw")
def withdraw_document_route(
    document_id: str,
    body: WithdrawRequest,
    request: Request,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        result = withdraw_policy_document(
            db,
            document_id=document_id,
            reason=body.reason,
            withdrawn_by=principal.identity_id,
            suspend_topic_if_no_valid_prior=body.suspend_topic_if_no_valid_prior,
            trace_id=getattr(request.state, "trace_id", "unknown"),
        )
        db.commit()
        return result
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/directory", status_code=status.HTTP_201_CREATED)
def register_service_directory_entry(
    body: ServiceDirectoryCreate,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    entry = db.get(ServiceDirectoryEntry, body.service_code)
    if entry is None:
        entry = ServiceDirectoryEntry(**body.model_dump())
        db.add(entry)
    else:
        for k, v in body.model_dump().items():
            setattr(entry, k, v)
    db.commit()
    return {"service_code": entry.service_code, "status": "registered"}


@router.post("/taxonomy", status_code=status.HTTP_201_CREATED)
def register_taxonomy_code(
    body: TaxonomyCreate,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    item = TaxonomyCode(**body.model_dump())
    db.add(item)
    db.commit()
    return {"id": item.id, "service_code": item.service_code, "topic_code": item.topic_code}


@router.post("/answer-cards", status_code=status.HTTP_201_CREATED)
def register_answer_card(
    body: AnswerCardCreate,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    card = AnswerCard(**body.model_dump(), approved_by=principal.identity_id)
    db.add(card)
    db.commit()
    return {"id": card.id, "release_version": card.release_version}


@router.post("/notices", status_code=status.HTTP_201_CREATED)
def publish_notice(
    body: NoticeCreate,
    principal: AuthenticatedPrincipal = Depends(require_roles(Role.KNOWLEDGE_OWNER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    notice = PublicNotice(**body.model_dump())
    db.add(notice)
    db.commit()
    return {"id": notice.id, "expires_at": notice.expires_at.isoformat()}
