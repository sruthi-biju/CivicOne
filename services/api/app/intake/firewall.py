"""Closed-vocabulary zero-PII firewall and local private-boundary intent mapper (Page 5, 6).

No raw user messages, user IDs, device IDs, exact addresses, or private summaries
may cross into Public Retrieval, embeddings, caches, or telemetry.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import TaxonomyCode

_SCHEMA_PATH = Path(__file__).resolve().parents[4] / "packages" / "contracts" / "closed_vocabulary.schema.json"

_PII_GUARD_PATTERNS = (
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),  # email
    re.compile(r"\b(?:\+91[\s-]?)?[6-9]\d{9}\b"),  # Indian mobile number
    re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"),  # 12-digit Aadhaar-like ID
    re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"),  # PAN-like ID
)

# Keywords indicating personal account/case transactions that must stay inside private casework
_PERSONAL_INTENT_HINTS = (
    "my application",
    "my case",
    "my status",
    "my refund",
    "my appointment",
    "track my",
    "cancel my",
    "मेरा आवेदन",
    "मेरी स्थिति",
    "എന്റെ അപേക്ഷ",
    "എന്റെ സ്റ്റാറ്റസ്",
)

# Emergency trigger phrases evaluated strictly locally against signed offline emergency bundle
_URGENT_TRIGGERS = (
    "fire",
    "gas leak",
    "building collapse",
    "flooding inside",
    "domestic violence",
    "medical emergency",
    "ambulance",
    "child in danger",
    "आग",
    "आपातकाल",
    "തീപിടുത്തം",
    "അടിയന്തിര",
)


class PrivacyBoundaryViolation(ValueError):
    """Raised whenever unapproved fields or potential PII attempt to cross into public retrieval."""


def load_closed_vocab_schema() -> dict[str, Any]:
    return json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))


def enforce_closed_vocabulary_firewall(
    db: Session, payload: dict[str, Any]
) -> dict[str, Any]:
    """Strictly validates outbound retrieval request against closed-vocabulary JSON Schema + DB allowlist."""
    schema = load_closed_vocab_schema()
    try:
        jsonschema.validate(instance=payload, schema=schema)
    except jsonschema.ValidationError as exc:
        raise PrivacyBoundaryViolation(
            f"Closed-vocabulary firewall rejected payload: {exc.message}"
        ) from exc

    # Scan serialized payload values for any accidental PII pattern
    serialized = json.dumps(payload, ensure_ascii=False)
    for pat in _PII_GUARD_PATTERNS:
        if pat.search(serialized):
            raise PrivacyBoundaryViolation(
                "Closed-vocabulary firewall blocked potential PII pattern before dispatch."
            )

    # Confirm service_code + topic_code exist in agency-registered active taxonomy
    registered = db.execute(
        select(TaxonomyCode).where(
            TaxonomyCode.service_code == payload["service_code"],
            TaxonomyCode.topic_code == payload["topic_code"],
            TaxonomyCode.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if registered is None:
        raise PrivacyBoundaryViolation(
            f"Unregistered taxonomy code rejected before retrieval: "
            f"{payload['service_code']}/{payload['topic_code']}."
        )

    return payload


@dataclass
class IntakeClassification:
    is_urgent: bool = False
    is_personal_casework: bool = False
    matched_intents: list[dict[str, str]] = field(default_factory=list)
    needs_clarification: bool = False
    clarifying_question_key: str | None = None
    open_assisted_workflow: bool = False
    taxonomy_gap_logged: bool = False
    carried_over_from_context: bool = False
    follow_up_focus: str | None = None


_FOLLOW_UP_FOCUS_HINTS: dict[str, tuple[str, ...]] = {
    "fees": ("fee", "fees", "cost", "charge", "how much", "amount", "शुल्क", "ഫീസ്"),
    "deadlines": ("deadline", "due date", "last date", "when", "how long", "time", "समय", "തീയതി"),
    "exceptions": ("exception", "excluded", "exempt", "not eligible", "who cannot", "अपवाद", "ഒഴിവാക്ക"),
    "conditions": ("condition", "requirement", "document", "eligibility", "qualify", "शर्त", "വ്യവസ്ഥ"),
}


def detect_follow_up_focus(normalized_text: str) -> str | None:
    for focus, hints in _FOLLOW_UP_FOCUS_HINTS.items():
        if any(h in normalized_text for h in hints):
            return focus
    return None


def classify_private_intake(
    db: Session,
    *,
    raw_message: str,
    locale: str,
    selected_service_code: str | None = None,
    selected_topic_code: str | None = None,
    retained_service_code: str | None = None,
    retained_topic_code: str | None = None,
) -> IntakeClassification:
    """Runs strictly inside the private intake boundary; never forwards raw_message downstream.

    - Checks urgent triggers first (Page 2, 8).
    - Checks personal/casework indicators -> routes to private transition or staff.
    - Maps free text to one or more registered TaxonomyCode entries (multi-intent support, Page 6).
    - Retains prior confirmed service/topic context for multi-turn follow-up questions
      without ever passing raw prior conversation turns into Public Retrieval.
    """
    normalized = raw_message.strip().lower()
    follow_up_focus = detect_follow_up_focus(normalized)

    # 1. Urgent check first
    if any(trigger in normalized for trigger in _URGENT_TRIGGERS):
        return IntakeClassification(is_urgent=True)

    # 2. Explicit closed-vocabulary selection bypasses text ambiguity
    if selected_service_code and selected_topic_code:
        exists = db.execute(
            select(TaxonomyCode).where(
                TaxonomyCode.service_code == selected_service_code,
                TaxonomyCode.topic_code == selected_topic_code,
                TaxonomyCode.is_active.is_(True),
            )
        ).scalar_one_or_none()
        if exists:
            return IntakeClassification(
                matched_intents=[
                    {
                        "service_code": exists.service_code,
                        "topic_code": exists.topic_code,
                        "label": getattr(exists, f"label_{locale}", exists.label_en),
                    }
                ],
                follow_up_focus=follow_up_focus,
            )

    # 3. Personal casework check
    if any(hint in normalized for hint in _PERSONAL_INTENT_HINTS):
        return IntakeClassification(is_personal_casework=True)

    # 4. Local keyword/label matching against active agency taxonomy (multi-intent supported)
    stmt = select(TaxonomyCode).where(TaxonomyCode.is_active.is_(True))
    if selected_service_code:
        stmt = stmt.where(TaxonomyCode.service_code == selected_service_code)
    taxonomy_rows = db.execute(stmt).scalars().all()

    scored: list[tuple[int, TaxonomyCode]] = []
    for row in taxonomy_rows:
        score = 0
        keywords = list((row.trigger_keywords or {}).get(locale, [])) + list(
            (row.trigger_keywords or {}).get("en", [])
        )
        labels = [row.label_en.lower(), row.label_hi.lower(), row.label_ml.lower()]
        for kw in keywords:
            if kw.lower() in normalized:
                score += 2
        for lbl in labels:
            if lbl and lbl in normalized:
                score += 3
        if score > 0:
            scored.append((score, row))

    scored.sort(key=lambda item: item[0], reverse=True)

    if not scored:
        # Multi-turn context retention: if citizen is asking a follow-up on an already-confirmed topic,
        # carry forward the previously verified closed-vocabulary code safely!
        if retained_service_code and retained_topic_code:
            retained_row = db.execute(
                select(TaxonomyCode).where(
                    TaxonomyCode.service_code == retained_service_code,
                    TaxonomyCode.topic_code == retained_topic_code,
                    TaxonomyCode.is_active.is_(True),
                )
            ).scalar_one_or_none()
            if retained_row is not None:
                return IntakeClassification(
                    matched_intents=[
                        {
                            "service_code": retained_row.service_code,
                            "topic_code": retained_row.topic_code,
                            "label": getattr(retained_row, f"label_{locale}", retained_row.label_en),
                        }
                    ],
                    carried_over_from_context=True,
                    follow_up_focus=follow_up_focus or "general",
                )

        return IntakeClassification(
            open_assisted_workflow=True,
            taxonomy_gap_logged=True,
            needs_clarification=False,
        )

    # Multi-intent: take up to 3 distinct topics if clearly matched; ask confirmation if low confidence
    top_score = scored[0][0]
    matches = [
        {
            "service_code": row.service_code,
            "topic_code": row.topic_code,
            "label": getattr(row, f"label_{locale}", row.label_en),
        }
        for s, row in scored[:3]
        if s >= max(2, top_score - 1)
    ]

    return IntakeClassification(
        matched_intents=matches,
        needs_clarification=(top_score < 3 and len(matches) > 1),
        clarifying_question_key="confirm_topic" if (top_score < 3 and len(matches) > 1) else None,
        follow_up_focus=follow_up_focus,
    )


def build_curated_query_terms(db: Session, service_code: str, topic_code: str, locale: str) -> str:
    """Constructs search query text strictly on the server from approved taxonomy labels & curated terms (Page 6)."""
    row = db.execute(
        select(TaxonomyCode).where(
            TaxonomyCode.service_code == service_code,
            TaxonomyCode.topic_code == topic_code,
            TaxonomyCode.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if row is None:
        raise PrivacyBoundaryViolation("Cannot build curated query terms for unregistered topic.")
    label = getattr(row, f"label_{locale}", row.label_en)
    curated = (row.curated_query_terms or {}).get(locale) or (row.curated_query_terms or {}).get("en") or []
    return " ".join([label, *curated]).strip()
