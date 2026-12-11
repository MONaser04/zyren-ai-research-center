"""
Optional ultra-thin 2-tool stdio MCP bridge (`zrc mcp`).

Designed strictly for hosts lacking native shell/image tools (< 800 tokens total tool schema).
Shell-capable hosts (Antigravity, Claude Code, Codex, Cursor) should prefer the zero-token `zrc` CLI.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from zrc.config import ZRCPaths, find_project_root, load_budget
from zrc.ingest.repos import search_repos_live
from zrc.ingest.zoom import zoom_source
from zrc.storage.db import ZRCIndexDB
from zrc.storage.status import collect_project_status


TOOLS = [
    {
        "name": "zrc_search_zoom",
        "description": "Search the ZRC research vault (papers, PPTX OMML, videos, repos) or lazily zoom a page/timestamp.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["search", "zoom"]},
                "query": {"type": "string"},
                "source_id": {"type": "string"},
                "target": {"type": "string"},
                "limit": {"type": "integer", "default": 6},
            },
            "required": ["action"],
        },
    },
    {
        "name": "zrc_eval_status",
        "description": "Inspect live session status: recent sources, reports, hypotheses, experiment receipts, Harvester, and Git.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "limit": {"type": "integer", "default": 5},
            },
        },
    },
]


def handle_mcp_request(req: dict[str, Any], paths: ZRCPaths) -> dict[str, Any]:
    req_id = req.get("id")
    method = req.get("method", "")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "serverInfo": {"name": "zrc-mcp-bridge", "version": "1.0.0"},
                "capabilities": {"tools": {}},
            },
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        db = ZRCIndexDB(paths.db_path)
        budget = load_budget(paths)
        try:
            if name == "zrc_search_zoom":
                if args.get("action") == "search":
                    q = str(args.get("query", ""))
                    lim = int(args.get("limit", 6))
                    hits = db.search_lexical(q, limit=lim) + search_repos_live(paths, q, limit=lim)
                    payload = [h.__dict__ for h in hits[:lim]]
                elif args.get("action") == "zoom":
                    payload = zoom_source(
                        paths, db, budget, str(args["source_id"]), str(args["target"])
                    )
                else:
                    raise ValueError(f"Unsupported action: {args.get('action')}")
            elif name == "zrc_eval_status":
                lim = int(args.get("limit", 5))
                payload = collect_project_status(paths, db, limit=lim, include_raw_receipts=True)
            else:
                raise ValueError(f"Unknown tool: {name}")

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=True)}]
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> None:
    paths = ZRCPaths(find_project_root())
    paths.ensure_dirs()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        if "id" not in req:
            continue  # notification
        resp = handle_mcp_request(req, paths)
        sys.stdout.write(json.dumps(resp, ensure_ascii=True) + "\n")
        sys.stdout.flush()
