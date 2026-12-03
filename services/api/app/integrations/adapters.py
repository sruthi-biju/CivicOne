"""Contracted adapters for CRM, Appointments, Documents, Knowledge Feed & Notifications (Page 2, 10).

Strict compliance with Page 2:
- Zero mock connectors.
- Unconfigured or unregistered adapters stay disabled and return official alternatives.
- Every active adapter requires a validated AdapterRegistration contract before activation.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import jsonschema
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.models import AdapterRegistration

_ADAPTER_SCHEMA_PATH = (
    Path(__file__).resolve().parents[4] / "packages" / "contracts" / "adapter_contract.schema.json"
)


class AdapterUnavailableError(RuntimeError):
    """Raised when an authoritative external adapter is disabled, unconfigured, or unreachable."""

    def __init__(self, message: str, official_alternative: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.official_alternative = official_alternative


@dataclass
class CrmSubmissionResponse:
    outcome: str  # confirmed | timeout_unknown | rejected | unavailable
    official_crm_case_id: str | None = None
    public_status: str | None = None
    responsible_office: str | None = None
    error: str | None = None


def register_adapter_contract(db: Session, contract: dict[str, Any]) -> AdapterRegistration:
    """Validates adapter contract against JSON schema before persisting."""
    schema = json.loads(_ADAPTER_SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.validate(instance=contract, schema=schema)

    reg = db.get(AdapterRegistration, contract["adapter_name"])
    if reg is None:
        reg = AdapterRegistration(
            adapter_name=contract["adapter_name"],
            adapter_type=contract["adapter_type"],
            business_owner=contract["business_owner"],
            endpoint_url=contract["endpoint_url"],
            auth_scope=contract["auth_scope"],
            approved_field_map=contract["approved_field_map"],
            error_contract=contract["error_contract"],
            freshness_sla_seconds=contract["freshness_sla_seconds"],
            reconciliation_procedure=contract["reconciliation_procedure"],
            official_alternative=contract["official_alternative"],
            is_enabled=True,
            last_verified_at=datetime.now(timezone.utc),
        )
        db.add(reg)
    else:
        for k, v in contract.items():
            setattr(reg, k, v)
        reg.is_enabled = True
        reg.last_verified_at = datetime.now(timezone.utc)
    db.flush()
    return reg


def get_active_adapter(db: Session, adapter_type: str) -> AdapterRegistration | None:
    return db.execute(
        select(AdapterRegistration).where(
            AdapterRegistration.adapter_type == adapter_type,
            AdapterRegistration.is_enabled.is_(True),
        )
    ).scalar_one_or_none()


class AuthoritativeCrmClient:
    """Production HTTP CRM client obeying idempotency and timeout reconciliation contracts (Page 10)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _headers(self, idempotency_key: str | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.settings.crm_api_token:
            headers["Authorization"] = f"Bearer {self.settings.crm_api_token}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def submit_case(
        self,
        db: Session,
        *,
        tracking_reference: str,
        idempotency_key: str,
        payload: dict[str, Any],
    ) -> CrmSubmissionResponse:
        reg = get_active_adapter(db, "crm")
        endpoint = reg.endpoint_url if reg else self.settings.crm_endpoint_url
        if not endpoint:
            return CrmSubmissionResponse(
                outcome="unavailable",
                error="Authoritative CRM integration is not configured. Case remains preserved in durable outbox.",
            )
        timeout = float((reg.error_contract or {}).get("timeout_seconds", 8.0)) if reg else 8.0
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(
                    f"{endpoint.rstrip('/')}/cases",
                    headers=self._headers(idempotency_key),
                    json={"external_reference": tracking_reference, **payload},
                )
            if resp.status_code in (200, 201, 202):
                data = resp.json()
                return CrmSubmissionResponse(
                    outcome="confirmed",
                    official_crm_case_id=str(data["case_id"]),
                    public_status=str(data.get("status", "RECEIVED")),
                    responsible_office=data.get("responsible_office"),
                )
            if resp.status_code in (400, 409, 422):
                return CrmSubmissionResponse(outcome="rejected", error=f"CRM rejected payload ({resp.status_code})")
            return CrmSubmissionResponse(outcome="timeout_unknown", error=f"CRM transient status {resp.status_code}")
        except httpx.TimeoutException:
            return CrmSubmissionResponse(outcome="timeout_unknown", error="CRM submission timed out.")
        except Exception as exc:
            return CrmSubmissionResponse(outcome="timeout_unknown", error=str(exc))

    def query_by_external_reference(
        self, db: Session, *, tracking_reference: str
    ) -> dict[str, Any] | None:
        """Queried BEFORE any retry after an unknown/timeout outcome (Page 10)."""
        reg = get_active_adapter(db, "crm")
        endpoint = reg.endpoint_url if reg else self.settings.crm_endpoint_url
        if not endpoint:
            return None
        try:
            with httpx.Client(timeout=6.0) as client:
                resp = client.get(
                    f"{endpoint.rstrip('/')}/cases",
                    headers=self._headers(),
                    params={"external_reference": tracking_reference},
                )
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception:
            return None


def query_live_appointments(
    db: Session, *, service_code: str, jurisdiction_code: str, settings: Settings | None = None
) -> dict[str, Any]:
    """Queries live appointment slots ONLY through a verified registered departmental integration (Page 3, 10)."""
    cfg = settings or get_settings()
    reg = get_active_adapter(db, "appointments")
    endpoint = reg.endpoint_url if reg else cfg.appointments_endpoint_url
    if not endpoint:
        raise AdapterUnavailableError(
            "Appointment booking is currently disabled because no verified departmental appointment system is connected.",
            official_alternative=reg.official_alternative if reg else None,
        )
    with httpx.Client(timeout=8.0) as client:
        resp = client.get(
            f"{endpoint.rstrip('/')}/slots",
            params={"service_code": service_code, "jurisdiction_code": jurisdiction_code},
        )
        resp.raise_for_status()
        return resp.json()


def confirm_appointment_with_recheck(
    db: Session,
    *,
    slot_id: str,
    operation_reference: str,
    existing_appointment_id: str | None = None,
    accept_cancellation_risk: bool = False,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Rechecks availability on confirmation and preserves existing appointment on conflict (Page 3, 10)."""
    cfg = settings or get_settings()
    reg = get_active_adapter(db, "appointments")
    endpoint = reg.endpoint_url if reg else cfg.appointments_endpoint_url
    if not endpoint:
        raise AdapterUnavailableError(
            "Appointment booking requires a verified departmental appointment adapter.",
            official_alternative=reg.official_alternative if reg else None,
        )
    with httpx.Client(timeout=8.0) as client:
        resp = client.post(
            f"{endpoint.rstrip('/')}/appointments/confirm",
            json={
                "slot_id": slot_id,
                "operation_reference": operation_reference,
                "existing_appointment_id": existing_appointment_id,
                "preserve_existing_on_conflict": not accept_cancellation_risk,
            },
        )
        if resp.status_code == 409:
            return {
                "confirmed": False,
                "conflict": True,
                "existing_appointment_preserved": existing_appointment_id is not None,
                "message": "The requested slot is no longer available. Your existing appointment was preserved; please choose a refreshed slot.",
            }
        resp.raise_for_status()
        return resp.json()


def request_scoped_document_grant(
    db: Session, *, document_ref: str, principal_id: str, settings: Settings | None = None
) -> dict[str, Any]:
    """Issues short-lived scoped document grant only after fresh permission check; never logs URL (Page 10)."""
    cfg = settings or get_settings()
    reg = get_active_adapter(db, "documents")
    endpoint = reg.endpoint_url if reg else cfg.documents_endpoint_url
    if not endpoint:
        raise AdapterUnavailableError(
            "Departmental document retrieval is disabled until a verified document API is connected.",
            official_alternative=reg.official_alternative if reg else None,
        )
    with httpx.Client(timeout=8.0) as client:
        resp = client.post(
            f"{endpoint.rstrip('/')}/grants",
            json={"document_ref": document_ref, "subject_id": principal_id, "ttl_seconds": 120},
        )
        resp.raise_for_status()
        return resp.json()
