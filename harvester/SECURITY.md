# Security Policy — ŽYREN Harvester (`zrc-harvester`)

## Built-In Security Guarantees
- **Secret Isolation:** `.env` files are strictly gitignored. CLI diagnostics (`zrc-harvest doctor`), logs, and the Mission Control Web UI only ever inspect or display boolean key presence (`has_secret()`), never secret values.
- **Local-Only Mission Control UI:** The FastAPI dashboard binds strictly to `127.0.0.1`, reads `harvester_state.db` in read-only SQLite WAL mode (`?mode=ro` + `PRAGMA query_only=ON`), and protects all mutating endpoints with per-session constant-time CSRF tokens (`X-ZRC-CSRF`).
- **Outbound SSRF & Archive Guards:** Every downloaded artifact and RSS feed passes `validate_outbound_url()` (blocking loopback, link-local, and RFC1918 private IPs), strict streaming byte caps (`max_pdf_mb`, `max_tarball_mb`), and archive path-traversal / decompression-bomb verification (`verify_archive_safety()`).
- **Prompt Injection Defense:** All untrusted external metadata sent to `planner_llm` and `triage_llm` is isolated inside explicit `<UNTRUSTED_*>` XML delimiters with tool-less structured JSON output only.

## Reporting a Vulnerability
Please report security issues privately via GitHub Security Advisories rather than opening a public issue.
