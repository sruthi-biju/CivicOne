"""SQLAlchemy 2.0 domain models covering Public Policy, Private Casework, Staff Operations, and Audit planes."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


# =============================================================================
# 1. PUBLIC / POLICY PLANE (Read-only accessible to Public Answer Service)
# =============================================================================


class ServiceDirectoryEntry(Base):
    """Official municipal service directory and offline alternatives (Page 2, 3)."""

    __tablename__ = "service_directory"

    service_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    department_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_hi: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ml: Mapped[str] = mapped_column(String(200), nullable=False)
    description_en: Mapped[str] = mapped_column(Text, nullable=False)
    description_hi: Mapped[str] = mapped_column(Text, nullable=False)
    description_ml: Mapped[str] = mapped_column(Text, nullable=False)
    jurisdiction_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    official_alternative: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    requires_authentication: Mapped[bool] = mapped_column(Boolean, default=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    authority_rank: Mapped[int] = mapped_column(Integer, default=100)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PublicNotice(Base):
    """Dated public notices with verified source and expiry (Page 3)."""

    __tablename__ = "public_notices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    service_code: Mapped[str | None] = mapped_column(String(40), index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), default="info")  # info | advisory | urgent
    title_en: Mapped[str] = mapped_column(String(300), nullable=False)
    title_hi: Mapped[str] = mapped_column(String(300), nullable=False)
    title_ml: Mapped[str] = mapped_column(String(300), nullable=False)
    body_en: Mapped[str] = mapped_column(Text, nullable=False)
    body_hi: Mapped[str] = mapped_column(Text, nullable=False)
    body_ml: Mapped[str] = mapped_column(Text, nullable=False)
    source_office: Mapped[str] = mapped_column(String(200), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(500))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    is_withdrawn: Mapped[bool] = mapped_column(Boolean, default=False)


class TaxonomyCode(Base):
    """Approved closed vocabulary mapped to published service topics (Page 6)."""

    __tablename__ = "taxonomy_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    topic_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    label_en: Mapped[str] = mapped_column(String(200), nullable=False)
    label_hi: Mapped[str] = mapped_column(String(200), nullable=False)
    label_ml: Mapped[str] = mapped_column(String(200), nullable=False)
    curated_query_terms: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    trigger_keywords: Mapped[dict[str, list[str]]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("service_code", "topic_code", name="uq_taxonomy_service_topic"),)


class EmergencyBundle(Base):
    """Signed offline emergency instruction bundle with validity window (Page 8)."""

    __tablename__ = "emergency_bundles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    valid_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    signer_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    ed25519_signature: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicyDocument(Base):
    """Registered official policy source with immutable original metadata (Page 7)."""

    __tablename__ = "policy_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(64), nullable=False)
    issuer: Mapped[str] = mapped_column(String(200), nullable=False)
    authority_priority: Mapped[int] = mapped_column(Integer, default=100)
    language: Mapped[str] = mapped_column(String(10), nullable=False)  # en | hi | ml
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    service_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)  # PUBLIC | RESTRICTED
    source_url: Mapped[str | None] = mapped_column(String(500))
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    original_storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    digital_signature_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    signature_verification_notes: Mapped[str | None] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date)
    affects_rights_or_deadlines: Mapped[bool] = mapped_column(Boolean, default=False)
    inspection_report: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(
        String(32), default="staged", index=True
    )  # staged | quarantined | pending_review | approved | published | withdrawn
    authored_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str | None] = mapped_column(String(128))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    scheduled_publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("document_id", "version", "language", name="uq_policy_doc_ver_lang"),
    )


class PolicyPassage(Base):
    """Semantic passage linked to parent section, exact page/cell coordinates, and hash (Page 7)."""

    __tablename__ = "policy_passages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    policy_document_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("policy_documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    parent_passage_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("policy_passages.id", ondelete="SET NULL"), index=True
    )
    section_heading: Mapped[str] = mapped_column(String(300), nullable=False)
    passage_text: Mapped[str] = mapped_column(Text, nullable=False)
    public_html: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_location: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False
    )  # {page, bbox} or {sheet, cell_range}
    structured_facts: Mapped[dict[str, Any]] = mapped_column(
        JSON, default=dict
    )  # amounts, units, dates, negations, exceptions
    requires_human_verification: Mapped[bool] = mapped_column(Boolean, default=False)
    human_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    is_withheld: Mapped[bool] = mapped_column(Boolean, default=False)
    service_tags: Mapped[list[str]] = mapped_column(JSON, default=list)
    topic_codes: Mapped[list[str]] = mapped_column(JSON, default=list)
    language: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    classification: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    embedding_vector: Mapped[list[float] | None] = mapped_column(JSON)
    manifest_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReleaseManifest(Base):
    """Signed atomic publication manifest (Page 7)."""

    __tablename__ = "release_manifests"

    manifest_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    previous_manifest_id: Mapped[str | None] = mapped_column(String(64))
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str] = mapped_column(String(128), nullable=False)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    document_hashes: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    passage_count: Mapped[int] = mapped_column(Integer, default=0)
    withdrawn_document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    signer_key_id: Mapped[str] = mapped_column(String(64), nullable=False)
    ed25519_signature: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    is_legally_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WithdrawalRecord(Base):
    """Immediate withdrawal registry checked before serving any card or passage (Page 7, 8, 13)."""

    __tablename__ = "withdrawals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    document_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    version: Mapped[str | None] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    withdrawn_by: Mapped[str] = mapped_column(String(128), nullable=False)
    topic_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    affected_answer_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    withdrawn_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnswerCard(Base):
    """Reviewed Fast-Route public answer cards keyed strictly by service/jurisdiction/lang/conditions/release (Page 8)."""

    __tablename__ = "answer_cards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    topic_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    conditions_key: Mapped[str] = mapped_column(String(200), default="default", nullable=False)
    release_version: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source_document_id: Mapped[str] = mapped_column(String(100), nullable=False)
    source_document_version: Mapped[str] = mapped_column(String(64), nullable=False)
    source_passage_id: Mapped[str] = mapped_column(String(36), nullable=False)
    issuer: Mapped[str] = mapped_column(String(200), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_action: Mapped[str] = mapped_column(Text, nullable=False)
    conditions: Mapped[list[str]] = mapped_column(JSON, default=list)
    exceptions: Mapped[list[str]] = mapped_column(JSON, default=list)
    fees: Mapped[str | None] = mapped_column(String(200))
    deadlines: Mapped[str | None] = mapped_column(String(200))
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    is_verified_translation: Mapped[bool] = mapped_column(Boolean, default=True)
    original_language: Mapped[str] = mapped_column(String(10), default="en")
    approved_by: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint(
            "service_code",
            "topic_code",
            "jurisdiction_code",
            "language",
            "conditions_key",
            "release_version",
            name="uq_answer_card_exact_key",
        ),
    )


class GlossaryTerm(Base):
    """Approved multilingual formal terms & legal glossary (Page 8)."""

    __tablename__ = "glossary_terms"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    term_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    term_en: Mapped[str] = mapped_column(String(200), nullable=False)
    term_hi: Mapped[str] = mapped_column(String(200), nullable=False)
    term_ml: Mapped[str] = mapped_column(String(200), nullable=False)
    definition_en: Mapped[str] = mapped_column(Text, nullable=False)
    definition_hi: Mapped[str] = mapped_column(Text, nullable=False)
    definition_ml: Mapped[str] = mapped_column(Text, nullable=False)


class ServedAnswerRecord(Base):
    """Non-PII ledger of served public answer IDs for exposure-window tracking on withdrawal (Page 4, 13)."""

    __tablename__ = "served_answers"

    answer_id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    route_used: Mapped[str] = mapped_column(String(32), nullable=False)  # urgent | fast_card | evidence | abstained
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    topic_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    manifest_version: Mapped[str | None] = mapped_column(String(64))
    source_document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence_label: Mapped[str] = mapped_column(String(40), nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# =============================================================================
# 2. PRIVATE / CASEWORK PLANE (Strictly isolated from Public Answer Service)
# =============================================================================


class IdentityLink(Base):
    """Separated citizen/staff identity link with purpose & retention catalog metadata (Page 6)."""

    __tablename__ = "identity_links"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    subject_type: Mapped[str] = mapped_column(String(20), nullable=False)  # citizen | staff
    idp_issuer: Mapped[str] = mapped_column(String(200), nullable=False)
    idp_subject: Mapped[str] = mapped_column(String(200), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    preferred_locale: Mapped[str] = mapped_column(String(10), default="en")
    roles: Mapped[list[str]] = mapped_column(JSON, default=list)
    departments: Mapped[list[str]] = mapped_column(JSON, default=list)
    mfa_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    phishing_resistant_auth: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (UniqueConstraint("idp_issuer", "idp_subject", name="uq_identity_idp_sub"),)


class DelegatedAuthority(Base):
    """Verified representative authority with explicit scope and expiry (Page 9, 10)."""

    __tablename__ = "delegated_authorities"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    principal_identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    representative_identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    service_scope: Mapped[list[str]] = mapped_column(JSON, default=list)
    authority_document_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    verified_by: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthSession(Base):
    """Server-side rotatable session supporting shared-device mode & step-up auth (Page 3, 11)."""

    __tablename__ = "auth_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    csrf_token: Mapped[str] = mapped_column(String(64), nullable=False)
    shared_device_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    step_up_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class HandoffToken(Base):
    """One-use server reference carrying only selected service & approved public context (Page 3)."""

    __tablename__ = "handoff_tokens"

    token_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    service_code: Mapped[str] = mapped_column(String(40), nullable=False)
    approved_public_context: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    locale: Mapped[str] = mapped_column(String(10), default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consumed_by_identity_id: Mapped[str | None] = mapped_column(String(36))


class SavedConversation(Base):
    """Signed-in resident conversation continuity (disabled in shared-device mode) (Page 3)."""

    __tablename__ = "saved_conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    service_code: Mapped[str | None] = mapped_column(String(40))
    jurisdiction_code: Mapped[str | None] = mapped_column(String(32))
    locale: Mapped[str] = mapped_column(String(10), default="en")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    turns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    policy_manifest_version: Mapped[str | None] = mapped_column(String(64))
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CitizenAttachment(Base):
    """Quarantined citizen case attachment stored under separate key & ACL (Page 5, 6)."""

    __tablename__ = "citizen_attachments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    detected_mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(300), nullable=False)
    preview_storage_key: Mapped[str | None] = mapped_column(String(300))
    quarantine_status: Mapped[str] = mapped_column(
        String(32), default="quarantined"
    )  # quarantined | clean | rejected | deleted
    metadata_stripped: Mapped[bool] = mapped_column(Boolean, default=False)
    extracted_fields: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confirmed_by_citizen: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EligibilityRuleSet(Base):
    """Published declarative eligibility rules executed in private rules engine (Page 9)."""

    __tablename__ = "eligibility_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    scheme_code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False)
    name_en: Mapped[str] = mapped_column(String(200), nullable=False)
    name_hi: Mapped[str] = mapped_column(String(200), nullable=False)
    name_ml: Mapped[str] = mapped_column(String(200), nullable=False)
    required_attributes: Mapped[list[str]] = mapped_column(JSON, default=list)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    mandatory_exclusions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    review_rights_en: Mapped[str] = mapped_column(Text, nullable=False)
    review_rights_hi: Mapped[str] = mapped_column(Text, nullable=False)
    review_rights_ml: Mapped[str] = mapped_column(Text, nullable=False)
    source_document_id: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    __table_args__ = (UniqueConstraint("scheme_code", "version", name="uq_scheme_version"),)


class WardOfficeMapping(Base):
    """Private ward-to-office resolver mapping to broad public jurisdiction codes (Page 9)."""

    __tablename__ = "ward_office_mappings"

    ward_code: Mapped[str] = mapped_column(String(40), primary_key=True)
    ward_name_en: Mapped[str] = mapped_column(String(150), nullable=False)
    ward_name_hi: Mapped[str] = mapped_column(String(150), nullable=False)
    ward_name_ml: Mapped[str] = mapped_column(String(150), nullable=False)
    broad_jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    responsible_office_name: Mapped[str] = mapped_column(String(200), nullable=False)
    responsible_office_address: Mapped[str] = mapped_column(Text, nullable=False)


class CaseDraft(Base):
    """Localized editable citizen draft frozen upon explicit submission (Page 9, 10)."""

    __tablename__ = "case_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    owner_identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    service_code: Mapped[str] = mapped_column(String(40), nullable=False)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False)
    locale: Mapped[str] = mapped_column(String(10), default="en")
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    confirmed_facts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    unresolved_question: Mapped[str] = mapped_column(Text, nullable=False)
    sources_consulted: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    preferred_channel: Mapped[str] = mapped_column(String(32), default="portal")
    selected_attachment_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    recipients_display: Mapped[str] = mapped_column(String(200), nullable=False)
    purpose_display: Mapped[str] = mapped_column(String(300), nullable=False)
    is_frozen: Mapped[bool] = mapped_column(Boolean, default=False)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CaseSubmission(Base):
    """Idempotent case submission tracking local ref vs authoritative CRM Case ID (Page 10)."""

    __tablename__ = "case_submissions"

    tracking_reference: Mapped[str] = mapped_column(String(64), primary_key=True)
    draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("case_drafts.id"), nullable=False)
    draft_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    owner_identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False)
    locale: Mapped[str] = mapped_column(String(10), default="en")
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    submission_state: Mapped[str] = mapped_column(
        String(40), default="pending_crm_ack", index=True
    )  # pending_crm_ack | confirmed | manual_verification_required | failed
    official_crm_case_id: Mapped[str | None] = mapped_column(String(100), unique=True, index=True)
    public_status: Mapped[str] = mapped_column(String(64), default="RECEIVED_PENDING_CRM")
    responsible_office: Mapped[str | None] = mapped_column(String(200))
    next_action: Mapped[str | None] = mapped_column(Text)
    published_due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_steps: Mapped[list[str]] = mapped_column(JSON, default=list)
    transition_history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    source_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sla_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    sla_paused_seconds: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OutboxEvent(Base):
    """Transactional durable outbox queue (Postgres SKIP LOCKED / SQLite transactional) (Page 5, 10)."""

    __tablename__ = "outbox_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    aggregate_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="pending", index=True
    )  # pending | processing | dispatched | manual_verification | failed
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InboundWebhookEvent(Base):
    """Deduplication ledger for authenticated external CRM/service events (Page 10)."""

    __tablename__ = "inbound_webhook_events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    sender_id: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False)
    aggregate_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    event_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationPreference(Base):
    """Verified resident notification channel preference (Page 9)."""

    __tablename__ = "notification_preferences"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    identity_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("identity_links.id"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(String(20), nullable=False)  # portal | sms | email
    destination_hash: Mapped[str | None] = mapped_column(String(64))
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class NotificationDelivery(Base):
    """Generic portal-pointing notifications with dedup and missed-message tracking (Page 9)."""

    __tablename__ = "notification_deliveries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    identity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    dedup_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False)
    generic_message: Mapped[str] = mapped_column(String(300), nullable=False)
    portal_path: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued")  # queued | sent | failed | deferred_quiet_hours
    missed_surfaced_in_portal: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# =============================================================================
# 3. STAFF WORKSPACES, OPS & DELETION EVIDENCE PLANE
# =============================================================================


class WorkQueueItem(Base):
    """Frontline staff queue item with optimistic concurrency locking (Page 4, 9)."""

    __tablename__ = "work_queue_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    case_tracking_ref: Mapped[str | None] = mapped_column(String(64), index=True)
    service_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    jurisdiction_code: Mapped[str] = mapped_column(String(32), nullable=False)
    department_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    assigned_team: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    claimed_by_staff_id: Mapped[str | None] = mapped_column(String(36), index=True)
    pending_transfer_team: Mapped[str | None] = mapped_column(String(100))
    urgency_level: Mapped[int] = mapped_column(Integer, default=1, index=True)  # 1=normal, 2=priority, 3=urgent
    referral_reason: Mapped[str] = mapped_column(Text, nullable=False)
    previous_steps: Mapped[list[str]] = mapped_column(JSON, default=list)
    citizen_approved_context: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    interpreter_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    callback_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated_to_lead: Mapped[bool] = mapped_column(Boolean, default=False)
    disputed_closure: Mapped[bool] = mapped_column(Boolean, default=False)
    transfer_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(
        String(32), default="open", index=True
    )  # open | claimed | pending_transfer | escalated | resolved | closed
    sla_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FeedbackReport(Base):
    """Cross-role routing: policy errors -> content owner; service complaints -> supervisor (Page 4)."""

    __tablename__ = "feedback_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    report_type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )  # incorrect_policy | service_complaint | translation_dispute | harm_report
    routed_to_role: Mapped[str] = mapped_column(String(40), nullable=False)  # knowledge_owner | supervisor
    answer_id: Mapped[str | None] = mapped_column(String(36), index=True)
    service_code: Mapped[str | None] = mapped_column(String(40))
    language: Mapped[str] = mapped_column(String(10), default="en")
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(32), default="open")
    linked_correction_manifest_id: Mapped[str | None] = mapped_column(String(64))
    material_advice_change: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AdapterRegistration(Base):
    """Registered external adapter contracts requiring owner, field map, freshness & reconciliation (Page 10)."""

    __tablename__ = "adapter_registrations"

    adapter_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    adapter_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    business_owner: Mapped[str] = mapped_column(String(128), nullable=False)
    endpoint_url: Mapped[str] = mapped_column(String(500), nullable=False)
    auth_scope: Mapped[list[str]] = mapped_column(JSON, default=list)
    approved_field_map: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    error_contract: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    freshness_sla_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    reconciliation_procedure: Mapped[str] = mapped_column(Text, nullable=False)
    official_alternative: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    durable_cursor: Mapped[str | None] = mapped_column(String(200))
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ServiceControl(Base):
    """Scoped IT Operations kill-switches, generation suspension & traffic controls (Page 4, 11, 13)."""

    __tablename__ = "service_controls"

    control_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    is_suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    reason: Mapped[str | None] = mapped_column(Text)
    rate_limit_rpm: Mapped[int | None] = mapped_column(Integer)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LegalHold(Base):
    """Record-specific legal hold with mandatory review date (Page 6)."""

    __tablename__ = "legal_holds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    record_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    record_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    authority_ref: Mapped[str] = mapped_column(String(200), nullable=False)
    placed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    review_date: Mapped[date] = mapped_column(Date, nullable=False)
    released_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DeletionJob(Base):
    """Tracked erasure job providing transparent receipt to resident (Page 6)."""

    __tablename__ = "deletion_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    identity_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    requested_scope: Mapped[list[str]] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="queued")  # queued | completed | partial_legal_hold
    removed_summary: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    retained_summary: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeletionTombstone(Base):
    """Durable tombstone log replayed after backup restore before reopening access (Page 6, 13)."""

    __tablename__ = "deletion_tombstones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    record_type: Mapped[str] = mapped_column(String(40), nullable=False)
    record_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    deletion_job_id: Mapped[str] = mapped_column(String(36), nullable=False)


class TelemetrySample(Base):
    """De-identified route latency & cost ledger sample (Page 12)."""

    __tablename__ = "telemetry_samples"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    route_name: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    service_code: Mapped[str | None] = mapped_column(String(40))
    language: Mapped[str] = mapped_column(String(10), default="en")
    device_class: Mapped[str] = mapped_column(String(20), default="web")
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    cost_category: Mapped[str] = mapped_column(String(32), default="platform")
    verified_resolution: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


# =============================================================================
# 4. APPEND-ONLY AUDIT & SEPARATED CERT-IN ICT LOGS (Page 11, 13, 15)
# =============================================================================


class AccessAuditLog(Base):
    """Tamper-evident hash-chained audit trail for access, publication, privilege & case decisions."""

    __tablename__ = "access_audit_log"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(36), unique=True, default=new_uuid)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(100), nullable=False)
    decision: Mapped[str] = mapped_column(String(20), nullable=False)  # ALLOW | DENY | EMERGENCY_BREAK_GLASS
    reason: Mapped[str | None] = mapped_column(String(300))
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class PrivateCaseAuditLog(Base):
    """Strictly separated private casework audit log (Page 13)."""

    __tablename__ = "private_case_audit_log"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    case_ref: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CertInIctLog(Base):
    """CERT-In 180-day rolling ICT security log strictly separated from chat content (Page 15)."""

    __tablename__ = "cert_in_ict_logs"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    http_method: Mapped[str] = mapped_column(String(10), nullable=False)
    route_template: Mapped[str] = mapped_column(String(200), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False)
    client_ip_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    event_category: Mapped[str] = mapped_column(String(40), default="http_access")
    retain_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
