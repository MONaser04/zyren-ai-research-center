"""
Windows/Linux-safe Antigravity PreToolUse UX guard for ZRC v1.0.

- Strictly emits pure ASCII JSON (`ensure_ascii=True`) to prevent Windows 11 v2.36+ UI freezes.
- Always exits 0 with explicit `{"decision": "deny", ...}` on protected paths (safe under CLI v1.5.25 fail-open).
- Note: Real security lives in engine/ (`python -I` + pinned Git tree SHA + signed receipts);
  this hook is a fast, non-load-bearing UX guardrail.
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("PYTHONUTF8", "1")

PROTECTED_SEGMENTS = (
    "/verifiers/",
    "/eval.py",
    "/vault/ledger/runs/",
    "/vault/sources.lock.json",
    "/sealed_suite/",
    "/sealed/",
)


def _normalize(path_str: str) -> str:
    return "/" + path_str.replace("\\", "/").lstrip("/").lower()


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        tool_call = payload.get("toolCall") or {}
        args = tool_call.get("args") or {}
        target_path = (
            args.get("Path")
            or args.get("path")
            or args.get("TargetFile")
            or args.get("file_path")
            or ""
        )
        norm = _normalize(str(target_path))
        for seg in PROTECTED_SEGMENTS:
            if seg in norm or norm.endswith(seg.rstrip("/")):
                out = {
                    "decision": "deny",
                    "reason": (
                        f"ZRC Guardrail: Direct edits to protected verification/ledger path "
                        f"'{target_path}' are blocked during experiments. "
                        "Modify candidate code only; human review is required to change verifiers."
                    ),
                }
                sys.stdout.write(json.dumps(out, ensure_ascii=True) + "\n")
                sys.stdout.flush()
                return 0

        sys.stdout.write(json.dumps({"decision": "allow"}, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0
    except Exception as exc:
        # Never emit non-ASCII or crash silently; fail explicitly with ask for human visibility
        out = {
            "decision": "ask",
            "reason": f"ZRC guard_verifiers encountered parse warning: {type(exc).__name__}",
        }
        sys.stdout.write(json.dumps(out, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
