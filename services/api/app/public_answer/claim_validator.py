"""Deterministic claim validator enforcing source spans, structured facts, and official link allowlists (Page 8, 11)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from app.config import Settings, get_settings
from app.publishing.extractor import extract_structured_facts

_URL_RE = re.compile(r"https?://[^\s)\"'>]+", re.IGNORECASE)


@dataclass
class ClaimValidationResult:
    passed: bool
    supported_claims: int
    total_claims: int
    violations: list[str] = field(default_factory=list)


def validate_official_links(text: str, allowed_domains: tuple[str, ...]) -> list[str]:
    """Allows only agency-registered official domains in output text (Page 11)."""
    violations: list[str] = []
    for match in _URL_RE.finditer(text):
        url = match.group(0)
        host = (urlparse(url).hostname or "").lower()
        if not any(host == d or host.endswith(f".{d}") for d in allowed_domains):
            violations.append(f"Disallowed external link blocked: {host}")
    return violations


def validate_generated_claims(
    *,
    next_action: str,
    claims: list[dict[str, Any]],
    passages_by_id: dict[str, dict[str, Any]],
    settings: Settings | None = None,
) -> ClaimValidationResult:
    """Verifies every material claim against retrieved passages before display (Page 8).

    Checks:
    1. Every claim cites a valid retrieved passage_id and includes a verbatim quote/span present in the source.
    2. Every amount/unit, date, and negation/exception stated in a claim exists in the cited passage's structured facts.
    3. Any link in generated text belongs strictly to registered official domains.
    """
    cfg = settings or get_settings()
    violations: list[str] = []

    violations.extend(validate_official_links(next_action, cfg.allowed_official_link_domains))

    if not claims:
        return ClaimValidationResult(
            passed=False,
            supported_claims=0,
            total_claims=0,
            violations=["No cited claims supplied; unsupported output blocked."],
        )

    supported = 0
    for idx, claim in enumerate(claims):
        statement = str(claim.get("statement", "")).strip()
        passage_id = str(claim.get("passage_id", "")).strip()
        quote = str(claim.get("quote", "")).strip()

        if not statement or not passage_id or passage_id not in passages_by_id:
            violations.append(f"Claim #{idx+1} missing valid source passage ID.")
            continue

        source = passages_by_id[passage_id]
        source_text = str(source.get("passage_text", ""))
        source_facts = source.get("structured_facts") or extract_structured_facts(source_text)

        # 1. Verify exact quote span exists in the cited passage
        if not quote or quote.lower() not in source_text.lower():
            violations.append(f"Claim #{idx+1} quote span not found verbatim in passage {passage_id}.")
            continue

        # 2. Verify amounts/units, dates, and negations match structured evidence
        claim_facts = extract_structured_facts(statement)
        src_amounts = {a.lower() for a in source_facts.get("amounts_and_units", [])}
        src_dates = {d.lower() for d in source_facts.get("dates", [])}
        src_negs = {n.lower() for n in source_facts.get("negations_and_exceptions", [])}

        claim_ok = True
        for amt in claim_facts["amounts_and_units"]:
            if amt.lower() not in src_amounts and amt.lower() not in source_text.lower():
                violations.append(f"Claim #{idx+1} states unverified amount/unit '{amt}'.")
                claim_ok = False
        for dt in claim_facts["dates"]:
            if dt.lower() not in src_dates and dt.lower() not in source_text.lower():
                violations.append(f"Claim #{idx+1} states unverified date '{dt}'.")
                claim_ok = False
        for neg in claim_facts["negations_and_exceptions"]:
            if neg.lower() not in src_negs and neg.lower() not in source_text.lower():
                violations.append(f"Claim #{idx+1} introduces unverified negation/exception '{neg}'.")
                claim_ok = False

        link_issues = validate_official_links(statement, cfg.allowed_official_link_domains)
        if link_issues:
            violations.extend(link_issues)
            claim_ok = False

        if claim_ok:
            supported += 1

    passed = (len(violations) == 0) and (supported == len(claims))
    return ClaimValidationResult(
        passed=passed,
        supported_claims=supported,
        total_claims=len(claims),
        violations=violations,
    )
