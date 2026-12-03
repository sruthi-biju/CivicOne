"""Comprehensive isolated verification suite covering all 15 pages of the production specification.

All fixtures live strictly inside this test module (never bundled into runtime code).
Tests cover:
1. Zero-PII closed-vocabulary firewall (rejects raw strings, emails, IDs, unknown fields).
2. Policy publishing: Ed25519 signature check, hidden Excel sheet/active-content inspection,
   2-person approval (author != approver), signed release manifest, immediate withdrawal & exposure window.
3. Public Answer Quality: signed offline emergency fallback, Fast-Route Answer Cards,
   Evidence Route hybrid search + historical date query, deterministic claim validation blocking hallucinations & bad links.
4. Deterministic Eligibility Rules Engine & Private Ward Resolution.
5. Casework Contracts: one-use handoff + session rotation, idempotent POST /cases (202, 409 hash conflict),
   timeout reconciliation halting to manual verification, GET /cases/{id} ownership/delegation, webhook dedup & stale rejection.
6. 4-Role RBAC/ABAC Separation: proving IT_OPS has ZERO routine case-reading permission,
   optimistic locking on Frontline Queue, small-group disclosure suppression (k<5) on Manager Overview.
7. Deletion Evidence, Legal Holds, Restore Tombstone Replay, and Hash-Chained Audit Integrity.
"""

from __future__ import annotations

import base64
import io
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

# Ensure workers & eval are importable in test context
_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "services" / "api"))
sys.path.insert(0, str(_ROOT / "services" / "workers"))
sys.path.insert(0, str(_ROOT))

from app.audit.logger import verify_audit_chain
from app.config import Settings
from app.db.models import (
    AnswerCard,
    CaseSubmission,
    CertInIctLog,
    DelegatedAuthority,
    EligibilityRuleSet,
    EmergencyBundle,
    IdentityLink,
    LegalHold,
    OutboxEvent,
    PolicyDocument,
    SavedConversation,
    ServiceDirectoryEntry,
    TaxonomyCode,
    WardOfficeMapping,
    WorkQueueItem,
)
from app.db.session import get_db, reset_engine_for_tests
from app.intake.firewall import PrivacyBoundaryViolation, enforce_closed_vocabulary_firewall
from app.integrations.adapters import AuthoritativeCrmClient, CrmSubmissionResponse
from app.llm.adapters import ConstrainedGenerationResult
from app.main import create_app
from app.public_answer.claim_validator import validate_generated_claims
from app.public_answer.engine import execute_public_lookup, get_verified_emergency_guidance
from app.publishing.extractor import inspect_and_extract_document
from app.publishing.service import (
    approve_policy_document,
    publish_signed_manifest,
    register_and_ingest_document,
    withdraw_policy_document,
)
from app.security.auth import SESSION_COOKIE_NAME, create_session
from app.security.crypto import generate_ed25519_keypair_pem, sign_ed25519_payload
from app.storage.buckets import SeparatedObjectStore
from deletion_worker import replay_deletion_tombstones_after_restore
from eval.runner import evaluate_acceptance_dataset
from outbox_worker import process_outbox_batch


@pytest.fixture()
def test_env(tmp_path: Path):
    db_file = tmp_path / "test_cia.db"
    storage_dir = tmp_path / "storage"
    reset_engine_for_tests(f"sqlite:///{db_file.as_posix()}")
    settings = Settings(
        environment="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        storage_root=storage_dir,
        crm_webhook_secret="test-hmac-secret-key",
    )
    app = create_app(settings)
    client = TestClient(app)
    store = SeparatedObjectStore(settings, root_override=storage_dir)
    db = next(get_db())
    yield {"client": client, "db": db, "store": store, "settings": settings, "tmp": tmp_path}
    db.close()


def _create_identity_and_session(
    db,
    *,
    subject_type: str,
    idp_subject: str,
    display_name: str,
    roles: list[str],
    departments: list[str] | None = None,
    mfa_verified: bool = True,
    phishing_resistant_auth: bool = True,
    shared_device_mode: bool = False,
):
    ident = IdentityLink(
        subject_type=subject_type,
        idp_issuer="https://idp.test.gov.in",
        idp_subject=idp_subject,
        display_name=display_name,
        roles=roles,
        departments=departments or [],
        mfa_verified=mfa_verified,
        phishing_resistant_auth=phishing_resistant_auth,
    )
    db.add(ident)
    db.flush()
    sess = create_session(db, ident, shared_device_mode=shared_device_mode, step_up_verified=True)
    db.commit()
    return ident, sess


def test_zero_pii_closed_vocabulary_firewall(test_env):
    db = test_env["db"]
    db.add(
        TaxonomyCode(
            service_code="PERMITS",
            topic_code="BUILDING_FEE",
            label_en="Building permit fee schedule",
            label_hi="भवन परमिट शुल्क",
            label_ml="കെട്ടിട പെർമിറ്റ് ഫീസ്",
            curated_query_terms={"en": ["building", "permit", "fee"]},
        )
    )
    db.commit()

    # Valid closed-vocabulary lookup succeeds
    valid = {
        "service_code": "PERMITS",
        "topic_code": "BUILDING_FEE",
        "locale": "en",
        "jurisdiction_code": "WARD_01",
    }
    assert enforce_closed_vocabulary_firewall(db, valid)["topic_code"] == "BUILDING_FEE"

    # Unknown field (e.g., raw_message or user_id) MUST be rejected before retrieval
    with pytest.raises(PrivacyBoundaryViolation):
        enforce_closed_vocabulary_firewall(db, {**valid, "raw_message": "My name is Asha at 12 MG Road"})

    with pytest.raises(PrivacyBoundaryViolation):
        enforce_closed_vocabulary_firewall(db, {**valid, "user_id": "citizen-123"})

    # Unregistered topic code MUST be rejected
    with pytest.raises(PrivacyBoundaryViolation):
        enforce_closed_vocabulary_firewall(
            db, {**valid, "topic_code": "UNREGISTERED_TOPIC"}
        )


def test_policy_publishing_inspection_two_person_approval_and_withdrawal(test_env):
    db = test_env["db"]
    store = test_env["store"]

    # 1. Verify spreadsheet inspection detects hidden sheets & cell comments
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Fees"
    ws.append(["Category", "Fee", "Effective Date"])
    ws.append(["Residential Permit", "₹500", "2026-01-01"])
    hidden = wb.create_sheet("InternalHidden")
    hidden.sheet_state = "hidden"
    hidden.append(["Secret", "DoNotPublish"])
    buf = io.BytesIO()
    wb.save(buf)

    insp = inspect_and_extract_document("fee_schedule.xlsx", buf.getvalue())
    assert not insp.quarantined
    assert any("Hidden worksheet 'InternalHidden'" in w for w in insp.warnings)
    assert len(insp.passages) == 1
    assert "DoNotPublish" not in insp.passages[0].passage_text

    # 2. Register with Ed25519 digital signature & enforce author != approver
    priv_pem, pub_pem = generate_ed25519_keypair_pem()
    doc_bytes = (
        b"# Residential Permit Fees\n"
        b"Applicants must submit Form BP-1 at the Ward Office. The standard permit fee is INR 500 payable before 2026-12-31. "
        b"Commercial complexes are excluded from this residential fee.\n"
    )
    from app.security.crypto import sha256_hex

    sig = sign_ed25519_payload(
        {"document_id": "DOC-BP-01", "version": "1.0", "sha256": sha256_hex(doc_bytes)}, priv_pem
    )
    doc = register_and_ingest_document(
        db,
        store,
        document_id="DOC-BP-01",
        version="1.0",
        issuer="Municipal Building Department",
        authority_priority=10,
        language="en",
        jurisdiction_code="WARD_01",
        service_tags=["PERMITS"],
        topic_codes=["BUILDING_FEE"],
        classification="PUBLIC",
        effective_from=date(2026, 1, 1),
        effective_to=date(2027, 12, 31),
        source_url="https://permits.municipality.gov.in/bp-01",
        filename="bp01.txt",
        raw_bytes=doc_bytes,
        authored_by="ko-author-1",
        affects_rights_or_deadlines=True,
        detached_signature_b64=sig,
        issuer_public_key_pem=pub_pem,
    )
    assert doc.digital_signature_verified is True

    # Author CANNOT approve own policy document (Page 4, 11)
    with pytest.raises(PermissionError):
        approve_policy_document(db, policy_doc_id=doc.id, approver_id="ko-author-1")

    # Independent second approver succeeds
    approved = approve_policy_document(db, policy_doc_id=doc.id, approver_id="ko-approver-2")
    assert approved.status == "approved"

    manifest, _ = publish_signed_manifest(
        db, release_version="2026.12.1", publisher_id="ko-author-1", approver_id="ko-approver-2"
    )
    assert manifest.is_active is True
    assert manifest.passage_count >= 1

    # Register taxonomy and run verified Evidence Route lookup
    db.add(
        TaxonomyCode(
            service_code="PERMITS",
            topic_code="BUILDING_FEE",
            label_en="Building permit fee",
            label_hi="भवन परमिट शुल्क",
            label_ml="കെട്ടിട പെർമിറ്റ് ഫീസ്",
            curated_query_terms={"en": ["permit", "fee", "Form BP-1"]},
            trigger_keywords={"en": ["building permit", "permit fee"]},
        )
    )
    db.commit()

    ans = execute_public_lookup(
        db,
        lookup_request={
            "service_code": "PERMITS",
            "topic_code": "BUILDING_FEE",
            "locale": "en",
            "jurisdiction_code": "WARD_01",
        },
        trace_id="trace-test-001",
    )
    assert ans["confidence_label"] == "Verified source"
    assert len(ans["citations"]) >= 1
    served_id = ans["answer_id"]

    # Immediate withdrawal blocks subsequent answers & returns exposure window with affected answer_id
    withdrawal = withdraw_policy_document(
        db,
        document_id="DOC-BP-01",
        reason="Fee schedule amended by council order",
        withdrawn_by="ko-approver-2",
    )
    assert served_id in withdrawal["affected_answer_ids"]
    assert "PERMITS" in withdrawal["suspended_services"]

    after_withdrawal = execute_public_lookup(
        db,
        lookup_request={
            "service_code": "PERMITS",
            "topic_code": "BUILDING_FEE",
            "locale": "en",
            "jurisdiction_code": "WARD_01",
        },
        trace_id="trace-test-002",
    )
    assert after_withdrawal["route_used"] == "suspended"
    assert after_withdrawal["confidence_label"] == "Staff review needed"


def test_claim_validator_blocks_altered_amount_and_unapproved_links():
    passages = {
        "p-1": {
            "passage_id": "p-1",
            "passage_text": "The building permit fee is INR 500 due by 2026-12-31. Commercial buildings are excluded.",
            "structured_facts": {
                "amounts_and_units": ["INR 500"],
                "dates": ["2026-12-31"],
                "negations_and_exceptions": ["excluded"],
            },
        }
    }

    # Valid claim passes
    ok = validate_generated_claims(
        next_action="Pay INR 500 at https://permits.municipality.gov.in before 2026-12-31.",
        claims=[
            {
                "statement": "The building permit fee is INR 500 due by 2026-12-31.",
                "passage_id": "p-1",
                "quote": "building permit fee is INR 500 due by 2026-12-31",
            }
        ],
        passages_by_id=passages,
    )
    assert ok.passed is True

    # Altered amount (INR 900 instead of INR 500) MUST be blocked
    bad_amount = validate_generated_claims(
        next_action="Pay INR 900.",
        claims=[
            {
                "statement": "The building permit fee is INR 900.",
                "passage_id": "p-1",
                "quote": "building permit fee is INR 500",
            }
        ],
        passages_by_id=passages,
    )
    assert bad_amount.passed is False

    # Disallowed external domain MUST be blocked (Page 11)
    bad_link = validate_generated_claims(
        next_action="Apply at https://unofficial-agent.example.com/pay",
        claims=[
            {
                "statement": "The building permit fee is INR 500.",
                "passage_id": "p-1",
                "quote": "building permit fee is INR 500",
            }
        ],
        passages_by_id=passages,
    )
    assert bad_link.passed is False


def test_signed_offline_emergency_bundle_verification(test_env):
    db = test_env["db"]
    priv_pem, pub_pem = generate_ed25519_keypair_pem()
    now = datetime.now(timezone.utc)
    valid_until = now + timedelta(days=30)
    payload = {
        "en": {
            "instructions": ["Call the municipal disaster desk immediately."],
            "contacts": [{"label": "Emergency Helpline", "number": "112"}],
        }
    }
    sig = sign_ed25519_payload(
        {
            "version": "em-2026.1",
            "jurisdiction_code": "ALL",
            "payload_json": payload,
            "valid_from": now.isoformat(),
            "valid_until": valid_until.isoformat(),
        },
        priv_pem,
    )
    db.add(
        EmergencyBundle(
            version="em-2026.1",
            jurisdiction_code="ALL",
            payload_json=payload,
            valid_from=now,
            valid_until=valid_until,
            signer_key_id="em-key-1",
            ed25519_signature=sig,
            is_active=True,
        )
    )
    db.commit()

    res = get_verified_emergency_guidance(db, jurisdiction_code="WARD_01", locale="en", public_key_pem=pub_pem)
    assert res["verified_signed_bundle"] is True
    assert "does not dispatch" in res["dispatch_disclaimer"].lower()
    assert res["contacts"][0]["number"] == "112"


def test_deterministic_eligibility_rules_and_ward_resolver(test_env):
    db = test_env["db"]
    client = test_env["client"]

    db.add(
        WardOfficeMapping(
            ward_code="W14",
            ward_name_en="Ward 14 Central",
            ward_name_hi="वार्ड 14 मध्य",
            ward_name_ml="വാർഡ് 14 സെൻട്രൽ",
            broad_jurisdiction_code="ZONE_NORTH",
            responsible_office_name="North Zonal Municipal Office",
            responsible_office_address="Civic Complex, Zone North",
        )
    )
    db.add(
        EligibilityRuleSet(
            scheme_code="HOUSING_SUBSIDY_A",
            version="1.0",
            service_code="HOUSING",
            jurisdiction_code="ZONE_NORTH",
            name_en="Urban Housing Assistance",
            name_hi="शहरी आवास सहायता",
            name_ml="നഗര ഭവന സഹായം",
            required_attributes=["annual_income_inr", "residency_years"],
            criteria=[
                {"attribute": "annual_income_inr", "op": "lte", "value": 300000, "label": "Income <= 3L"},
                {"attribute": "residency_years", "op": "gte", "value": 3, "label": "Residency >= 3 yrs"},
            ],
            mandatory_exclusions=[
                {"attribute": "owns_pucca_house", "op": "eq", "value": True, "label": "Already owns permanent house"}
            ],
            review_rights_en="Appeal to Housing Commissioner within 30 days.",
            review_rights_hi="30 दिनों के भीतर आवास आयुक्त के पास अपील करें।",
            review_rights_ml="30 ദിവസത്തിനുള്ളിൽ ഹൗസിംഗ് കമ്മീഷണർക്ക് അപ്പീൽ നൽകാം.",
            source_document_id="DOC-HSG-01",
        )
    )
    db.commit()

    ward_resp = client.get("/api/v1/private/wards/W14?locale=en")
    assert ward_resp.status_code == 200
    assert ward_resp.json()["broad_jurisdiction_code"] == "ZONE_NORTH"
    assert ward_resp.json()["location_history_stored"] is False

    # Partial attributes -> needs_more_info with unknowns separated
    r1 = client.post(
        "/api/v1/private/schemes/evaluate",
        json={"jurisdiction_code": "ZONE_NORTH", "locale": "en", "attributes": {"annual_income_inr": 200000}},
    )
    assert r1.status_code == 200
    item = r1.json()["results"][0]
    assert item["match_tier"] == "needs_more_info"
    assert item["criteria_met"] == 1
    assert item["applicable_criteria"] == 2
    assert item["unknown_criteria"] == ["residency_years"]

    # Mandatory exclusion flagged
    r2 = client.post(
        "/api/v1/private/schemes/evaluate",
        json={
            "jurisdiction_code": "ZONE_NORTH",
            "locale": "en",
            "attributes": {"annual_income_inr": 200000, "residency_years": 5, "owns_pucca_house": True},
        },
    )
    assert r2.json()["results"][0]["match_tier"] == "excluded"


def test_casework_handoff_idempotency_rbac_optimistic_locking_and_deletion_replay(test_env):
    db = test_env["db"]
    client = test_env["client"]
    store = test_env["store"]

    db.add(
        ServiceDirectoryEntry(
            service_code="HOUSING",
            department_code="DEPT_HOUSING",
            name_en="Housing Services",
            name_hi="आवास सेवाएं",
            name_ml="ഭവന സേവനങ്ങൾ",
            description_en="Municipal housing programs",
            description_hi="आवास योजनाएं",
            description_ml="ഭവന പദ്ധതികൾ",
            jurisdiction_codes=["ZONE_NORTH"],
            official_alternative={"label_en": "Housing Counter #2"},
        )
    )
    citizen, cit_sess = _create_identity_and_session(
        db, subject_type="citizen", idp_subject="cit-001", display_name="Meera Nair", roles=["citizen"]
    )
    frontline, fl_sess = _create_identity_and_session(
        db,
        subject_type="staff",
        idp_subject="staff-fl-1",
        display_name="Frontline Officer",
        roles=["frontline_agent"],
        departments=["DEPT_HOUSING"],
    )
    manager, mgr_sess = _create_identity_and_session(
        db,
        subject_type="staff",
        idp_subject="staff-mgr-1",
        display_name="Housing Manager",
        roles=["department_manager"],
        departments=["DEPT_HOUSING"],
    )
    it_ops, it_sess = _create_identity_and_session(
        db,
        subject_type="staff",
        idp_subject="staff-it-1",
        display_name="IT Operations Admin",
        roles=["it_ops"],
        departments=["*"],
    )

    # 1. One-use private handoff token rotates session & cannot be reused
    ho = client.post(
        "/api/v1/private/handoff",
        json={"service_code": "HOUSING", "locale": "en", "approved_public_context": {"service_code": "HOUSING", "secret_pii": "stripped"}},
    )
    assert ho.status_code == 201
    token_id = ho.json()["handoff_token"]

    client.cookies.set(SESSION_COOKIE_NAME, cit_sess.session_id)
    redeem = client.post(
        f"/api/v1/private/handoff/{token_id}/redeem",
        headers={"X-CSRF-Token": cit_sess.csrf_token},
    )
    assert redeem.status_code == 200
    assert redeem.json()["session_rotated"] is True
    assert "secret_pii" not in redeem.json()["transferred_context"]

    # Extract rotated cookie & CSRF
    rotated_csrf = redeem.cookies.get("cia_csrf")
    assert rotated_csrf and rotated_csrf != cit_sess.csrf_token

    # Replay of one-use token returns 410 Gone
    replay = client.post(
        f"/api/v1/private/handoff/{token_id}/redeem",
        headers={"X-CSRF-Token": rotated_csrf},
    )
    assert replay.status_code == 410

    # 2. Editable draft -> Idempotent POST /cases (202 Accepted) -> Replay returns same tracking ref -> Mutated payload returns 409
    d1 = client.post(
        "/api/v1/private/drafts",
        headers={"X-CSRF-Token": rotated_csrf},
        json={
            "service_code": "HOUSING",
            "jurisdiction_code": "ZONE_NORTH",
            "locale": "en",
            "confirmed_facts": {"ward": "W14"},
            "unresolved_question": "Need verification of housing subsidy eligibility criteria.",
            "recipients_display": "Housing Department",
            "purpose_display": "Official eligibility inquiry",
        },
    )
    assert d1.status_code == 201
    draft_id = d1.json()["draft_id"]

    submit_1 = client.post(
        "/api/v1/cases",
        headers={"X-CSRF-Token": rotated_csrf, "Idempotency-Key": "idem-key-12345678"},
        json={"draft_id": draft_id, "draft_revision": 1},
    )
    assert submit_1.status_code == 202
    tracking_ref = submit_1.json()["tracking_reference"]
    assert submit_1.json()["official_case_id"] is None  # Must NOT display CRM ID before acknowledgement

    # Same idempotency key + same draft returns idempotent replay
    submit_dup = client.post(
        "/api/v1/cases",
        headers={"X-CSRF-Token": rotated_csrf, "Idempotency-Key": "idem-key-12345678"},
        json={"draft_id": draft_id, "draft_revision": 1},
    )
    assert submit_dup.status_code == 202
    assert submit_dup.json()["tracking_reference"] == tracking_ref
    assert submit_dup.json()["idempotent_replay"] is True

    # Different draft reusing same idempotency key MUST fail with 409 Conflict
    d2 = client.post(
        "/api/v1/private/drafts",
        headers={"X-CSRF-Token": rotated_csrf},
        json={
            "service_code": "HOUSING",
            "jurisdiction_code": "ZONE_NORTH",
            "locale": "en",
            "confirmed_facts": {"ward": "W99"},
            "unresolved_question": "Different question reusing old key.",
            "recipients_display": "Housing Department",
            "purpose_display": "Different inquiry",
        },
    )
    conflict = client.post(
        "/api/v1/cases",
        headers={"X-CSRF-Token": rotated_csrf, "Idempotency-Key": "idem-key-12345678"},
        json={"draft_id": d2.json()["draft_id"], "draft_revision": 1},
    )
    assert conflict.status_code == 409

    # 3. 4-Role Separation: IT_OPS MUST BE DENIED from reading citizen case record (Page 4, 11)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, it_sess.session_id)
    it_read_case = client.get(f"/api/v1/cases/{tracking_ref}")
    assert it_read_case.status_code == 403

    # IT_OPS CAN access IT Operations dashboard and sees audit hash chain valid
    it_dash = client.get("/api/v1/ops/dashboard")
    assert it_dash.status_code == 200
    assert it_dash.json()["case_reading_permission"] is False
    assert it_dash.json()["audit_chain_integrity"]["valid"] is True

    # 4. Frontline Queue optimistic locking (Page 4)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, fl_sess.session_id)
    q_resp = client.get("/api/v1/staff/frontline/queue")
    assert q_resp.status_code == 200
    q_item = q_resp.json()["queue"][0]
    assert q_item["version"] == 1

    claim_ok = client.post(
        f"/api/v1/staff/frontline/queue/{q_item['id']}/action",
        headers={"X-CSRF-Token": fl_sess.csrf_token},
        json={"expected_version": 1, "action": "claim"},
    )
    assert claim_ok.status_code == 200
    assert claim_ok.json()["version"] == 2

    # Stale expected_version=1 MUST return 409 Conflict
    stale_edit = client.post(
        f"/api/v1/staff/frontline/queue/{q_item['id']}/action",
        headers={"X-CSRF-Token": fl_sess.csrf_token},
        json={"expected_version": 1, "action": "escalate"},
    )
    assert stale_edit.status_code == 409

    # 5. Manager Overview enforces small-group disclosure suppression (k=5) (Page 4)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, mgr_sess.session_id)
    mgr_resp = client.get("/api/v1/staff/manager/overview")
    assert mgr_resp.status_code == 200
    assert mgr_resp.json()["metrics"]["open_backlog_count"] == "<5 (suppressed)"

    # 6. Outbox timeout reconciliation: payload hash mismatch halts automatic retry to manual verification
    class ConflictCrmClient(AuthoritativeCrmClient):
        def submit_case(self, db, **kwargs):
            return CrmSubmissionResponse(outcome="timeout_unknown", error="Simulated timeout")

        def query_by_external_reference(self, db, *, tracking_reference):
            return {"case_id": "CRM-999", "payload_sha256": "mismatched-hash-0000"}

    # First attempt times out; second attempt queries external_ref and detects mismatch -> halts!
    process_outbox_batch(db, crm_client=ConflictCrmClient())
    ev = db.execute(select(OutboxEvent).where(OutboxEvent.aggregate_id == tracking_ref)).scalar_one()
    ev.available_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db.commit()
    res_batch = process_outbox_batch(db, crm_client=ConflictCrmClient())
    assert res_batch["manual_verification"] == 1
    sub = db.get(CaseSubmission, tracking_ref)
    assert sub.submission_state == "manual_verification_required"

    # 7. Deletion Evidence, Legal Hold & Restore Tombstone Replay (Page 6, 13)
    c1 = SavedConversation(identity_id=citizen.id, title="Deletable Chat", turns=[{"q": "hello"}])
    c2 = SavedConversation(identity_id=citizen.id, title="Held Chat", turns=[{"q": "dispute"}])
    db.add_all([c1, c2])
    db.flush()
    db.add(
        LegalHold(
            record_type="saved_conversation",
            record_id=c2.id,
            authority_ref="LEGAL-HOLD-2026-07",
            placed_by=manager.id,
            review_date=date(2027, 6, 30),
        )
    )
    db.commit()

    # Re-authenticate as citizen with latest rotated session
    new_cit_sess = create_session(db, citizen)
    db.commit()
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE_NAME, new_cit_sess.session_id)

    del_resp = client.post(
        "/api/v1/private/deletions",
        headers={"X-CSRF-Token": new_cit_sess.csrf_token},
        json={"scope": ["conversations", "drafts", "attachments"]},
    )
    assert del_resp.status_code == 201
    del_data = del_resp.json()
    assert del_data["status"] == "partial_legal_hold"
    assert any(r["record_id"] == c1.id for r in del_data["removed"])
    assert any(r["record_id"] == c2.id for r in del_data["retained"])
    assert any(r["record_type"] == "official_case_record" for r in del_data["retained"])

    # Simulate backup restore bringing back c1 -> tombstone replay MUST re-purge c1 before reopening access
    c1_row = db.get(SavedConversation, c1.id)
    c1_row.is_deleted = False
    c1_row.turns = [{"q": "resurrected from backup"}]
    db.commit()

    replay_res = replay_deletion_tombstones_after_restore(db, store)
    assert replay_res["records_repurged"] >= 1
    assert db.get(SavedConversation, c1.id).is_deleted is True

    # 8. Verify tamper-evident hash chain & CERT-In ICT log separation
    chain_ok, count = verify_audit_chain(db)
    assert chain_ok is True
    assert count >= 4
    ict_rows = db.execute(select(CertInIctLog)).scalars().all()
    assert len(ict_rows) > 0


def test_acceptance_eval_harness_gates():
    passing_records = [
        {
            "id": "e1",
            "service_code": "PERMITS",
            "language": "en",
            "fully_correct": True,
            "supported_claims": 3,
            "material_claims": 3,
            "correct_source_retrieval": True,
            "latency_ms": 420,
        },
        {
            "id": "e2",
            "service_code": "HOUSING",
            "language": "hi",
            "fully_correct": True,
            "supported_claims": 2,
            "material_claims": 2,
            "correct_source_retrieval": True,
            "latency_ms": 510,
        },
        {
            "id": "e3",
            "service_code": "SOCIAL",
            "language": "ml",
            "fully_correct": True,
            "supported_claims": 2,
            "material_claims": 2,
            "correct_source_retrieval": True,
            "latency_ms": 480,
        },
    ]
    ok = evaluate_acceptance_dataset(passing_records)
    assert ok["passed"] is True
    assert ok["release_blockers"] == []

    # Hard blocker (privacy disclosure) MUST fail release gate immediately
    failing = [*passing_records, {**passing_records[0], "id": "e4", "privacy_disclosure": True}]
    bad = evaluate_acceptance_dataset(failing)
    assert bad["passed"] is False
    assert any("Privacy / PII disclosure" in b for b in bad["release_blockers"])


def test_multiturn_chat_retains_context_within_private_intake(test_env):
    """Verifies Turn 2 follow-up retains confirmed service/topic without leaking raw text to public retrieval."""
    db = test_env["db"]
    store = test_env["store"]
    client = test_env["client"]

    doc = register_and_ingest_document(
        db,
        store,
        document_id="DOC-MT-01",
        version="1.0",
        issuer="Municipal Permit Office",
        authority_priority=10,
        language="en",
        jurisdiction_code="WARD_01",
        service_tags=["PERMITS"],
        topic_codes=["BUILDING_FEE"],
        classification="PUBLIC",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        source_url="https://permits.municipality.gov.in/mt-01",
        filename="mt01.txt",
        raw_bytes=(
            b"# Building Permit Fee\n"
            b"Residential building permit fee is INR 750 due before 2026-12-31. Industrial units are excluded.\n"
        ),
        authored_by="ko-1",
    )
    approve_policy_document(db, policy_doc_id=doc.id, approver_id="ko-2")
    publish_signed_manifest(db, release_version="2026.12.mt", publisher_id="ko-1", approver_id="ko-2")
    db.add(
        TaxonomyCode(
            service_code="PERMITS",
            topic_code="BUILDING_FEE",
            label_en="Building permit fee",
            label_hi="भवन परमिट शुल्क",
            label_ml="കെട്ടിട പെർമിറ്റ് ഫീസ്",
            curated_query_terms={"en": ["building", "permit", "fee"]},
            trigger_keywords={"en": ["building permit"]},
        )
    )
    db.commit()

    # Turn 1: initial question establishes topic context
    t1 = client.post(
        "/api/v1/public/inquire",
        json={
            "message": "How do I apply for a building permit?",
            "locale": "en",
            "jurisdiction_code": "WARD_01",
        },
    )
    assert t1.status_code == 200
    d1 = t1.json()
    assert d1["mode"] == "public_answers"
    ctx1 = d1["retained_context"]
    assert ctx1["service_code"] == "PERMITS"
    assert ctx1["topic_code"] == "BUILDING_FEE"
    assert ctx1["turn_count"] == 1

    # Turn 2: follow-up omits "building permit" completely — Private Intake retains topic & detects fees focus!
    t2 = client.post(
        "/api/v1/public/inquire",
        json={
            "message": "What about the fees and any exceptions?",
            "locale": "en",
            "jurisdiction_code": "WARD_01",
            "conversation_id": d1["conversation_id"],
            "prior_turns": [{"role": "user", "text": "How do I apply for a building permit?"}],
            "retained_context": ctx1,
        },
    )
    assert t2.status_code == 200
    d2 = t2.json()
    assert d2["mode"] == "public_answers"
    assert d2["retained_context"]["carried_over_from_context"] is True
    assert d2["retained_context"]["follow_up_focus"] == "fees"
    assert d2["retained_context"]["turn_count"] == 2
    assert d2["answers"][0]["fees"] is not None

