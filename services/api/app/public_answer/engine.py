"""Read-only Public Answer Engine implementing Order of Decisions (Page 2, 5, 8, 12, 13)."""

from __future__ import annotations

import math
import time
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import (
    AnswerCard,
    EmergencyBundle,
    GlossaryTerm,
    PolicyDocument,
    PolicyPassage,
    ReleaseManifest,
    ServedAnswerRecord,
    ServiceControl,
    ServiceDirectoryEntry,
    TaxonomyCode,
    TelemetrySample,
    WithdrawalRecord,
)
from app.intake.firewall import build_curated_query_terms, enforce_closed_vocabulary_firewall
from app.llm.adapters import GenerationAdapter, get_generation_adapter
from app.public_answer.claim_validator import validate_generated_claims
from app.publishing.extractor import compute_local_embedding
from app.security.crypto import verify_ed25519_payload


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _cosine_similarity(a: list[float] | None, b: list[float] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def get_verified_emergency_guidance(
    db: Session,
    *,
    jurisdiction_code: str,
    locale: str,
    public_key_pem: str | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Returns signed offline emergency bundle after checking signature & validity window (Page 8).

    Never implies automated dispatch. If no valid signed bundle is registered, returns clear
    unconfigured agency warning without inventing emergency numbers.
    """
    cfg = settings or get_settings()
    pub_key = public_key_pem or cfg.emergency_bundle_public_key_pem
    now = datetime.now(timezone.utc)

    bundles = db.execute(
        select(EmergencyBundle)
        .where(
            EmergencyBundle.is_active.is_(True),
            EmergencyBundle.jurisdiction_code.in_([jurisdiction_code, "ALL"]),
        )
        .order_by(EmergencyBundle.created_at.desc())
    ).scalars().all()

    for bundle in bundles:
        valid_from = _as_utc(bundle.valid_from)
        valid_until = _as_utc(bundle.valid_until)
        if not (valid_from <= now <= valid_until):
            continue
        sig_ok = True
        if pub_key:
            sig_ok = verify_ed25519_payload(
                {
                    "version": bundle.version,
                    "jurisdiction_code": bundle.jurisdiction_code,
                    "payload_json": bundle.payload_json,
                    "valid_from": valid_from.isoformat(),
                    "valid_until": valid_until.isoformat(),
                },
                bundle.ed25519_signature,
                pub_key,
            )
        if sig_ok:
            localized = bundle.payload_json.get(locale) or bundle.payload_json.get("en") or {}
            return {
                "verified_signed_bundle": True,
                "bundle_version": bundle.version,
                "valid_until": valid_until.isoformat(),
                "dispatch_disclaimer": "This service provides official contact information only and does not dispatch emergency responders.",
                "instructions": localized.get("instructions", []),
                "contacts": localized.get("contacts", []),
            }

    return {
        "verified_signed_bundle": False,
        "bundle_version": None,
        "dispatch_disclaimer": "This service provides official contact information only and does not dispatch emergency responders.",
        "instructions": [
            "No signed local municipal emergency bundle is currently loaded. Contact your national or municipal emergency desk directly."
        ],
        "contacts": [],
    }


def _check_service_suspended(db: Session, service_code: str) -> ServiceControl | None:
    ctrl = db.get(ServiceControl, f"service:{service_code}")
    if ctrl and ctrl.is_suspended:
        return ctrl
    global_ctrl = db.get(ServiceControl, "global:public_answers")
    if global_ctrl and global_ctrl.is_suspended:
        return global_ctrl
    return None


def _is_generation_suspended(db: Session) -> bool:
    ctrl = db.get(ServiceControl, "feature:ai_generation")
    return bool(ctrl and ctrl.is_suspended)


def _record_served_answer(
    db: Session,
    *,
    trace_id: str,
    route_used: str,
    service_code: str,
    topic_code: str,
    jurisdiction_code: str,
    language: str,
    manifest_version: str | None,
    source_document_ids: list[str],
    confidence_label: str,
    model_version: str | None,
    latency_ms: float,
    cost_usd: float = 0.0,
) -> str:
    rec = ServedAnswerRecord(
        trace_id=trace_id,
        route_used=route_used,
        service_code=service_code,
        topic_code=topic_code,
        jurisdiction_code=jurisdiction_code,
        language=language,
        manifest_version=manifest_version,
        source_document_ids=source_document_ids,
        confidence_label=confidence_label,
        model_version=model_version,
    )
    db.add(rec)
    db.add(
        TelemetrySample(
            trace_id=trace_id,
            route_name=f"public_answer.{route_used}",
            service_code=service_code,
            language=language,
            latency_ms=latency_ms,
            cost_usd=cost_usd,
            cost_category="inference" if model_version else "platform",
        )
    )
    db.flush()
    return rec.answer_id


def execute_public_lookup(
    db: Session,
    *,
    lookup_request: dict[str, Any],
    trace_id: str,
    generation_adapter: GenerationAdapter | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Executes the read-only Public Answer Path strictly from closed-vocabulary codes (Page 5, 8)."""
    started = time.perf_counter()
    cfg = settings or get_settings()

    # Enforce closed-vocabulary zero-PII firewall BEFORE any retrieval or cache read
    clean_req = enforce_closed_vocabulary_firewall(db, lookup_request)
    service_code = clean_req["service_code"]
    topic_code = clean_req["topic_code"]
    locale = clean_req["locale"]
    jurisdiction_code = clean_req["jurisdiction_code"]
    conditions_key = ",".join(sorted(clean_req.get("condition_codes") or [])) or "default"
    effective_as_of_str = clean_req.get("effective_as_of")
    effective_as_of = date.fromisoformat(effective_as_of_str) if effective_as_of_str else date.today()
    is_historical_query = bool(effective_as_of_str)

    # 1. Check scoped service suspension
    suspension = _check_service_suspended(db, service_code)
    if suspension is not None:
        svc_entry = db.get(ServiceDirectoryEntry, service_code)
        elapsed = (time.perf_counter() - started) * 1000
        answer_id = _record_served_answer(
            db,
            trace_id=trace_id,
            route_used="suspended",
            service_code=service_code,
            topic_code=topic_code,
            jurisdiction_code=jurisdiction_code,
            language=locale,
            manifest_version=None,
            source_document_ids=[],
            confidence_label="Staff review needed",
            model_version=None,
            latency_ms=elapsed,
        )
        return {
            "answer_id": answer_id,
            "route_used": "suspended",
            "confidence_label": "Staff review needed",
            "confidence_reason": f"Public guidance for this service is temporarily suspended: {suspension.reason or 'under policy review'}.",
            "next_action": "Please contact agency staff or use the official alternative channel below.",
            "official_alternative": svc_entry.official_alternative if svc_entry else None,
            "citations": [],
            "progress_stages": ["checked_controls", "service_suspended"],
        }

    # Fetch active signed release manifest
    active_manifest = db.execute(
        select(ReleaseManifest).where(
            ReleaseManifest.is_active.is_(True), ReleaseManifest.is_legally_valid.is_(True)
        )
    ).scalar_one_or_none()
    manifest_version = active_manifest.version if active_manifest else None

    withdrawn_doc_ids = set(
        db.execute(select(WithdrawalRecord.document_id).distinct()).scalars().all()
    )

    # 2. Fast Route: Exact Reviewed Answer Card (never matched by similarity alone)
    if active_manifest and not is_historical_query:
        card = db.execute(
            select(AnswerCard).where(
                AnswerCard.service_code == service_code,
                AnswerCard.topic_code == topic_code,
                AnswerCard.jurisdiction_code == jurisdiction_code,
                AnswerCard.language == locale,
                AnswerCard.conditions_key == conditions_key,
                AnswerCard.release_version == active_manifest.version,
                AnswerCard.is_active.is_(True),
            )
        ).scalar_one_or_none()

        if card is not None and card.source_document_id not in withdrawn_doc_ids:
            elapsed = (time.perf_counter() - started) * 1000
            answer_id = _record_served_answer(
                db,
                trace_id=trace_id,
                route_used="fast_card",
                service_code=service_code,
                topic_code=topic_code,
                jurisdiction_code=jurisdiction_code,
                language=locale,
                manifest_version=active_manifest.version,
                source_document_ids=[card.source_document_id],
                confidence_label="Verified source",
                model_version=None,
                latency_ms=elapsed,
            )
            return {
                "answer_id": answer_id,
                "route_used": "fast_card",
                "confidence_label": "Verified source",
                "confidence_reason": "Matched agency-reviewed official answer card for this service, jurisdiction, language, and release.",
                "next_action": card.next_action,
                "conditions": card.conditions,
                "exceptions": card.exceptions,
                "fees": card.fees,
                "deadlines": card.deadlines,
                "translation_notice": None
                if card.is_verified_translation
                else f"Translated guidance from original ({card.original_language}); verify formal wording against original source.",
                "citations": [
                    {
                        "passage_id": card.source_passage_id,
                        "document_id": card.source_document_id,
                        "document_version": card.source_document_version,
                        "issuer": card.issuer,
                        "effective_date": card.effective_date.isoformat(),
                        "excerpt": card.excerpt,
                    }
                ],
                "manifest_version": active_manifest.version,
                "progress_stages": ["checked_controls", "matched_reviewed_card"],
            }

    # 3. Evidence Route: Strict Pre-Filter -> Hybrid FTS + Vector RRF -> Parent Clauses
    curated_query = build_curated_query_terms(db, service_code, topic_code, locale)
    query_vec = compute_local_embedding(curated_query)

    doc_stmt = select(PolicyDocument).where(
        PolicyDocument.classification == "PUBLIC",
        PolicyDocument.status == "published",
        PolicyDocument.jurisdiction_code.in_([jurisdiction_code, "ALL"]),
        PolicyDocument.effective_from <= effective_as_of,
    )
    eligible_docs = [
        d
        for d in db.execute(doc_stmt).scalars().all()
        if d.document_id not in withdrawn_doc_ids
        and (d.effective_to is None or d.effective_to >= effective_as_of)
        and service_code in (d.service_tags or [])
    ]

    # Prefer exact requested language; fall back to English with explicit translation label if needed
    lang_docs = [d for d in eligible_docs if d.language == locale]
    used_fallback_language = False
    if not lang_docs and locale != "en":
        lang_docs = [d for d in eligible_docs if d.language == "en"]
        used_fallback_language = bool(lang_docs)

    doc_by_id = {d.id: d for d in lang_docs}
    if not doc_by_id:
        elapsed = (time.perf_counter() - started) * 1000
        answer_id = _record_served_answer(
            db,
            trace_id=trace_id,
            route_used="abstained",
            service_code=service_code,
            topic_code=topic_code,
            jurisdiction_code=jurisdiction_code,
            language=locale,
            manifest_version=manifest_version,
            source_document_ids=[],
            confidence_label="Staff review needed",
            model_version=None,
            latency_ms=elapsed,
        )
        return {
            "answer_id": answer_id,
            "route_used": "abstained",
            "confidence_label": "Staff review needed",
            "confidence_reason": "No currently effective, approved public policy record matches this service, jurisdiction, and effective date.",
            "missing_evidence": f"No approved public source found for {service_code}/{topic_code} in {jurisdiction_code}.",
            "next_action": "Use 'Speak to staff' to get verified departmental guidance.",
            "citations": [],
            "manifest_version": manifest_version,
            "progress_stages": ["checked_controls", "searched_approved_index", "insufficient_evidence"],
        }

    passages = db.execute(
        select(PolicyPassage).where(
            PolicyPassage.policy_document_id.in_(list(doc_by_id.keys())),
            PolicyPassage.classification == "PUBLIC",
            PolicyPassage.is_withheld.is_(False),
            PolicyPassage.human_verified.is_(True),
        )
    ).scalars().all()

    # Restrict to current signed manifest unless explicit historical date lookup
    if active_manifest and not is_historical_query:
        passages = [p for p in passages if p.manifest_id == active_manifest.manifest_id]

    if not passages:
        elapsed = (time.perf_counter() - started) * 1000
        answer_id = _record_served_answer(
            db,
            trace_id=trace_id,
            route_used="abstained",
            service_code=service_code,
            topic_code=topic_code,
            jurisdiction_code=jurisdiction_code,
            language=locale,
            manifest_version=manifest_version,
            source_document_ids=[],
            confidence_label="Staff review needed",
            model_version=None,
            latency_ms=elapsed,
        )
        return {
            "answer_id": answer_id,
            "route_used": "abstained",
            "confidence_label": "Staff review needed",
            "confidence_reason": "Relevant policy passages are withheld or awaiting human verification.",
            "next_action": "Contact agency staff for authoritative guidance.",
            "citations": [],
            "manifest_version": manifest_version,
            "progress_stages": ["checked_controls", "searched_approved_index", "withheld_or_unverified"],
        }

    # Exact term ranking (SQLite FTS5 or lexical overlap) + semantic vector ranking -> RRF fusion
    query_terms = {t.lower() for t in curated_query.split() if len(t) >= 2}
    exact_scores: dict[str, float] = {}
    vec_scores: dict[str, float] = {}

    for p in passages:
        haystack = f"{p.section_heading} {p.passage_text}".lower()
        topic_bonus = 2.0 if topic_code in (p.topic_codes or []) else 0.0
        term_hits = sum(1.0 for t in query_terms if t in haystack)
        exact_scores[p.id] = term_hits + topic_bonus
        vec_scores[p.id] = _cosine_similarity(query_vec, p.embedding_vector)

    exact_ranked = sorted(passages, key=lambda p: exact_scores[p.id], reverse=True)
    vec_ranked = sorted(passages, key=lambda p: vec_scores[p.id], reverse=True)

    rrf_k = 60.0
    rrf_scores: dict[str, float] = {p.id: 0.0 for p in passages}
    for rank, p in enumerate(exact_ranked, start=1):
        rrf_scores[p.id] += 1.0 / (rrf_k + rank)
    for rank, p in enumerate(vec_ranked, start=1):
        rrf_scores[p.id] += 1.0 / (rrf_k + rank)

    # Resolve authority priority conflicts (lower authority_priority integer = higher authority)
    ranked_passages = sorted(
        passages,
        key=lambda p: (rrf_scores[p.id], -doc_by_id[p.policy_document_id].authority_priority),
        reverse=True,
    )
    top_passages = ranked_passages[:4]

    # Attach parent clauses for completeness (Page 8)
    passage_map = {p.id: p for p in top_passages}
    for p in list(top_passages):
        if p.parent_passage_id and p.parent_passage_id not in passage_map:
            parent = db.get(PolicyPassage, p.parent_passage_id)
            if parent and not parent.is_withheld and parent.classification == "PUBLIC":
                passage_map[parent.id] = parent
                top_passages.append(parent)

    # Check for unresolved equal-authority conflict across distinct documents
    distinct_docs = [doc_by_id[p.policy_document_id] for p in top_passages if p.policy_document_id in doc_by_id]
    priorities = {d.authority_priority for d in distinct_docs}
    unique_doc_ids = {d.document_id for d in distinct_docs}
    has_conflict_risk = len(unique_doc_ids) > 1 and len(priorities) == 1 and any(
        (p.structured_facts or {}).get("amounts_and_units") for p in top_passages
    )

    citations = []
    evidence_payload_by_id: dict[str, dict[str, Any]] = {}
    for p in top_passages:
        d = doc_by_id.get(p.policy_document_id) or db.get(PolicyDocument, p.policy_document_id)
        if d is None:
            continue
        citations.append(
            {
                "passage_id": p.id,
                "document_id": d.document_id,
                "document_version": d.version,
                "issuer": d.issuer,
                "effective_date": d.effective_from.isoformat(),
                "historical_period": (
                    f"{d.effective_from.isoformat()} to {d.effective_to.isoformat() if d.effective_to else 'present'}"
                    if is_historical_query
                    else None
                ),
                "section_heading": p.section_heading,
                "source_location": p.source_location,
                "excerpt": p.passage_text,
            }
        )
        evidence_payload_by_id[p.id] = {
            "passage_id": p.id,
            "section_heading": p.section_heading,
            "passage_text": p.passage_text,
            "structured_facts": p.structured_facts,
        }

    # 4. Optional Constrained Generation + Deterministic Claim Validator
    model_version: str | None = None
    cost_usd = 0.0
    adapter = generation_adapter or get_generation_adapter(cfg)
    remaining_ms = cfg.latency_budget_total_ms - ((time.perf_counter() - started) * 1000)

    next_action = top_passages[0].passage_text
    conditions: list[str] = []
    exceptions: list[str] = []
    fees: str | None = None
    deadlines: str | None = None
    confidence_label = "Verified source"
    confidence_reason = "Directly grounded in approved, effective municipal policy excerpts."
    progress_stages = ["checked_controls", "searched_approved_index"]

    if has_conflict_risk:
        confidence_label = "Staff review needed"
        confidence_reason = "Multiple equal-authority sources with differing figures detected; escalated for staff review."
        progress_stages.append("conflict_escalated")
    elif not _is_generation_suspended(db) and remaining_ms > 500:
        tax = db.execute(
            select(TaxonomyCode).where(
                TaxonomyCode.service_code == service_code, TaxonomyCode.topic_code == topic_code
            )
        ).scalar_one_or_none()
        glossary_rows = db.execute(select(GlossaryTerm).limit(20)).scalars().all()
        glossary_list = [
            {
                "term": getattr(g, f"term_{locale}", g.term_en),
                "definition": getattr(g, f"definition_{locale}", g.definition_en),
            }
            for g in glossary_rows
        ]
        gen = adapter.generate_from_evidence(
            locale=locale,
            service_label=service_code,
            topic_label=getattr(tax, f"label_{locale}", topic_code) if tax else topic_code,
            passages=list(evidence_payload_by_id.values()),
            glossary=glossary_list,
            timeout_seconds=min(cfg.llm_timeout_seconds, remaining_ms / 1000.0),
        )
        if gen.available:
            progress_stages.append("validating_claims")
            validation = validate_generated_claims(
                next_action=gen.next_action,
                claims=gen.claims,
                passages_by_id=evidence_payload_by_id,
                settings=cfg,
            )
            model_version = gen.model_version
            cost_usd = gen.estimated_cost_usd
            if validation.passed:
                next_action = gen.next_action
                conditions = gen.conditions
                exceptions = gen.exceptions
                fees = gen.fees
                deadlines = gen.deadlines
                confidence_reason = "Generated guidance passed deterministic claim and source-span validation."
                progress_stages.append("claims_verified")
            else:
                # Hard Page 8 rule: Block unsupported generated output before display!
                confidence_label = "Staff review needed"
                confidence_reason = (
                    "Generated summary was blocked by claim verification ("
                    + "; ".join(validation.violations[:2])
                    + "). Showing verified source excerpts directly."
                )
                progress_stages.append("unsupported_output_blocked")
        else:
            progress_stages.append("direct_verified_excerpts")
    else:
        progress_stages.append("direct_verified_excerpts")

    # Populate structured summary fields from primary passage facts if not supplied
    primary_facts = top_passages[0].structured_facts or {}
    if fees is None and primary_facts.get("amounts_and_units"):
        fees = ", ".join(primary_facts["amounts_and_units"][:3])
    if deadlines is None and primary_facts.get("dates"):
        deadlines = ", ".join(primary_facts["dates"][:3])
    if not exceptions and primary_facts.get("negations_and_exceptions"):
        exceptions = list(primary_facts["negations_and_exceptions"])

    elapsed = (time.perf_counter() - started) * 1000
    answer_id = _record_served_answer(
        db,
        trace_id=trace_id,
        route_used="evidence",
        service_code=service_code,
        topic_code=topic_code,
        jurisdiction_code=jurisdiction_code,
        language=locale,
        manifest_version=manifest_version,
        source_document_ids=sorted({c["document_id"] for c in citations}),
        confidence_label=confidence_label,
        model_version=model_version,
        latency_ms=elapsed,
        cost_usd=cost_usd,
    )

    return {
        "answer_id": answer_id,
        "route_used": "evidence",
        "confidence_label": confidence_label,
        "confidence_reason": confidence_reason,
        "next_action": next_action,
        "conditions": conditions,
        "exceptions": exceptions,
        "fees": fees,
        "deadlines": deadlines,
        "historical_period_label": (
            f"Historical policy effective as of {effective_as_of.isoformat()}" if is_historical_query else None
        ),
        "translation_notice": (
            "Authoritative wording in your chosen language is pending; showing original English official text. "
            "For high-impact decisions, request bilingual staff."
            if used_fallback_language
            else None
        ),
        "citations": citations,
        "manifest_version": manifest_version,
        "progress_stages": progress_stages,
    }
