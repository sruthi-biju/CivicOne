"""Cryptographic primitives: Ed25519 manifest/bundle signing, HMAC webhooks, SHA-256 hashing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def canonical_json_bytes(payload: dict[str, Any]) -> bytes:
    """Deterministic JSON encoding for cryptographic signing and payload hash checks."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def payload_sha256(payload: dict[str, Any]) -> str:
    return sha256_hex(canonical_json_bytes(payload))


def generate_ed25519_keypair_pem() -> tuple[str, str]:
    """Generates an Ed25519 private/public PEM keypair for manifest & emergency bundle signing."""
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv_pem, pub_pem


def sign_ed25519_payload(payload: dict[str, Any], private_key_pem: str) -> str:
    priv = serialization.load_pem_private_key(private_key_pem.encode("utf-8"), password=None)
    if not isinstance(priv, Ed25519PrivateKey):
        raise ValueError("Manifest signing requires an Ed25519 private key.")
    sig = priv.sign(canonical_json_bytes(payload))
    return base64.b64encode(sig).decode("ascii")


def verify_ed25519_payload(payload: dict[str, Any], signature_b64: str, public_key_pem: str) -> bool:
    try:
        pub = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
        if not isinstance(pub, Ed25519PublicKey):
            return False
        pub.verify(base64.b64decode(signature_b64.encode("ascii")), canonical_json_bytes(payload))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def verify_hmac_sha256(body: bytes, signature_header: str, secret: str) -> bool:
    """Constant-time HMAC-SHA256 verification for inbound authoritative system webhooks."""
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    provided = signature_header.removeprefix("sha256=").strip()
    return hmac.compare_digest(expected, provided)
