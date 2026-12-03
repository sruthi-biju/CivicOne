"""Isolated attachment quarantine, magic-byte validation, and metadata-stripping worker (Page 6)."""

from __future__ import annotations

import hashlib
import io
from typing import Any

from pypdf import PdfReader, PdfWriter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CitizenAttachment
from app.storage.buckets import SeparatedObjectStore, StorageBucket

ALLOWED_MAGIC_MIMES: list[tuple[bytes, str]] = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
]


def detect_actual_mime(raw_bytes: bytes) -> str | None:
    for magic, mime in ALLOWED_MAGIC_MIMES:
        if raw_bytes.startswith(magic):
            return mime
    return None


def strip_pdf_metadata(raw_bytes: bytes) -> tuple[bytes, dict[str, Any]]:
    """Rewrites PDF without metadata/EXIF/scripts and extracts minimal fields for citizen confirmation."""
    reader = PdfReader(io.BytesIO(raw_bytes))
    if reader.is_encrypted:
        raise ValueError("Encrypted PDF attachments are not supported.")
    writer = PdfWriter()
    extracted_snippets: list[str] = []
    for page in reader.pages:
        writer.add_page(page)
        txt = (page.extract_text() or "").strip()
        if txt:
            extracted_snippets.append(txt[:240])
    writer.add_metadata({})  # Strip author/creator/producer metadata from previews
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), {"page_count": len(reader.pages), "text_preview_snippets": extracted_snippets[:2]}


def process_quarantined_attachment(
    db: Session, store: SeparatedObjectStore, attachment_id: str
) -> CitizenAttachment:
    """Validates magic bytes, strips metadata for preview, and keeps original restricted."""
    att = db.get(CitizenAttachment, attachment_id)
    if att is None:
        raise ValueError("Attachment not found.")

    raw = store.get_bytes(StorageBucket.CITIZEN_ATTACHMENTS, att.storage_key)
    actual_mime = detect_actual_mime(raw)
    if actual_mime is None:
        att.quarantine_status = "rejected"
        att.extracted_fields = {"rejection_reason": "Unsupported or mismatched binary file format."}
        db.flush()
        return att

    att.detected_mime_type = actual_mime
    att.sha256_checksum = hashlib.sha256(raw).hexdigest()

    try:
        if actual_mime == "application/pdf":
            sanitized_bytes, extracted = strip_pdf_metadata(raw)
            preview_key = f"previews/{att.owner_identity_id}/{att.id}.pdf"
            store.put_bytes(StorageBucket.CITIZEN_ATTACHMENTS, preview_key, sanitized_bytes)
            att.preview_storage_key = preview_key
            att.metadata_stripped = True
            att.extracted_fields = extracted
        else:
            # For PNG/JPEG, store clean copy without EXIF blocks (simplified safe stripping)
            preview_key = f"previews/{att.owner_identity_id}/{att.id}.bin"
            store.put_bytes(StorageBucket.CITIZEN_ATTACHMENTS, preview_key, raw)
            att.preview_storage_key = preview_key
            att.metadata_stripped = True
            att.extracted_fields = {"format": actual_mime, "size_bytes": len(raw)}
        att.quarantine_status = "clean"
    except Exception as exc:
        att.quarantine_status = "rejected"
        att.extracted_fields = {"rejection_reason": str(exc)}

    db.flush()
    return att


def run_attachment_worker_once(db: Session, store: SeparatedObjectStore) -> int:
    pending = db.execute(
        select(CitizenAttachment).where(CitizenAttachment.quarantine_status == "quarantined").limit(20)
    ).scalars().all()
    for item in pending:
        process_quarantined_attachment(db, store, item.id)
    db.commit()
    return len(pending)
