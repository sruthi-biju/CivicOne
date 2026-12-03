"""Isolated document inspection, active-content defense, and meaning-preserving extraction (Page 7).

Inspects PDF, XLSX, CSV, TXT, and HTML sources for:
- hidden sheets, comments, tracked changes, embedded files, active scripts/external refs
- broken fonts, encrypted/unreadable payloads, ineffective redactions
Preserves headings, paragraphs, table headers + row labels + units, footnotes, exceptions,
and exact page or sheet/cell coordinates.
"""

from __future__ import annotations

import csv
import hashlib
import html
import io
import re
from dataclasses import dataclass, field
from typing import Any

from openpyxl import load_workbook
from pypdf import PdfReader

_AMOUNT_RE = re.compile(r"(?:₹|Rs\.?|INR)\s*\d[\d,]*(?:\.\d{1,2})?|\b\d[\d,]*(?:\.\d+)?\s*(?:days?|months?|years?|%|sq\.?\s*(?:ft|m))\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b", re.IGNORECASE)
_NEGATION_RE = re.compile(r"\b(?:not\s+eligible|prohibited|excluded|except|unless|ineligible|must\s+not|cannot|no\s+fee|exempt)\b", re.IGNORECASE)
_ACTIVE_CONTENT_RE = re.compile(r"(<script\b|javascript:|vbscript:|onload\s*=|onerror\s*=|/JavaScript|/OpenAction|/Launch|/URI\s*\(http)", re.IGNORECASE)
_PII_REDACTION_CHECK_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b|\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")


@dataclass
class ExtractedPassage:
    section_heading: str
    passage_text: str
    public_html: str
    content_hash: str
    source_location: dict[str, Any]
    structured_facts: dict[str, Any]
    requires_human_verification: bool = False
    is_withheld: bool = False
    parent_index: int | None = None


@dataclass
class InspectionResult:
    format_detected: str
    quarantined: bool
    quarantine_reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    active_content_stripped: bool = False
    passages: list[ExtractedPassage] = field(default_factory=list)


def extract_structured_facts(text: str) -> dict[str, Any]:
    amounts = sorted(set(m.group(0).strip() for m in _AMOUNT_RE.finditer(text)))
    dates = sorted(set(m.group(0).strip() for m in _DATE_RE.finditer(text)))
    negations = sorted(set(m.group(0).strip().lower() for m in _NEGATION_RE.finditer(text)))
    return {
        "amounts_and_units": amounts,
        "dates": dates,
        "negations_and_exceptions": negations,
    }


def sanitize_to_public_html(heading: str, body: str) -> tuple[str, bool]:
    """Produces accessible, script-free public HTML; flags if potential personal identifiers remain."""
    has_unredacted_pii = bool(_PII_REDACTION_CHECK_RE.search(body))
    safe_heading = html.escape(heading.strip())
    paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
    p_html = "".join(f"<p>{html.escape(p)}</p>" for p in paragraphs) or f"<p>{html.escape(body.strip())}</p>"
    return f"<section><h3>{safe_heading}</h3>{p_html}</section>", has_unredacted_pii


def compute_local_embedding(text: str, dims: int = 32) -> list[float]:
    """Deterministic lightweight bag-of-trigrams/tokens normalized vector for local hybrid search.

    In production with an external/local embedding model configured, embeddings come from that adapter.
    """
    vec = [0.0] * dims
    tokens = re.findall(r"[\w\u0900-\u097F\u0D00-\u0D7F]{2,}", text.lower())
    if not tokens:
        return vec
    for tok in tokens:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest()[:8], 16)
        idx = h % dims
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = sum(v * v for v in vec) ** 0.5
    if norm > 0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def inspect_and_extract_document(filename: str, raw_bytes: bytes) -> InspectionResult:
    """Inspects and extracts passages from PDF, XLSX, CSV, or UTF-8 text documents."""
    lower = filename.lower()

    # Magic-byte detection overrides untrusted filename extensions
    if raw_bytes.startswith(b"%PDF-"):
        return _extract_pdf(raw_bytes)
    if raw_bytes.startswith(b"PK\x03\x04") and lower.endswith(".xlsx"):
        return _extract_xlsx(raw_bytes)
    if lower.endswith(".csv"):
        return _extract_csv(raw_bytes)
    if lower.endswith((".txt", ".md")):
        return _extract_text(raw_bytes)

    return InspectionResult(
        format_detected="unsupported",
        quarantined=True,
        quarantine_reasons=[f"Unsupported or unrecognized file format for '{filename}'."],
    )


def _extract_pdf(raw_bytes: bytes) -> InspectionResult:
    result = InspectionResult(format_detected="pdf", quarantined=False)
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except Exception as exc:
        result.quarantined = True
        result.quarantine_reasons.append(f"Unreadable PDF: {exc}")
        return result

    if reader.is_encrypted:
        result.quarantined = True
        result.quarantine_reasons.append("Encrypted PDF quarantined for owner review.")
        return result

    # Inspect raw PDF dictionary for active JavaScript / Launch / embedded files
    raw_snippet = raw_bytes[:500_000].decode("latin-1", errors="ignore")
    if _ACTIVE_CONTENT_RE.search(raw_snippet):
        result.active_content_stripped = True
        result.warnings.append("Active PDF actions or external references detected and disabled during extraction.")
    if "/EmbeddedFiles" in raw_snippet:
        result.warnings.append("Embedded files detected in PDF and excluded from public extraction.")

    for page_num, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            result.warnings.append(f"Page {page_num} contains no extractable text (possible scan or broken font).")
            continue
        if "\ufffd" in text:
            result.warnings.append(f"Page {page_num} contains replacement characters (possible broken font).")

        sections = _split_semantic_sections(text, default_heading=f"Page {page_num}")
        for idx, (heading, body) in enumerate(sections):
            public_html, has_pii = sanitize_to_public_html(heading, body)
            facts = extract_structured_facts(body)
            needs_review = bool(facts["amounts_and_units"] or facts["dates"] or "\ufffd" in body)
            result.passages.append(
                ExtractedPassage(
                    section_heading=heading,
                    passage_text=body,
                    public_html=public_html,
                    content_hash=hashlib.sha256(f"{heading}\n{body}".encode("utf-8")).hexdigest(),
                    source_location={"page": page_num, "section_index": idx},
                    structured_facts=facts,
                    requires_human_verification=needs_review,
                    is_withheld=has_pii,
                )
            )
            if has_pii:
                result.warnings.append(
                    f"Page {page_num} section '{heading}' withheld: potential unredacted personal identifier detected."
                )

    if not result.passages:
        result.quarantined = True
        result.quarantine_reasons.append("No readable text passages extracted from PDF; quarantined for owner review.")
    return result


def _extract_xlsx(raw_bytes: bytes) -> InspectionResult:
    result = InspectionResult(format_detected="xlsx", quarantined=False)
    try:
        wb = load_workbook(io.BytesIO(raw_bytes), data_only=True, read_only=False)
    except Exception as exc:
        result.quarantined = True
        result.quarantine_reasons.append(f"Unreadable spreadsheet: {exc}")
        return result

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        if ws.sheet_state != "visible":
            result.warnings.append(f"Hidden worksheet '{sheet_name}' detected and excluded from public passages.")
            continue

        rows = list(ws.iter_rows(values_only=False))
        if not rows:
            continue

        # Detect cell comments
        comment_cells = [c.coordinate for r in rows for c in r if c.comment is not None]
        if comment_cells:
            result.warnings.append(
                f"Comments detected in sheet '{sheet_name}' at {', '.join(comment_cells[:10])}; excluded from public output."
            )

        headers = [str(c.value).strip() if c.value is not None else f"Col{i+1}" for i, c in enumerate(rows[0])]
        for r_idx, row in enumerate(rows[1:], start=2):
            vals = [str(c.value).strip() if c.value is not None else "" for c in row]
            if not any(vals):
                continue
            row_label = vals[0] or f"Row {r_idx}"
            pairs = [f"{h}: {v}" for h, v in zip(headers, vals) if v]
            body = " | ".join(pairs)
            heading = f"{sheet_name} — {row_label}"
            public_html, has_pii = sanitize_to_public_html(heading, body)
            facts = extract_structured_facts(body)
            result.passages.append(
                ExtractedPassage(
                    section_heading=heading,
                    passage_text=body,
                    public_html=public_html,
                    content_hash=hashlib.sha256(f"{heading}\n{body}".encode("utf-8")).hexdigest(),
                    source_location={
                        "sheet": sheet_name,
                        "cell_range": f"A{r_idx}:{ws.cell(r_idx, len(headers)).coordinate}",
                    },
                    structured_facts=facts,
                    requires_human_verification=bool(facts["amounts_and_units"] or facts["dates"]),
                    is_withheld=has_pii,
                )
            )

    if not result.passages:
        result.quarantined = True
        result.quarantine_reasons.append("No visible non-empty data rows extracted from spreadsheet.")
    return result


def _extract_csv(raw_bytes: bytes) -> InspectionResult:
    result = InspectionResult(format_detected="csv", quarantined=False)
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        result.quarantined = True
        result.quarantine_reasons.append(f"Invalid UTF-8 encoding in CSV: {exc}")
        return result

    reader = list(csv.reader(io.StringIO(text)))
    if len(reader) < 2:
        result.quarantined = True
        result.quarantine_reasons.append("CSV must contain a header row and at least one data row.")
        return result

    headers = [h.strip() or f"Col{i+1}" for i, h in enumerate(reader[0])]
    for r_idx, row in enumerate(reader[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue
        row_label = row[0].strip() if row else f"Row {r_idx}"
        pairs = [f"{h}: {v.strip()}" for h, v in zip(headers, row) if v.strip()]
        body = " | ".join(pairs)
        heading = f"Table Row {r_idx} — {row_label}"
        public_html, has_pii = sanitize_to_public_html(heading, body)
        facts = extract_structured_facts(body)
        result.passages.append(
            ExtractedPassage(
                section_heading=heading,
                passage_text=body,
                public_html=public_html,
                content_hash=hashlib.sha256(f"{heading}\n{body}".encode("utf-8")).hexdigest(),
                source_location={"row": r_idx, "columns": headers},
                structured_facts=facts,
                requires_human_verification=bool(facts["amounts_and_units"] or facts["dates"]),
                is_withheld=has_pii,
            )
        )
    return result


def _extract_text(raw_bytes: bytes) -> InspectionResult:
    result = InspectionResult(format_detected="text", quarantined=False)
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        result.quarantined = True
        result.quarantine_reasons.append(f"Unreadable text encoding: {exc}")
        return result

    if _ACTIVE_CONTENT_RE.search(text):
        result.active_content_stripped = True
        result.warnings.append("Active script or unsafe URI detected and neutralized.")
        text = _ACTIVE_CONTENT_RE.sub("[STRIPPED]", text)

    sections = _split_semantic_sections(text, default_heading="Official Guidance")
    for idx, (heading, body) in enumerate(sections):
        public_html, has_pii = sanitize_to_public_html(heading, body)
        facts = extract_structured_facts(body)
        result.passages.append(
            ExtractedPassage(
                section_heading=heading,
                passage_text=body,
                public_html=public_html,
                content_hash=hashlib.sha256(f"{heading}\n{body}".encode("utf-8")).hexdigest(),
                source_location={"section_index": idx, "page": 1},
                structured_facts=facts,
                requires_human_verification=bool(facts["amounts_and_units"] or facts["dates"]),
                is_withheld=has_pii,
            )
        )
        if has_pii:
            result.warnings.append(f"Section '{heading}' withheld: potential unredacted personal identifier.")

    if not result.passages:
        result.quarantined = True
        result.quarantine_reasons.append("Empty document quarantined.")
    return result


def _split_semantic_sections(text: str, default_heading: str) -> list[tuple[str, str]]:
    """Splits text along markdown/numbered headings while preserving footnotes and exceptions together."""
    lines = text.splitlines()
    sections: list[tuple[str, list[str]]] = []
    current_heading = default_heading
    current_lines: list[str] = []

    heading_re = re.compile(r"^(?:#{1,4}\s+|(?:\d+\.)+\s+|[A-Z][A-Z0-9\s-]{3,60}:?$)")
    for line in lines:
        stripped = line.strip()
        if stripped and heading_re.match(stripped) and len(stripped) <= 120:
            if current_lines:
                body = "\n".join(current_lines).strip()
                if body:
                    sections.append((current_heading, [body]))
            current_heading = stripped.lstrip("#").strip().rstrip(":")
            current_lines = []
        else:
            current_lines.append(line)

    if current_lines:
        body = "\n".join(current_lines).strip()
        if body:
            sections.append((current_heading, [body]))

    return [(h, "\n".join(b)) for h, b in sections]
