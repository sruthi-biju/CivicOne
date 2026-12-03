"""Private citizen transition, dashboard, scheme discovery, drafts, cases, attachments & webhooks routes."""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, Response, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.casework.service import (
    consume_one_use_handoff_token,
    create_one_use_handoff_token,
    get_case_status_sanitized,
    ingest_authenticated_webhook_event,
    reopen_saved_conversation_with_version_check,
    submit_case_idempotently,
)
from app.config import get_settings
from app.db.models import (
    AuthSession,
    CaseDraft,
    CaseSubmission,
    CitizenAttachment,
    IdentityLink,
    NotificationDelivery,
    SavedConversation,
)
from app.db.session import get_db
from app.integrations.adapters import (
    AdapterUnavailableError,
    confirm_appointment_with_recheck,
    query_live_appointments,
    request_scoped_document_grant,
)
from app.rules_engine.evaluator import evaluate_schemes, resolve_ward_privately
from app.security.auth import (
    AuthenticatedPrincipal,
    attach_session_cookies,
    clear_session_cookies,
    require_authenticated,
    revoke_session,
    rotate_session,
)
from app.security.crypto import verify_hmac_sha256
from app.storage.buckets import SeparatedObjectStore, StorageBucket

router = APIRouter(tags=["casework"])


class HandoffCreateRequest(BaseModel):
    service_code: str = Field(..., pattern="^[A-Z0-9_]{2,40}$")
    locale: str = Field(default="en", pattern="^(en|hi|ml)$")
    approved_public_context: dict[str, Any] = Field(default_factory=dict)


class SchemeDiscoveryRequest(BaseModel):
    jurisdiction_code: str = Field(..., pattern="^[A-Z0-9_-]{2,32}$")
    locale: str = Field(default="en", pattern="^(en|hi|ml)$")
    service_code: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class DraftCreateRequest(BaseModel):
    service_code: str = Field(..., pattern="^[A-Z0-9_]{2,40}$")
    jurisdiction_code: str = Field(..., pattern="^[A-Z0-9_-]{2,32}$")
    locale: str = Field(default="en", pattern="^(en|hi|ml)$")
    confirmed_facts: dict[str, Any] = Field(default_factory=dict)
    unresolved_question: str = Field(..., min_length=5, max_length=3000)
    sources_consulted: list[dict[str, Any]] = Field(default_factory=list)
    preferred_channel: str = Field(default="portal", pattern="^(portal|sms|email|phone)$")
    selected_attachment_ids: list[str] = Field(default_factory=list)
    recipients_display: str
    purpose_display: str


class CaseSubmitRequest(BaseModel):
    draft_id: str
    draft_revision: int = Field(..., ge=1)


class SaveConversationRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=200)
    service_code: str | None = None
    jurisdiction_code: str | None = None
    locale: str = Field(default="en", pattern="^(en|hi|ml)$")
    policy_manifest_version: str | None = None
    turns: list[dict[str, Any]] = Field(default_factory=list)


class AppointmentConfirmRequest(BaseModel):
    slot_id: str
    operation_reference: str
    existing_appointment_id: str | None = None
    accept_cancellation_risk: bool = False


class WebhookEventRequest(BaseModel):
    event_id: str
    sender_id: str
    schema_version: str
    aggregate_id: str
    event_timestamp: datetime
    new_public_status: str
    next_action: str | None = None
    official_crm_case_id: str | None = None
    reason: str | None = None


# ---- Private Transition & Auth Session Lifecycle ----


@router.post("/api/v1/private/handoff", status_code=status.HTTP_201_CREATED)
def create_private_handoff(
    body: HandoffCreateRequest, db: Session = Depends(get_db)
) -> dict[str, Any]:
    """Creates a one-use server reference carrying only selected service & approved public context."""
    tok = create_one_use_handoff_token(
        db,
        service_code=body.service_code,
        approved_public_context=body.approved_public_context,
        locale=body.locale,
    )
    db.commit()
    settings = get_settings()
    return {
        "handoff_token": tok.token_id,
        "expires_at": tok.expires_at.isoformat(),
        "sign_in_explanation": "Sign-in is required to protect your personal details and connect to official departmental records.",
        "citizen_idp_connected": settings.adapter_status_map()["citizen_identity"],
        "assisted_access_note": "If sign-in is unavailable or fails, use 'Speak to staff' for assisted service.",
    }


@router.post("/api/v1/private/handoff/{token_id}/redeem")
def redeem_private_handoff(
    token_id: str,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Redeems one-use handoff token and rotates the authenticated session (Page 3, 11)."""
    token = consume_one_use_handoff_token(db, token_id=token_id, principal=principal)
    old_session = db.get(AuthSession, principal.session_id)
    identity = db.get(IdentityLink, principal.identity_id)
    if old_session and identity:
        new_session = rotate_session(db, old_session, identity)
        attach_session_cookies(response, new_session)
    db.commit()
    return {
        "service_code": token.service_code,
        "locale": token.locale,
        "transferred_context": token.approved_public_context,
        "session_rotated": True,
        "account_confirmed_as": principal.display_name,
    }


@router.get("/api/v1/auth/session")
def get_session_status(
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
) -> dict[str, Any]:
    settings = get_settings()
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    return {
        "identity_id": principal.identity_id,
        "subject_type": principal.subject_type,
        "display_name": principal.display_name,
        "roles": list(principal.roles),
        "departments": list(principal.departments),
        "shared_device_mode": principal.shared_device_mode,
        "csrf_token": principal.csrf_token,
        "expires_at": principal.session_expires_at.isoformat(),
        "expiry_warning_seconds": settings.session_expiry_warning_seconds,
    }


@router.post("/api/v1/auth/signout")
def sign_out(
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    revoke_session(db, principal.session_id)
    db.commit()
    clear_session_cookies(response)
    return {"signed_out": True, "browser_cache_cleared": True}


# ---- Scheme Discovery & Private Ward Resolution ----


@router.post("/api/v1/private/schemes/evaluate")
def evaluate_eligibility(
    body: SchemeDiscoveryRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Runs published eligibility rules strictly inside the private boundary (Page 9)."""
    matches = evaluate_schemes(
        db,
        attributes=body.attributes,
        jurisdiction_code=body.jurisdiction_code,
        locale=body.locale,
        service_code=body.service_code,
    )
    return {
        "jurisdiction_code": body.jurisdiction_code,
        "locale": body.locale,
        "results": matches,
    }


@router.get("/api/v1/private/wards/{ward_code}")
def resolve_ward(ward_code: str, locale: str = "en", db: Session = Depends(get_db)) -> dict[str, Any]:
    resolved = resolve_ward_privately(db, ward_code=ward_code, locale=locale)
    if resolved is None:
        raise HTTPException(status_code=404, detail="Ward code not registered in municipal ward directory.")
    return resolved


# ---- Saved Conversations & Continuity ----


@router.post("/api/v1/private/conversations", status_code=status.HTTP_201_CREATED)
def save_conversation(
    body: SaveConversationRequest,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if principal.shared_device_mode:
        raise HTTPException(
            status_code=403,
            detail="Conversation saving is disabled in shared-device mode for your privacy.",
        )
    conv = SavedConversation(
        identity_id=principal.identity_id,
        title=body.title,
        service_code=body.service_code,
        jurisdiction_code=body.jurisdiction_code,
        locale=body.locale,
        policy_manifest_version=body.policy_manifest_version,
        turns=body.turns,
    )
    db.add(conv)
    db.commit()
    return {"id": conv.id, "title": conv.title}


@router.get("/api/v1/private/conversations/{conversation_id}")
def reopen_conversation(
    conversation_id: str,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, private"
    return reopen_saved_conversation_with_version_check(
        db, conversation_id=conversation_id, principal=principal
    )


# ---- Citizen Attachments (Require Sign-In + Isolated Quarantine) ----


@router.post("/api/v1/private/attachments", status_code=status.HTTP_202_ACCEPTED)
async def upload_case_attachment(
    file: UploadFile = File(...),
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    settings = get_settings()
    raw = await file.read()
    if len(raw) > settings.max_attachment_bytes:
        raise HTTPException(status_code=413, detail="Attachment exceeds allowed size limit.")

    att_id = str(uuid.uuid4())
    storage_key = f"originals/{principal.identity_id}/{att_id}"
    store = SeparatedObjectStore(settings)
    meta = store.put_bytes(StorageBucket.CITIZEN_ATTACHMENTS, storage_key, raw)

    att = CitizenAttachment(
        id=att_id,
        owner_identity_id=principal.identity_id,
        original_filename=(file.filename or "upload.bin")[:255],
        detected_mime_type="pending_inspection",
        size_bytes=meta.size_bytes,
        sha256_checksum=meta.sha256,
        storage_key=storage_key,
        quarantine_status="quarantined",
    )
    db.add(att)
    db.commit()
    return {
        "attachment_id": att.id,
        "quarantine_status": att.quarantine_status,
        "message": "File accepted into isolated quarantine for format check and metadata removal.",
    }


# ---- Editable Drafts & Idempotent POST /cases + GET /cases/{id} ----


@router.post("/api/v1/private/drafts", status_code=status.HTTP_201_CREATED)
def create_or_update_draft(
    body: DraftCreateRequest,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    draft = CaseDraft(
        owner_identity_id=principal.identity_id,
        **body.model_dump(),
    )
    db.add(draft)
    db.commit()
    return {
        "draft_id": draft.id,
        "revision": draft.revision,
        "recipients_display": draft.recipients_display,
        "purpose_display": draft.purpose_display,
        "is_frozen": draft.is_frozen,
    }


@router.post("/api/v1/cases", status_code=status.HTTP_202_ACCEPTED)
def submit_case_endpoint(
    body: CaseSubmitRequest,
    request: Request,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=128),
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Page 10 POST /cases: approved draft ref + revision + Idempotency-Key -> 202 tracking ref."""
    submission, created = submit_case_idempotently(
        db,
        principal=principal,
        draft_id=body.draft_id,
        draft_revision=body.draft_revision,
        idempotency_key=idempotency_key,
        trace_id=getattr(request.state, "trace_id", "unknown"),
    )
    db.commit()
    return {
        "tracking_reference": submission.tracking_reference,
        "official_case_id": submission.official_crm_case_id,
        "submission_state": submission.submission_state,
        "public_status": submission.public_status,
        "published_due_date": submission.published_due_date.isoformat() if submission.published_due_date else None,
        "idempotent_replay": not created,
    }


@router.get("/api/v1/cases/{case_id}")
def get_case_status_endpoint(
    case_id: str,
    request: Request,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, private"
    settings = get_settings()
    return get_case_status_sanitized(
        db,
        case_identifier=case_id,
        principal=principal,
        trace_id=getattr(request.state, "trace_id", "unknown"),
        crm_available=settings.adapter_status_map()["crm"],
    )


@router.get("/api/v1/private/dashboard")
def get_personal_dashboard(
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Citizen Personal Dashboard showing cases, missed portal alerts, and live integration statuses (Page 3)."""
    response.headers["Cache-Control"] = "no-store, private"
    settings = get_settings()
    adapter_status = settings.adapter_status_map()

    cases = db.execute(
        select(CaseSubmission)
        .where(CaseSubmission.owner_identity_id == principal.identity_id)
        .order_by(CaseSubmission.created_at.desc())
    ).scalars().all()

    missed_notifications = db.execute(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.identity_id == principal.identity_id,
            NotificationDelivery.status.in_(["failed", "deferred_quiet_hours", "queued"]),
        )
        .order_by(NotificationDelivery.created_at.desc())
        .limit(10)
    ).scalars().all()

    saved_chats = []
    if not principal.shared_device_mode:
        rows = db.execute(
            select(SavedConversation)
            .where(
                SavedConversation.identity_id == principal.identity_id,
                SavedConversation.is_deleted.is_(False),
            )
            .order_by(SavedConversation.updated_at.desc())
            .limit(20)
        ).scalars().all()
        saved_chats = [
            {"id": c.id, "title": c.title, "service_code": c.service_code, "updated_at": c.updated_at.isoformat()}
            for c in rows
        ]

    return {
        "resident_name": principal.display_name,
        "shared_device_mode": principal.shared_device_mode,
        "integrations": {
            "crm_connected": adapter_status["crm"],
            "appointments_connected": adapter_status["appointments"],
            "documents_connected": adapter_status["documents"],
        },
        "cases": [
            {
                "tracking_reference": c.tracking_reference,
                "official_case_id": c.official_crm_case_id,
                "service_code": c.service_code,
                "submission_state": c.submission_state,
                "public_status": c.public_status,
                "completed_steps": c.completed_steps,
                "pending_office": c.responsible_office,
                "next_action": c.next_action,
                "last_refresh": c.source_timestamp.isoformat() if c.source_timestamp else None,
                "published_due_date": c.published_due_date.isoformat() if c.published_due_date else None,
            }
            for c in cases
        ],
        "saved_conversations": saved_chats,
        "portal_notifications": [
            {
                "id": n.id,
                "message": n.generic_message,
                "portal_path": n.portal_path,
                "status": n.status,
                "created_at": n.created_at.isoformat(),
            }
            for n in missed_notifications
        ],
    }


@router.get("/api/v1/private/appointments/slots")
def list_appointment_slots(
    service_code: str,
    jurisdiction_code: str,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return query_live_appointments(db, service_code=service_code, jurisdiction_code=jurisdiction_code)
    except AdapterUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={"message": str(exc), "official_alternative": exc.official_alternative},
        )


@router.post("/api/v1/private/appointments/confirm")
def confirm_appointment_endpoint(
    body: AppointmentConfirmRequest,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    try:
        return confirm_appointment_with_recheck(
            db,
            slot_id=body.slot_id,
            operation_reference=body.operation_reference,
            existing_appointment_id=body.existing_appointment_id,
            accept_cancellation_risk=body.accept_cancellation_risk,
        )
    except AdapterUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={"message": str(exc), "official_alternative": exc.official_alternative},
        )


@router.post("/api/v1/private/documents/{document_ref}/grant")
def get_document_grant(
    document_ref: str,
    response: Response,
    principal: AuthenticatedPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store, private"
    try:
        return request_scoped_document_grant(
            db, document_ref=document_ref, principal_id=principal.identity_id
        )
    except AdapterUnavailableError as exc:
        raise HTTPException(
            status_code=503,
            detail={"message": str(exc), "official_alternative": exc.official_alternative},
        )


@router.post("/api/v1/webhooks/events")
async def receive_authoritative_event(
    request: Request,
    x_webhook_signature: str = Header(..., alias="X-Webhook-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Authenticated authoritative event webhook with HMAC check, dedup & stale transition rejection (Page 10)."""
    settings = get_settings()
    raw_body = await request.body()
    if not verify_hmac_sha256(raw_body, x_webhook_signature, settings.crm_webhook_secret):
        raise HTTPException(status_code=401, detail="Invalid or unconfigured webhook signature.")

    body = WebhookEventRequest.model_validate_json(raw_body)
    result = ingest_authenticated_webhook_event(
        db,
        event_id=body.event_id,
        sender_id=body.sender_id,
        schema_version=body.schema_version,
        aggregate_id=body.aggregate_id,
        event_timestamp=body.event_timestamp,
        new_public_status=body.new_public_status,
        next_action=body.next_action,
        official_crm_case_id=body.official_crm_case_id,
        reason=body.reason,
    )
    db.commit()
    return result
