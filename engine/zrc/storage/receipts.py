"""Conflict-free per-run receipts, HEP event log, and optional Ed25519 signing."""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any, Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from ulid import ULID

from zrc.config import ZRCPaths
from zrc.storage.blobs import utc_now_iso


def new_ulid() -> str:
    return str(ULID())


def canonical_receipt_payload(receipt: dict[str, Any]) -> bytes:
    """Canonical JSON serialization excluding the signature block for deterministic signing."""
    body = {k: v for k, v in receipt.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def ensure_ed25519_keypair(keys_dir: Path, key_id: str = "zrc-local") -> tuple[Path, Path]:
    keys_dir.mkdir(parents=True, exist_ok=True)
    priv_path = keys_dir / f"{key_id}.ed25519.priv.pem"
    pub_path = keys_dir / f"{key_id}.ed25519.pub.pem"
    if not priv_path.exists() or not pub_path.exists():
        priv = Ed25519PrivateKey.generate()
        priv_bytes = priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
        pub_bytes = priv.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        priv_path.write_bytes(priv_bytes)
        pub_path.write_bytes(pub_bytes)
    return priv_path, pub_path


def sign_receipt(receipt: dict[str, Any], priv_key_path: Path, key_id: str) -> dict[str, Any]:
    priv = serialization.load_pem_private_key(priv_key_path.read_bytes(), password=None)
    if not isinstance(priv, Ed25519PrivateKey):
        raise ValueError("Expected an Ed25519 private key")
    sig = priv.sign(canonical_receipt_payload(receipt))
    signed = dict(receipt)
    signed["signature"] = {
        "mode": "ed25519",
        "key_id": key_id,
        "sig_b64": base64.b64encode(sig).decode("ascii"),
    }
    return signed


def verify_receipt_signature(receipt: dict[str, Any], pub_key_path: Path) -> bool:
    sig_block = receipt.get("signature")
    if not isinstance(sig_block, dict) or sig_block.get("mode") != "ed25519":
        return False
    pub = serialization.load_pem_public_key(pub_key_path.read_bytes())
    if not isinstance(pub, Ed25519PublicKey):
        return False
    try:
        sig = base64.b64decode(sig_block["sig_b64"])
        pub.verify(sig, canonical_receipt_payload(receipt))
        return True
    except Exception:
        return False


def write_receipt(paths: ZRCPaths, receipt: dict[str, Any], sign: bool = True) -> Path:
    paths.ledger_runs.mkdir(parents=True, exist_ok=True)
    run_ulid = receipt["run_ulid"]
    out = dict(receipt)
    if sign:
        priv_path, _ = ensure_ed25519_keypair(paths.keys_dir)
        out = sign_receipt(out, priv_path, key_id="zrc-local")
    dest = paths.ledger_runs / f"{run_ulid}.receipt.json"
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return dest


def load_receipt(paths: ZRCPaths, run_ulid: str) -> dict[str, Any]:
    dest = paths.ledger_runs / f"{run_ulid}.receipt.json"
    if not dest.exists():
        raise FileNotFoundError(f"Receipt not found: {dest}")
    return json.loads(dest.read_text(encoding="utf-8"))


def list_receipts(paths: ZRCPaths) -> list[dict[str, Any]]:
    if not paths.ledger_runs.exists():
        return []
    out = []
    for p in sorted(paths.ledger_runs.glob("*.receipt.json")):
        out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def record_hep_event(
    paths: ZRCPaths,
    hypothesis_id: str,
    domain_id: str,
    run_ulid: str,
    verdict: str,
    predicate: dict[str, Any],
    worker_id: str = "main",
    note: str = "",
) -> Path:
    """Append a conflict-free per-event hypothesis state transition."""
    paths.hep_events.mkdir(parents=True, exist_ok=True)
    event_id = new_ulid()
    safe_worker = "".join(c for c in worker_id if c.isalnum() or c in "-_") or "main"
    payload = {
        "schema_version": "zrc.hep.event.v1",
        "event_ulid": event_id,
        "timestamp_utc": utc_now_iso(),
        "hypothesis_id": hypothesis_id,
        "domain_id": domain_id,
        "run_ulid": run_ulid,
        "verdict": verdict,
        "predicate": predicate,
        "worker_id": safe_worker,
        "note": note,
    }
    dest = paths.hep_events / f"{event_id}_{safe_worker}.json"
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return dest
