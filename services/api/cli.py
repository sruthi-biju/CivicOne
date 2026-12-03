"""Official Agency Administration CLI (Page 2, 7, 13).

Supports onboarding real agency assets without mock/synthetic seeding:
- generate-keys: create Ed25519 signing keys for manifests & emergency bundles
- sign-emergency-bundle: sign and register an official offline emergency JSON bundle
- verify-audit-chain: validate tamper-evident audit hash chain integrity
- replay-deletions: replay deletion tombstones before reopening a restored database
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.audit.logger import verify_audit_chain
from app.db.models import EmergencyBundle
from app.db.session import get_db, init_db
from app.security.crypto import generate_ed25519_keypair_pem, sign_ed25519_payload
from app.storage.buckets import SeparatedObjectStore

import sys

_WORKERS_DIR = str(Path(__file__).resolve().parents[1] / "workers")
if _WORKERS_DIR not in sys.path:
    sys.path.append(_WORKERS_DIR)

from deletion_worker import replay_deletion_tombstones_after_restore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="CivicOne Official Admin CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Initialize database schema")
    sub.add_parser("generate-keys", help="Generate Ed25519 manifest/emergency signing keypair")
    sub.add_parser("verify-audit-chain", help="Verify hash-chained access audit log integrity")
    sub.add_parser("replay-deletions", help="Replay deletion tombstones after backup restore")

    em = sub.add_parser("register-emergency-bundle", help="Sign and register an official emergency bundle JSON")
    em.add_argument("--file", required=True, help="Path to agency-approved multilingual emergency JSON")
    em.add_argument("--version", required=True)
    em.add_argument("--jurisdiction", default="ALL")
    em.add_argument("--valid-days", type=int, default=90)
    em.add_argument("--private-key-file", required=True)

    args = parser.parse_args()

    if args.command == "init-db":
        init_db()
        print("Database initialized.")
    elif args.command == "generate-keys":
        priv, pub = generate_ed25519_keypair_pem()
        print("=== PRIVATE KEY (store in KMS/secrets manager only) ===")
        print(priv)
        print("=== PUBLIC KEY ===")
        print(pub)
    elif args.command == "verify-audit-chain":
        init_db()
        db = next(get_db())
        ok, count = verify_audit_chain(db)
        print(json.dumps({"valid": ok, "entries": count}, indent=2))
        if not ok:
            raise SystemExit(1)
    elif args.command == "replay-deletions":
        init_db()
        db = next(get_db())
        result = replay_deletion_tombstones_after_restore(db, SeparatedObjectStore())
        print(json.dumps(result, indent=2))
    elif args.command == "register-emergency-bundle":
        init_db()
        db = next(get_db())
        payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
        priv_pem = Path(args.private_key_file).read_text(encoding="utf-8")
        now = datetime.now(timezone.utc)
        valid_until = now + timedelta(days=args.valid_days)
        sig = sign_ed25519_payload(
            {
                "version": args.version,
                "jurisdiction_code": args.jurisdiction,
                "payload_json": payload,
                "valid_from": now.isoformat(),
                "valid_until": valid_until.isoformat(),
            },
            priv_pem,
        )
        bundle = EmergencyBundle(
            version=args.version,
            jurisdiction_code=args.jurisdiction,
            payload_json=payload,
            valid_from=now,
            valid_until=valid_until,
            signer_key_id="agency-emergency-key-v1",
            ed25519_signature=sig,
            is_active=True,
        )
        db.add(bundle)
        db.commit()
        print(json.dumps({"registered_version": bundle.version, "valid_until": valid_until.isoformat()}, indent=2))


if __name__ == "__main__":
    main()
