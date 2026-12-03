"""Application configuration, service boundaries, and compliance controls."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings enforcing strict production-input and privacy invariants."""

    model_config = SettingsConfigDict(
        env_prefix="CIA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Deployment / Boundary Role
    environment: Literal["development", "staging", "production", "test"] = "development"
    service_boundary: Literal[
        "all", "public_answer", "private_intake", "casework", "publishing", "staff_ops"
    ] = "all"
    jurisdiction_country: str = "IN"
    municipality_code: str = "UNCONFIGURED"
    supported_locales: tuple[str, ...] = ("en", "hi", "ml")

    # Persistence (PostgreSQL in production; SQLite fallback for local standalone execution)
    database_url: str = Field(
        default="sqlite:///./data/citizen_inquiry.db",
        description="Use postgresql+psycopg://... with pgvector in production.",
    )
    public_readonly_database_url: str | None = Field(
        default=None,
        description="Separate read-only DB role URL for the Public Answer Service.",
    )

    # Separated Object Storage Roots / Buckets
    storage_backend: Literal["local_encrypted", "s3"] = "local_encrypted"
    storage_root: Path = Path("./data/storage")
    s3_endpoint_url: str | None = None
    s3_bucket_policy_originals: str = "cia-policy-originals-restricted"
    s3_bucket_public_derivatives: str = "cia-public-derivatives"
    s3_bucket_citizen_attachments: str = "cia-citizen-attachments-restricted"

    # Separate Encryption Keys (must be supplied via KMS/secrets manager in production)
    policy_storage_key: str = ""
    citizen_storage_key: str = ""
    session_signing_secret: str = ""
    manifest_signing_private_key_pem: str = ""
    manifest_signing_public_key_pem: str = ""
    manifest_signer_key_id: str = "agency-manifest-key-v1"
    emergency_bundle_public_key_pem: str = ""

    # Security & Session Controls (Page 11)
    cookie_secure: bool = False  # Enforced True in production via validator/runtime check
    session_ttl_seconds: int = 1800  # 30 minutes
    session_expiry_warning_seconds: int = 300
    handoff_token_ttl_seconds: int = 300  # 5 minutes, one-use
    max_request_body_bytes: int = 2_097_152  # 2 MiB default
    max_attachment_bytes: int = 10_485_760  # 10 MiB for signed-in case attachments
    allowed_official_link_domains: tuple[str, ...] = ("gov.in", "nic.in")
    cors_allowed_origins: tuple[str, ...] = ("http://localhost:3000", "http://127.0.0.1:3000")

    # Compliance & Governance (Pages 4, 15)
    small_group_suppression_threshold: int = 5
    cert_in_log_retention_days: int = 180
    enable_numeric_confidence_scores: bool = False  # Suppressed until calibrated per language & risk

    # Provider-Agnostic AI & Speech Configuration (disabled cleanly when unconfigured)
    llm_provider: Literal["disabled", "gemini", "openai_compatible", "ollama"] = "disabled"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 12.0

    embedding_provider: Literal["local_hash", "gemini", "openai_compatible", "ollama"] = "local_hash"
    embedding_model: str = ""

    speech_provider: Literal["disabled", "whisper_local", "openai_compatible"] = "disabled"
    speech_endpoint_url: str = ""

    # External Authoritative Integrations (remain disabled unless explicitly configured)
    citizen_oidc_issuer: str = ""
    citizen_oidc_client_id: str = ""
    workforce_oidc_issuer: str = ""
    workforce_oidc_client_id: str = ""
    crm_endpoint_url: str = ""
    crm_api_token: str = ""
    crm_webhook_secret: str = ""
    appointments_endpoint_url: str = ""
    documents_endpoint_url: str = ""
    knowledge_feed_url: str = ""
    notifications_endpoint_url: str = ""

    # Latency Budgets in ms (Page 12)
    latency_budget_total_ms: int = 4000
    latency_budget_intake_ms: int = 400
    latency_budget_lookup_ms: int = 800
    latency_budget_generation_ms: int = 2200
    latency_budget_validation_ms: int = 600

    # Quiet hours (IST default 21:00 - 08:00)
    quiet_hours_start_hour: int = 21
    quiet_hours_end_hour: int = 8

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    @property
    def effective_cookie_secure(self) -> bool:
        return True if self.environment == "production" else self.cookie_secure

    def adapter_status_map(self) -> dict[str, bool]:
        """Returns connection status of authoritative external systems."""
        return {
            "citizen_identity": bool(self.citizen_oidc_issuer and self.citizen_oidc_client_id),
            "workforce_identity": bool(self.workforce_oidc_issuer and self.workforce_oidc_client_id),
            "crm": bool(self.crm_endpoint_url),
            "appointments": bool(self.appointments_endpoint_url),
            "documents": bool(self.documents_endpoint_url),
            "knowledge_feed": bool(self.knowledge_feed_url),
            "notifications": bool(self.notifications_endpoint_url),
            "llm_generation": self.llm_provider != "disabled" and (
                self.llm_provider == "ollama" or bool(self.llm_api_key)
            ),
            "speech_transcription": self.speech_provider != "disabled" and bool(self.speech_endpoint_url),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
