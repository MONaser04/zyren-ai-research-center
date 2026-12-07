"""Deterministic report renderer replacing {{ledger:<ulid>.<field>}} from verified receipts."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from zrc.config import ZRCPaths
from zrc.storage.receipts import load_receipt, verify_receipt_signature


TOKEN_RE = re.compile(r"\{\{\s*ledger:([A-Za-z0-9_-]+)\.([A-Za-z0-9_.\-]+)\s*\}\}")


def _resolve_dotted_field(receipt: dict[str, Any], field_path: str) -> Any:
    # Shortcut: check receipt["metrics"][field_path] directly first
    if field_path in receipt.get("metrics", {}):
        return receipt["metrics"][field_path]
    # Otherwise traverse nested keys (e.g., predicate.verdict, git.commit_sha)
    cur: Any = receipt
    for part in field_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise KeyError(f"Field '{field_path}' not found in receipt '{receipt.get('run_ulid')}'")
    return cur


def render_verified_report(
    paths: ZRCPaths,
    template_path: Path,
    output_path: Optional[Path] = None,
    verify_signatures: bool = True,
) -> dict[str, Any]:
    """
    Expand all {{ledger:<run_ulid>.<field>}} tokens strictly from vault/ledger/runs/.
    Fails closed if any receipt is missing, signature invalid, or metric absent.
    """
    template_text = template_path.read_text(encoding="utf-8")
    pub_key_path = paths.keys_dir / "zrc-local.ed25519.pub.pem"
    replacements = 0
    referenced_runs: set[str] = set()

    def _replace(match: re.Match[str]) -> str:
        nonlocal replacements
        run_ulid, field_path = match.group(1), match.group(2)
        receipt = load_receipt(paths, run_ulid)
        if verify_signatures and receipt.get("signature", {}).get("mode") == "ed25519":
            if not pub_key_path.exists():
                raise PermissionError(
                    f"Cannot verify Ed25519 signature for {run_ulid}: missing public key {pub_key_path}"
                )
            if not verify_receipt_signature(receipt, pub_key_path):
                raise PermissionError(f"INVALID_RECEIPT_SIGNATURE for run {run_ulid}")
        val = _resolve_dotted_field(receipt, field_path)
        replacements += 1
        referenced_runs.add(run_ulid)
        if isinstance(val, float):
            return f"{val:.6g}"
        return str(val)

    rendered = TOKEN_RE.sub(_replace, template_text)
    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(rendered, encoding="utf-8")

    return {
        "template": str(template_path),
        "output": str(output_path) if output_path else None,
        "replacements": replacements,
        "referenced_runs": sorted(referenced_runs),
        "rendered_text": rendered,
    }
