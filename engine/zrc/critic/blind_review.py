"""
Dual-mode blind cross-family critic (`zrc critique`):
- Default `--bundle-only` ($0 extra API billing): builds a narrative-free evidence bundle
  for a clean-slate cross-family subagent (e.g., Claude Opus 5.5 inside Antigravity).
- Optional `--api`: calls an external cross-family LLM endpoint for unattended overnight runs.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from pathlib import Path
from typing import Any, Optional

import httpx

from zrc.config import ZRCPaths
from zrc.storage.blobs import utc_now_iso
from zrc.storage.receipts import list_receipts, load_receipt


def _get_git_diff(root: Path, max_chars: int = 12000) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "diff", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
        )
        diff = proc.stdout.strip()
        if not diff:
            proc2 = subprocess.run(
                ["git", "-C", str(root), "show", "--stat", "--patch", "-n", "1"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )
            diff = proc2.stdout.strip()
        if len(diff) > max_chars:
            return diff[:max_chars] + f"\n... [DIFF TRUNCATED: {len(diff) - max_chars} chars omitted]"
        return diff or "(No git diff available)"
    except Exception:
        return "(Git diff unavailable)"


def build_critique_bundle(paths: ZRCPaths, run_ulid: str) -> dict[str, Any]:
    """Assemble a narrative-free evidence packet stripping all proposer persuasion."""
    receipt = load_receipt(paths, run_ulid)
    hyp_id = receipt.get("hypothesis_id", "UNKNOWN")
    all_receipts = list_receipts(paths)
    counter_evidence = [
        {
            "run_ulid": r["run_ulid"],
            "timestamp_utc": r.get("timestamp_utc"),
            "verdict": r.get("predicate", {}).get("verdict"),
            "metrics": r.get("metrics", {}),
        }
        for r in all_receipts
        if r["run_ulid"] != run_ulid
        and (
            r.get("hypothesis_id") == hyp_id
            or r.get("predicate", {}).get("verdict") == "FALSIFIED"
        )
    ][-5:]

    dead_ends_text = (
        paths.dead_ends.read_text(encoding="utf-8").strip()
        if paths.dead_ends.exists()
        else "(No DEAD_ENDS.md present)"
    )
    diff_text = _get_git_diff(paths.root)
    contact_sheet = receipt.get("artifacts", {}).get("contact_sheet")
    contact_sheet_abs = (
        str((paths.root / contact_sheet).resolve()) if contact_sheet else None
    )

    bundle_dir = paths.runs_blobs / run_ulid
    bundle_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = bundle_dir / "critique_bundle.md"

    md = f"""# Blind Cross-Family Critique Bundle (`{run_ulid}`)

> **STRICT CRITIC INSTRUCTIONS:** You are a clean-slate adversarial falsifier from a DIFFERENT model family than the proposer. You have ZERO access to the proposer's narrative. Inspect ONLY the verified receipt, invariants, counter-evidence, code diff, and visual contact sheet below. Attack hidden overfitting, bias floors, energy leaks, seed noise, and metric gaming. Output a verdict: `PROMOTE` or `REJECT` with exact evidence.

- **Generated At:** `{utc_now_iso()}`
- **Run ULID:** `{run_ulid}`
- **Domain:** `{receipt.get('domain_id')}`
- **Hypothesis:** `{hyp_id}`
- **Deterministic Verdict:** `{receipt.get('predicate', {}).get('verdict')}`
- **Visual Diagnostic Contact Sheet:** `{contact_sheet_abs or 'None'}`

## 1. Verified Machine Receipt
```json
{json.dumps(receipt, indent=2, ensure_ascii=True)}
```

## 2. Prior Counter-Evidence & Falsified Runs
```json
{json.dumps(counter_evidence, indent=2, ensure_ascii=True)}
```

## 3. Confirmed Dead Ends (`vault/DEAD_ENDS.md`)
{dead_ends_text}

## 4. Code Diff Under Review
```diff
{diff_text}
```
"""
    bundle_path.write_text(md, encoding="utf-8")
    return {
        "run_ulid": run_ulid,
        "mode": "bundle-only",
        "bundle_path": str(bundle_path),
        "contact_sheet": contact_sheet_abs,
        "counter_evidence_count": len(counter_evidence),
    }


def run_api_critique(paths: ZRCPaths, run_ulid: str) -> dict[str, Any]:
    """Send the blind critique bundle (+ optional contact sheet) to a configured cross-family API."""
    bundle_info = build_critique_bundle(paths, run_ulid)
    api_url = os.environ.get("ZRC_CRITIC_API_URL")
    api_key = os.environ.get("ZRC_CRITIC_API_KEY")
    model = os.environ.get("ZRC_CRITIC_MODEL", "claude-opus-5-5")
    if not api_url or not api_key:
        raise RuntimeError(
            "ZRC_CRITIC_API_URL and ZRC_CRITIC_API_KEY must be set for `--api` mode. "
            "Use `--bundle-only` (default) to run zero-extra-cost review inside your host subscription."
        )

    bundle_md = Path(bundle_info["bundle_path"]).read_text(encoding="utf-8")
    content: list[dict[str, Any]] = [{"type": "text", "text": bundle_md}]
    cs = bundle_info.get("contact_sheet")
    if cs and Path(cs).exists():
        b64 = base64.b64encode(Path(cs).read_bytes()).decode("ascii")
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:image/webp;base64,{b64}"}}
        )

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 1200,
    }
    with httpx.Client(timeout=90.0) as client:
        resp = client.post(
            api_url,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()

    review_text = data["choices"][0]["message"]["content"].strip()
    out_path = Path(bundle_info["bundle_path"]).with_name("critique_report.md")
    out_path.write_text(review_text + "\n", encoding="utf-8")
    return {
        **bundle_info,
        "mode": "api",
        "model": model,
        "report_path": str(out_path),
        "review_preview": review_text[:400],
    }
