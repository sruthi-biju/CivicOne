"""Deterministic private scheme eligibility engine & ward resolver (Page 9).

Runs strictly inside the private boundary. Never sends personal attributes to public search.
Ranks complete matches first, then partial matches needing more info.
Shows criteria_met / applicable_criteria with unknowns separated, flags mandatory exclusions,
and includes official review/appeal rights.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import EligibilityRuleSet, WardOfficeMapping


def _eval_predicate(actual: Any, op: str, expected: Any) -> bool | None:
    if actual is None:
        return None  # Unknown attribute
    if op == "eq":
        return actual == expected
    if op == "neq":
        return actual != expected
    if op == "lte":
        return float(actual) <= float(expected)
    if op == "lt":
        return float(actual) < float(expected)
    if op == "gte":
        return float(actual) >= float(expected)
    if op == "gt":
        return float(actual) > float(expected)
    if op == "in":
        return actual in expected
    if op == "not_in":
        return actual not in expected
    raise ValueError(f"Unsupported rule operator: {op}")


@dataclass
class SchemeEvaluation:
    scheme_code: str
    name: str
    service_code: str
    match_tier: str  # complete_match | needs_more_info | excluded | ineligible
    criteria_met: int
    applicable_criteria: int
    unknown_criteria: list[str]
    failed_criteria: list[str]
    mandatory_exclusions_triggered: list[str]
    review_rights: str
    source_document_id: str


def evaluate_schemes(
    db: Session,
    *,
    attributes: dict[str, Any],
    jurisdiction_code: str,
    locale: str = "en",
    service_code: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(EligibilityRuleSet).where(
        EligibilityRuleSet.is_active.is_(True),
        EligibilityRuleSet.jurisdiction_code.in_([jurisdiction_code, "ALL"]),
    )
    if service_code:
        stmt = stmt.where(EligibilityRuleSet.service_code == service_code)
    rulesets = db.execute(stmt).scalars().all()

    results: list[SchemeEvaluation] = []
    for rs in rulesets:
        exclusions_triggered: list[str] = []
        for ex in rs.mandatory_exclusions or []:
            attr = ex["attribute"]
            res = _eval_predicate(attributes.get(attr), ex["op"], ex["value"])
            if res is True:
                exclusions_triggered.append(ex.get("label", f"Excluded by {attr}"))

        met = 0
        applicable = len(rs.criteria or [])
        unknowns: list[str] = []
        failed: list[str] = []

        for crit in rs.criteria or []:
            attr = crit["attribute"]
            res = _eval_predicate(attributes.get(attr), crit["op"], crit["value"])
            if res is None:
                unknowns.append(attr)
            elif res is True:
                met += 1
            else:
                failed.append(crit.get("label", attr))

        if exclusions_triggered:
            tier = "excluded"
        elif failed:
            tier = "ineligible"
        elif unknowns:
            tier = "needs_more_info"
        else:
            tier = "complete_match"

        results.append(
            SchemeEvaluation(
                scheme_code=rs.scheme_code,
                name=getattr(rs, f"name_{locale}", rs.name_en),
                service_code=rs.service_code,
                match_tier=tier,
                criteria_met=met,
                applicable_criteria=applicable,
                unknown_criteria=unknowns,
                failed_criteria=failed,
                mandatory_exclusions_triggered=exclusions_triggered,
                review_rights=getattr(rs, f"review_rights_{locale}", rs.review_rights_en),
                source_document_id=rs.source_document_id,
            )
        )

    # Order: complete matches first, then needs_more_info, then ineligible, then excluded
    tier_rank = {"complete_match": 0, "needs_more_info": 1, "ineligible": 2, "excluded": 3}
    results.sort(key=lambda r: (tier_rank[r.match_tier], -r.criteria_met, len(r.unknown_criteria)))

    return [
        {
            "scheme_code": r.scheme_code,
            "name": r.name,
            "service_code": r.service_code,
            "match_tier": r.match_tier,
            "criteria_met": r.criteria_met,
            "applicable_criteria": r.applicable_criteria,
            "unknown_criteria": r.unknown_criteria,
            "failed_criteria": r.failed_criteria,
            "mandatory_exclusions_triggered": r.mandatory_exclusions_triggered,
            "review_rights": r.review_rights,
            "source_document_id": r.source_document_id,
        }
        for r in results
    ]


def resolve_ward_privately(db: Session, ward_code: str, locale: str = "en") -> dict[str, Any] | None:
    """Resolves ward to responsible office inside private boundary; emits ONLY broad jurisdiction code."""
    row = db.get(WardOfficeMapping, ward_code)
    if row is None:
        return None
    return {
        "ward_code": row.ward_code,
        "ward_name": getattr(row, f"ward_name_{locale}", row.ward_name_en),
        "broad_jurisdiction_code": row.broad_jurisdiction_code,
        "responsible_office_name": row.responsible_office_name,
        "responsible_office_address": row.responsible_office_address,
        "location_history_stored": False,
    }
