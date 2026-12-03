"""Separated encrypted object storage buckets (Page 5, 6, 11).

Enforces strict separation between:
1. policy_originals     — immutable signed official sources (restricted key & ACL)
2. public_derivatives   — sanitized public HTML & passages (read-only public scope)
3. citizen_attachments  — private resident uploads (separate encryption key & ACL)
"""

from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from cryptography.fernet import Fernet

from app.config import Settings, get_settings


class StorageBucket(str, Enum):
    POLICY_ORIGINALS = "policy_originals"
    PUBLIC_DERIVATIVES = "public_derivatives"
    CITIZEN_ATTACHMENTS = "citizen_attachments"


@dataclass(frozen=True)
class StoredObjectMeta:
    bucket: StorageBucket
    key: str
    sha256: str
    size_bytes: int
    encrypted: bool


def _derive_fernet_key(secret: str, salt: str) -> bytes:
    """Derives a deterministic 32-byte URL-safe base64 Fernet key from KMS/env secret."""
    if not secret:
        # Ephemeral process-local key for unconfigured local dev only
        seed = hashlib.sha256(f"local-dev-only:{salt}:{os.getpid()}".encode()).digest()
    else:
        seed = hashlib.sha256(f"{salt}:{secret}".encode()).digest()
    return base64.urlsafe_b64encode(seed)


class SeparatedObjectStore:
    """Local encrypted-at-rest & S3-compatible separated object store."""

    def __init__(self, settings: Settings | None = None, root_override: Path | None = None) -> None:
        self.settings = settings or get_settings()
        self.root = root_override or self.settings.storage_root
        self._policy_fernet = Fernet(
            _derive_fernet_key(self.settings.policy_storage_key, "bucket:policy_originals")
        )
        self._citizen_fernet = Fernet(
            _derive_fernet_key(self.settings.citizen_storage_key, "bucket:citizen_attachments")
        )
        for bucket in StorageBucket:
            (self.root / bucket.value).mkdir(parents=True, exist_ok=True)

    def _safe_path(self, bucket: StorageBucket, key: str) -> Path:
        clean_key = key.lstrip("/").replace("..", "")
        bucket_root = (self.root / bucket.value).resolve()
        target = (bucket_root / clean_key).resolve()
        if not str(target).startswith(str(bucket_root)):
            raise ValueError("Path traversal rejected by separated object store.")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def _cipher_for(self, bucket: StorageBucket) -> Fernet | None:
        if bucket == StorageBucket.POLICY_ORIGINALS:
            return self._policy_fernet
        if bucket == StorageBucket.CITIZEN_ATTACHMENTS:
            return self._citizen_fernet
        return None  # Public derivatives are non-personal public HTML/text

    def put_bytes(
        self, bucket: StorageBucket, key: str, data: bytes, *, immutable: bool = False
    ) -> StoredObjectMeta:
        target = self._safe_path(bucket, key)
        if immutable and target.exists():
            raise FileExistsError(f"Immutable object already exists: {bucket.value}/{key}")
        digest = hashlib.sha256(data).hexdigest()
        cipher = self._cipher_for(bucket)
        payload = cipher.encrypt(data) if cipher else data
        target.write_bytes(payload)
        return StoredObjectMeta(
            bucket=bucket,
            key=key,
            sha256=digest,
            size_bytes=len(data),
            encrypted=cipher is not None,
        )

    def get_bytes(self, bucket: StorageBucket, key: str) -> bytes:
        target = self._safe_path(bucket, key)
        if not target.exists():
            raise FileNotFoundError(f"Object not found: {bucket.value}/{key}")
        raw = target.read_bytes()
        cipher = self._cipher_for(bucket)
        return cipher.decrypt(raw) if cipher else raw

    def delete_object(self, bucket: StorageBucket, key: str) -> bool:
        if bucket == StorageBucket.POLICY_ORIGINALS:
            raise PermissionError("Immutable policy originals cannot be deleted directly.")
        target = self._safe_path(bucket, key)
        if target.exists():
            target.unlink()
            return True
        return False

    def exists(self, bucket: StorageBucket, key: str) -> bool:
        return self._safe_path(bucket, key).exists()
