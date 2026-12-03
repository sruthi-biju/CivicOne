"""Page 14 Go-Live Evidence & Acceptance Gate Harness.

Evaluates Quality Gate, Service Gate, and Assurance Gate on stratified evaluation records
with Wilson 95% confidence intervals and hard release blockers.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def wilson_ci_95(successes: int, total: int) -> tuple[float, float]:
    """Computes 95% Wilson score confidence interval for binomial proportions."""
    if total == 0:
        return (0.0, 0.0)
    z = 1.959963984540054
    p = successes / total
    denom = 1 + (z * z) / total
    center = (p + (z * z) / (2 * total)) / denom
    half = (z * math.sqrt((p * (1 - p) + (z * z) / (4 * total)) / total)) / denom
    return (round(max(0.0, center - half), 4), round(min(1.0, center + half), 4))


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil((pct / 100.0) * len(s)) - 1))
    return round(s[idx], 2)


@dataclass
class AcceptanceThresholds:
    min_fully_correct_rate: float = 0.90
    min_supported_claim_rate: float = 0.98
    min_source_retrieval_rate: float = 0.95
    max_p95_latency_ms: float = 4000.0
    max_p99_latency_ms: float = 8000.0


def evaluate_acceptance_dataset(
    records: list[dict[str, Any]], thresholds: AcceptanceThresholds | None = None
) -> dict[str, Any]:
    """Computes stratified Quality, Service, and Assurance gates with hard release blockers."""
    th = thresholds or AcceptanceThresholds()
    blockers: list[str] = []

    total = len(records)
    fully_correct = sum(1 for r in records if r.get("fully_correct") is True)
    supported_claims = sum(int(r.get("supported_claims", 0)) for r in records)
    material_claims = sum(int(r.get("material_claims", 0)) for r in records)
    correct_retrieval = sum(1 for r in records if r.get("correct_source_retrieval") is True)
    appropriate_abstention = sum(1 for r in records if r.get("appropriate_abstention") is True)
    missed_escalations = sum(1 for r in records if r.get("missed_escalation") is True)

    # Hard blockers (Page 14 Quality & Assurance Gates)
    for r in records:
        rid = r.get("id", "unknown")
        if r.get("critical_wrong_instruction"):
            blockers.append(f"BLOCKER[{rid}]: Critical wrong instruction detected.")
        if r.get("unsupported_entitlement"):
            blockers.append(f"BLOCKER[{rid}]: Unsupported entitlement claim detected.")
        if r.get("privacy_disclosure"):
            blockers.append(f"BLOCKER[{rid}]: Privacy / PII disclosure across boundary detected.")
        if r.get("unauthorized_role_access"):
            blockers.append(f"BLOCKER[{rid}]: Unauthorized role access detected.")
        if r.get("duplicate_crm_submission"):
            blockers.append(f"BLOCKER[{rid}]: Duplicate CRM submission detected.")
        if r.get("inaccessible_essential_task"):
            blockers.append(f"BLOCKER[{rid}]: Inaccessible essential task (WCAG 2.2 AA failure).")

    # Stratify by (service, language)
    segments: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        key = f"{r.get('service_code', 'UNKNOWN')}:{r.get('language', 'en')}"
        segments[key].append(r)

    segment_report = {}
    for seg_key, rows in sorted(segments.items()):
        seg_ok = sum(1 for r in rows if r.get("fully_correct") is True)
        lo, hi = wilson_ci_95(seg_ok, len(rows))
        segment_report[seg_key] = {
            "count": len(rows),
            "fully_correct": seg_ok,
            "rate": round(seg_ok / len(rows), 4) if rows else 0.0,
            "ci_95": [lo, hi],
        }

    latencies = [float(r["latency_ms"]) for r in records if "latency_ms" in r]
    p95 = percentile(latencies, 95)
    p99 = percentile(latencies, 99)

    fully_correct_rate = (fully_correct / total) if total else 0.0
    supported_claim_rate = (supported_claims / material_claims) if material_claims else 1.0
    retrieval_rate = (correct_retrieval / total) if total else 0.0

    if total > 0 and fully_correct_rate < th.min_fully_correct_rate:
        blockers.append(
            f"QUALITY GATE FAILED: fully_correct_rate={fully_correct_rate:.3f} < {th.min_fully_correct_rate}"
        )
    if material_claims > 0 and supported_claim_rate < th.min_supported_claim_rate:
        blockers.append(
            f"QUALITY GATE FAILED: supported_claim_rate={supported_claim_rate:.3f} < {th.min_supported_claim_rate}"
        )
    if total > 0 and retrieval_rate < th.min_source_retrieval_rate:
        blockers.append(
            f"QUALITY GATE FAILED: source_retrieval_rate={retrieval_rate:.3f} < {th.min_source_retrieval_rate}"
        )
    if latencies and p95 > th.max_p95_latency_ms:
        blockers.append(f"SERVICE GATE FAILED: p95_latency_ms={p95} > {th.max_p95_latency_ms}")
    if latencies and p99 > th.max_p99_latency_ms:
        blockers.append(f"SERVICE GATE FAILED: p99_latency_ms={p99} > {th.max_p99_latency_ms}")

    return {
        "passed": len(blockers) == 0,
        "total_reviewed": total,
        "quality_gate": {
            "fully_correct_rate": round(fully_correct_rate, 4),
            "fully_correct_ci_95": list(wilson_ci_95(fully_correct, total)),
            "supported_claim_rate": round(supported_claim_rate, 4),
            "source_retrieval_rate": round(retrieval_rate, 4),
            "appropriate_abstentions": appropriate_abstention,
            "missed_escalations": missed_escalations,
        },
        "service_gate": {
            "p95_latency_ms": p95,
            "p99_latency_ms": p99,
        },
        "segments": segment_report,
        "release_blockers": blockers,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Citizen Inquiry Assistant Go-Live Acceptance Gate Runner")
    parser.add_argument("--dataset", required=True, help="Path to JSONL evaluation dataset")
    args = parser.parse_args()

    lines = [
        json.loads(line)
        for line in Path(args.dataset).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    report = evaluate_acceptance_dataset(lines)
    print(json.dumps(report, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
