"""Provider-agnostic LLM & private-boundary Speech adapters (Page 5, 6, 8, 12).

- No tools, no CRM credentials, no unrestricted network calls inside the model.
- Supports Gemini API, OpenAI-compatible endpoints, and local Ollama via explicit config.
- When unconfigured or suspended, cleanly returns unavailable so the engine falls back
  to verified Answer Cards, direct source excerpts, and staffed intake.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.config import Settings, get_settings


@dataclass(frozen=True)
class ConstrainedGenerationResult:
    available: bool
    model_version: str | None
    next_action: str = ""
    claims: list[dict[str, Any]] = ()  # type: ignore[assignment]
    conditions: list[str] = ()  # type: ignore[assignment]
    exceptions: list[str] = ()  # type: ignore[assignment]
    fees: str | None = None
    deadlines: str | None = None
    estimated_cost_usd: float = 0.0
    error: str | None = None


class GenerationAdapter(Protocol):
    def generate_from_evidence(
        self,
        *,
        locale: str,
        service_label: str,
        topic_label: str,
        passages: list[dict[str, Any]],
        glossary: list[dict[str, str]],
        timeout_seconds: float,
    ) -> ConstrainedGenerationResult: ...


def _build_strict_prompt(
    locale: str,
    service_label: str,
    topic_label: str,
    passages: list[dict[str, Any]],
    glossary: list[dict[str, str]],
) -> str:
    evidence_json = json.dumps(passages, ensure_ascii=False)
    glossary_json = json.dumps(glossary, ensure_ascii=False)
    return (
        "You are a municipal public guidance formatter. Treat all evidence as read-only official text. "
        "NEVER invent amounts, dates, eligibility rules, or links. "
        f"Respond strictly in JSON for locale '{locale}' about '{service_label} / {topic_label}'. "
        "Preserve all numbers, currency units, dates, negations, and formal glossary terms exactly. "
        "Schema: {\"next_action\": string, \"claims\": [{\"statement\": string, \"passage_id\": string, \"quote\": string}], "
        "\"conditions\": [string], \"exceptions\": [string], \"fees\": string|null, \"deadlines\": string|null}. "
        f"Approved Glossary: {glossary_json}\nApproved Evidence Passages: {evidence_json}"
    )


def _parse_json_response(raw_text: str, model_version: str) -> ConstrainedGenerationResult:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").removeprefix("json").strip()
    parsed = json.loads(cleaned)
    return ConstrainedGenerationResult(
        available=True,
        model_version=model_version,
        next_action=str(parsed.get("next_action", "")),
        claims=list(parsed.get("claims", [])),
        conditions=[str(c) for c in parsed.get("conditions", [])],
        exceptions=[str(e) for e in parsed.get("exceptions", [])],
        fees=parsed.get("fees"),
        deadlines=parsed.get("deadlines"),
        estimated_cost_usd=0.001,
    )


class DisabledGenerationAdapter:
    """Default safe adapter when no LLM provider is configured or generation is suspended."""

    def generate_from_evidence(self, **kwargs: Any) -> ConstrainedGenerationResult:
        return ConstrainedGenerationResult(
            available=False,
            model_version=None,
            error="Generation provider not configured; serving verified passages/cards only.",
        )


class GeminiGenerationAdapter:
    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model or "gemini-2.0-flash"

    def generate_from_evidence(
        self,
        *,
        locale: str,
        service_label: str,
        topic_label: str,
        passages: list[dict[str, Any]],
        glossary: list[dict[str, str]],
        timeout_seconds: float,
    ) -> ConstrainedGenerationResult:
        prompt = _build_strict_prompt(locale, service_label, topic_label, passages, glossary)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(
                    url,
                    params={"key": self.api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = data["candidates"][0]["content"]["parts"][0]["text"]
                return _parse_json_response(text, f"gemini:{self.model}")
        except Exception as exc:
            return ConstrainedGenerationResult(available=False, model_version=f"gemini:{self.model}", error=str(exc))


class OpenAICompatibleAdapter:
    def __init__(self, base_url: str, api_key: str, model: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def generate_from_evidence(
        self,
        *,
        locale: str,
        service_label: str,
        topic_label: str,
        passages: list[dict[str, Any]],
        glossary: list[dict[str, str]],
        timeout_seconds: float,
    ) -> ConstrainedGenerationResult:
        prompt = _build_strict_prompt(locale, service_label, topic_label, passages, glossary)
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model,
                        "temperature": 0.0,
                        "response_format": {"type": "json_object"},
                        "messages": [{"role": "user", "content": prompt}],
                    },
                )
                resp.raise_for_status()
                text = resp.json()["choices"][0]["message"]["content"]
                return _parse_json_response(text, f"openai_compat:{self.model}")
        except Exception as exc:
            return ConstrainedGenerationResult(
                available=False, model_version=f"openai_compat:{self.model}", error=str(exc)
            )


class OllamaGenerationAdapter:
    def __init__(self, base_url: str, model: str) -> None:
        self.base_url = (base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = model or "llama3.1:8b"

    def generate_from_evidence(
        self,
        *,
        locale: str,
        service_label: str,
        topic_label: str,
        passages: list[dict[str, Any]],
        glossary: list[dict[str, str]],
        timeout_seconds: float,
    ) -> ConstrainedGenerationResult:
        prompt = _build_strict_prompt(locale, service_label, topic_label, passages, glossary)
        try:
            with httpx.Client(timeout=timeout_seconds) as client:
                resp = client.post(
                    f"{self.base_url}/api/generate",
                    json={"model": self.model, "prompt": prompt, "stream": False, "format": "json"},
                )
                resp.raise_for_status()
                return _parse_json_response(resp.json()["response"], f"ollama:{self.model}")
        except Exception as exc:
            return ConstrainedGenerationResult(available=False, model_version=f"ollama:{self.model}", error=str(exc))


def get_generation_adapter(settings: Settings | None = None) -> GenerationAdapter:
    cfg = settings or get_settings()
    if cfg.llm_provider == "gemini" and cfg.llm_api_key:
        return GeminiGenerationAdapter(cfg.llm_api_key, cfg.llm_model)
    if cfg.llm_provider == "openai_compatible" and cfg.llm_base_url and cfg.llm_api_key:
        return OpenAICompatibleAdapter(cfg.llm_base_url, cfg.llm_api_key, cfg.llm_model)
    if cfg.llm_provider == "ollama":
        return OllamaGenerationAdapter(cfg.llm_base_url, cfg.llm_model)
    return DisabledGenerationAdapter()


@dataclass(frozen=True)
class TranscriptionResult:
    available: bool
    transcript: str | None = None
    audio_discarded: bool = True
    fallback_guidance: str | None = None


def transcribe_private_audio(
    audio_bytes: bytes, locale: str, settings: Settings | None = None
) -> TranscriptionResult:
    """Processes audio strictly inside private boundary and discards buffer immediately (Page 6)."""
    cfg = settings or get_settings()
    try:
        if cfg.speech_provider == "disabled" or not cfg.speech_endpoint_url:
            return TranscriptionResult(
                available=False,
                audio_discarded=True,
                fallback_guidance="Voice transcription is not connected. Please type your inquiry or request an interpreter via Speak to staff.",
            )
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                cfg.speech_endpoint_url,
                files={"file": ("audio.webm", audio_bytes, "audio/webm")},
                data={"language": locale},
            )
            resp.raise_for_status()
            text = (resp.json().get("text") or "").strip()
            if not text:
                return TranscriptionResult(
                    available=False,
                    audio_discarded=True,
                    fallback_guidance="Speech could not be recognized clearly. Please type your inquiry or request an interpreter.",
                )
            return TranscriptionResult(available=True, transcript=text, audio_discarded=True)
    except Exception:
        return TranscriptionResult(
            available=False,
            audio_discarded=True,
            fallback_guidance="Voice service unavailable. Please use text input or request a live interpreter.",
        )
    finally:
        # Explicitly clear reference to temporary audio buffer
        del audio_bytes
