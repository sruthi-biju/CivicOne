"""Public anonymous guidance & private-intake classification routes (Page 3, 5, 6, 8)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    FeedbackReport,
    PublicNotice,
    ServiceDirectoryEntry,
    TaxonomyCode,
)
from app.db.session import get_db, get_public_readonly_db
from app.intake.firewall import PrivacyBoundaryViolation, classify_private_intake
from app.llm.adapters import transcribe_private_audio
from app.public_answer.engine import execute_public_lookup, get_verified_emergency_guidance

router = APIRouter(prefix="/api/v1/public", tags=["public"])


class PublicInquiryRequest(BaseModel):
    message: str = Field(default="", max_length=2000)
    locale: str = Field(default="en", pattern="^(en|hi|ml)$")
    jurisdiction_code: str = Field(..., pattern="^[A-Z0-9_-]{2,32}$")
    service_code: str | None = Field(default=None, pattern="^[A-Z0-9_]{2,40}$")
    topic_code: str | None = Field(default=None, pattern="^[A-Z0-9_]{2,64}$")
    condition_codes: list[str] = Field(default_factory=list)
    effective_as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    conversation_id: str | None = Field(default=None, max_length=64)
    prior_turns: list[dict[str, Any]] = Field(default_factory=list, max_length=20)
    retained_context: dict[str, Any] = Field(default_factory=dict)


class AnswerFeedbackRequest(BaseModel):
    answer_id: str | None = None
    report_type: str = Field(..., pattern="^(incorrect_policy|service_complaint|translation_dispute|harm_report)$")
    service_code: str | None = None
    language: str = Field(default="en", pattern="^(en|hi|ml)$")
    summary: str = Field(..., min_length=5, max_length=1500)


@router.get("/directory")
def get_public_directory(
    locale: str = "en",
    jurisdiction_code: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_public_readonly_db),
) -> dict[str, Any]:
    """Accessible municipal service directory, active taxonomy topics, and non-expired notices (Page 3)."""
    if locale not in ("en", "hi", "ml"):
        locale = "en"

    services = db.execute(
        select(ServiceDirectoryEntry).where(ServiceDirectoryEntry.is_enabled.is_(True))
    ).scalars().all()
    if jurisdiction_code:
        services = [
            s for s in services if not s.jurisdiction_codes or jurisdiction_code in s.jurisdiction_codes or "ALL" in s.jurisdiction_codes
        ]

    if q:
        q_low = q.lower()
        services = [
            s
            for s in services
            if q_low in getattr(s, f"name_{locale}", s.name_en).lower()
            or q_low in getattr(s, f"description_{locale}", s.description_en).lower()
            or q_low in s.service_code.lower()
        ]

    taxonomy = db.execute(
        select(TaxonomyCode).where(TaxonomyCode.is_active.is_(True))
    ).scalars().all()
    topics_by_service: dict[str, list[dict[str, str]]] = {}
    for t in taxonomy:
        topics_by_service.setdefault(t.service_code, []).append(
            {
                "topic_code": t.topic_code,
                "label": getattr(t, f"label_{locale}", t.label_en),
            }
        )

    now = datetime.now(timezone.utc)
    notices = db.execute(
        select(PublicNotice).where(
            PublicNotice.is_withdrawn.is_(False),
            PublicNotice.is_paused.is_(False),
            PublicNotice.expires_at > now,
        )
    ).scalars().all()

    return {
        "locale": locale,
        "services": [
            {
                "service_code": s.service_code,
                "department_code": s.department_code,
                "name": getattr(s, f"name_{locale}", s.name_en),
                "description": getattr(s, f"description_{locale}", s.description_en),
                "requires_authentication": s.requires_authentication,
                "official_alternative": s.official_alternative,
                "topics": topics_by_service.get(s.service_code, []),
            }
            for s in services
        ],
        "notices": [
            {
                "id": n.id,
                "service_code": n.service_code,
                "severity": n.severity,
                "title": getattr(n, f"title_{locale}", n.title_en),
                "body": getattr(n, f"body_{locale}", n.body_en),
                "source_office": n.source_office,
                "source_url": n.source_url,
                "published_at": n.published_at.isoformat(),
                "expires_at": n.expires_at.isoformat(),
            }
            for n in notices
        ],
    }


@router.get("/emergency")
def get_emergency_guidance(
    jurisdiction_code: str = "ALL",
    locale: str = "en",
    db: Session = Depends(get_public_readonly_db),
) -> dict[str, Any]:
    if locale not in ("en", "hi", "ml"):
        locale = "en"
    return get_verified_emergency_guidance(db, jurisdiction_code=jurisdiction_code, locale=locale)


@router.post("/inquire")
def submit_public_inquiry(
    body: PublicInquiryRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Private Intake classifies raw input & retains multi-turn context locally -> dispatches ONLY closed-vocabulary codes to Public Answer."""
    trace_id = getattr(request.state, "trace_id", "unknown")
    conv_id = body.conversation_id or f"conv-{uuid.uuid4().hex[:12]}"
    prev_ctx = body.retained_context or {}
    prior_turn_count = int(prev_ctx.get("turn_count") or len(body.prior_turns) or 0)

    effective_jurisdiction = body.jurisdiction_code or str(prev_ctx.get("jurisdiction_code") or "ALL")
    effective_date = body.effective_as_of or prev_ctx.get("effective_as_of")
    retained_svc = prev_ctx.get("service_code")
    retained_topic = prev_ctx.get("topic_code")

    classification = classify_private_intake(
        db,
        raw_message=body.message,
        locale=body.locale,
        selected_service_code=body.service_code,
        selected_topic_code=body.topic_code,
        retained_service_code=retained_svc,
        retained_topic_code=retained_topic,
    )

    next_ctx = {
        "conversation_id": conv_id,
        "locale": body.locale,
        "jurisdiction_code": effective_jurisdiction,
        "service_code": body.service_code or retained_svc,
        "topic_code": body.topic_code or retained_topic,
        "effective_as_of": effective_date,
        "turn_count": prior_turn_count + 1,
        "carried_over_from_context": classification.carried_over_from_context,
        "follow_up_focus": classification.follow_up_focus,
    }

    if classification.is_urgent:
        emergency = get_verified_emergency_guidance(
            db, jurisdiction_code=effective_jurisdiction, locale=body.locale
        )
        return {
            "mode": "urgent_emergency",
            "conversation_id": conv_id,
            "retained_context": next_ctx,
            "confidence_label": "Verified source" if emergency["verified_signed_bundle"] else "Staff review needed",
            "emergency": emergency,
        }

    if classification.is_personal_casework:
        return {
            "mode": "private_transition_recommended",
            "conversation_id": conv_id,
            "retained_context": next_ctx,
            "confidence_label": "More detail needed",
            "reason": "Personal case status, refunds, or account actions require signing into the secure CivicOne portal.",
            "next_action": "Sign in to continue privately, or use 'Speak to staff' for assisted access.",
            "suggested_service_code": next_ctx["service_code"],
        }

    if classification.needs_clarification:
        return {
            "mode": "clarification_needed",
            "conversation_id": conv_id,
            "retained_context": next_ctx,
            "confidence_label": "More detail needed",
            "clarifying_question": "Which official service topic best matches your question?",
            "candidate_topics": classification.matched_intents,
        }

    if classification.open_assisted_workflow or not classification.matched_intents:
        return {
            "mode": "assisted_workflow",
            "conversation_id": conv_id,
            "retained_context": next_ctx,
            "confidence_label": "Staff review needed",
            "reason": "This question could not be mapped safely to a published service topic.",
            "next_action": "Please browse the official service directory or click 'Speak to staff' for assisted guidance.",
        }

    # Resolve each matched intent as a separate zero-PII closed-vocabulary request (Page 6)
    answers: list[dict[str, Any]] = []
    for intent in classification.matched_intents:
        lookup_payload = {
            "service_code": intent["service_code"],
            "topic_code": intent["topic_code"],
            "locale": body.locale,
            "jurisdiction_code": effective_jurisdiction,
            "condition_codes": body.condition_codes,
            "effective_as_of": effective_date,
            "trace_id": trace_id,
        }
        try:
            ans = execute_public_lookup(db, lookup_request=lookup_payload, trace_id=trace_id)
            ans["topic_label"] = intent["label"]
            ans["service_code"] = intent["service_code"]
            ans["topic_code"] = intent["topic_code"]
            ans["follow_up_focus"] = classification.follow_up_focus
            answers.append(ans)
        except PrivacyBoundaryViolation as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    # Update retained context with the primary confirmed intent for subsequent turns
    if classification.matched_intents:
        next_ctx["service_code"] = classification.matched_intents[0]["service_code"]
        next_ctx["topic_code"] = classification.matched_intents[0]["topic_code"]

    db.commit()
    return {
        "mode": "public_answers",
        "conversation_id": conv_id,
        "retained_context": next_ctx,
        "trace_id": trace_id,
        "locale": body.locale,
        "jurisdiction_code": effective_jurisdiction,
        "answers": answers,
    }


@router.post("/inquire/stream")
def stream_public_inquiry_progress(
    body: PublicInquiryRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE stream emitting validation progress indicators before final verified result (Page 8)."""

    def _event_gen():
        yield f"event: progress\ndata: {json.dumps({'stage': 'checking_urgent_and_permissions'})}\n\n"
        yield f"event: progress\ndata: {json.dumps({'stage': 'searching_approved_records'})}\n\n"
        result = submit_public_inquiry(body, request, db)
        yield f"event: progress\ndata: {json.dumps({'stage': 'validation_complete'})}\n\n"
        yield f"event: answer\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"

    return StreamingResponse(_event_gen(), media_type="text/event-stream")


@router.post("/voice/transcribe")
async def transcribe_voice_input(
    locale: str = Form(default="en"),
    audio: UploadFile = File(...),
) -> dict[str, Any]:
    """Private-boundary voice transcription that discards audio immediately (Page 6)."""
    if locale not in ("en", "hi", "ml"):
        raise HTTPException(status_code=400, detail="Unsupported locale.")
    raw = await audio.read()
    if len(raw) > 5_242_880:
        raise HTTPException(status_code=413, detail="Audio clip exceeds 5 MB limit.")
    res = transcribe_private_audio(raw, locale=locale)
    return {
        "available": res.available,
        "transcript": res.transcript,
        "audio_discarded": res.audio_discarded,
        "fallback_guidance": res.fallback_guidance,
    }


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_answer_feedback(
    body: AnswerFeedbackRequest,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Cross-role routing: policy/translation errors -> knowledge_owner; complaints/harm -> supervisor (Page 4)."""
    routed_to = (
        "knowledge_owner"
        if body.report_type in {"incorrect_policy", "translation_dispute"}
        else "supervisor"
    )
    sla_hours = 4 if body.report_type == "harm_report" else 48
    due_at = datetime.now(timezone.utc) + timedelta(hours=sla_hours)
    report = FeedbackReport(
        report_type=body.report_type,
        routed_to_role=routed_to,
        answer_id=body.answer_id,
        service_code=body.service_code,
        language=body.language,
        summary=body.summary,
        due_at=due_at,
    )
    db.add(report)
    db.commit()
    return {
        "report_id": report.id,
        "routed_to_role": routed_to,
        "due_at": due_at.isoformat(),
        "acknowledgement": "Your report has been logged and assigned a response deadline.",
    }
