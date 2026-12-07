"""
Windows/Linux-safe Antigravity Stop hook for ZRC v1.0.

- Strictly checks `continuationActive` and `terminationReason` to prevent infinite loops.
- Emits pure ASCII JSON (`ensure_ascii=True`) to avoid Windows 11 UTF-8 UI hangs.
"""

from __future__ import annotations

import json
import os
import sys

os.environ.setdefault("PYTHONUTF8", "1")


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
        # Never loop when already continuing or when stopped by error/cancel
        if payload.get("continuationActive") or payload.get("terminationReason") not in (
            None,
            "",
            "NO_TOOL_CALL",
        ):
            sys.stdout.write(json.dumps({"decision": "stop"}, ensure_ascii=True) + "\n")
            sys.stdout.flush()
            return 0

        sys.stdout.write(json.dumps({"decision": "stop"}, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0
    except Exception:
        sys.stdout.write(json.dumps({"decision": "stop"}, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
