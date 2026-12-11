<div align="center">

# ŽYREN AI Research Center (`ZRC v1.1`) — Multi-Project Isolation Architecture & Execution Plan

**Shared Content-Addressable Blobs (`CAS`) + Physically Isolated Per-Project SQLite FTS5 Indices + Isolated Git MemFS Vaults + Opt-In RRF Cross-Project Federation**

[![Status](https://img.shields.io/badge/Status-Design%20%26%20Execution%20Blueprint-6366F1?style=for-the-badge)]()
[![Target](https://img.shields.io/badge/Target-ZRC%20v1.1%20%2B%20Harvester%20v1.3-10B981?style=for-the-badge)]()
[![Research](https://img.shields.io/badge/Grounded%20In-2025--2026%20SOTA%20RAG%20%26%20Memory-D97706?style=for-the-badge)]()
[![Migration](https://img.shields.io/badge/Migration-Zero%20Data%20Loss%20%7C%20Zero%20Re--Harvest-8B5CF6?style=for-the-badge)]()

</div>

---

## 1. Problem Statement & Current Codebase Audit

When a researcher finishes (or runs concurrently) a project in **Path Tracing & Neural Rendering** (`2,010+` sources) and starts a second unrelated research project in **Agentic AI Systems**, what happens in `ZRC v1.0` today?

Direct inspection of `engine/zrc/storage/db.py`, `engine/zrc/config.py`, `engine/zrc/cli.py`, and `vault/` reveals:

| Layer | Current `ZRC v1.0` State | Impact Under Multi-Project Use |
| :--- | :--- | :--- |
| **SQLite Index (`.zrc/zrc_index.db`)** | Single flat `sources`, `chunks`, `chunks_fts` (FTS5), `toc_nodes`, `semantic_embeddings` tables — **no `project_slug` column or per-project DB** | All domains share one global `BM25` vocabulary & `IDF` statistics; `zrc search` returns mixed-domain chunks |
| **Research Memory (`vault/`)** | Single global `ANCHOR_SPEC.md`, `LESSONS.md` (capped `<= 30` rules), `DEAD_ENDS.md`, `HYPOTHESES.md`, `sources.lock.json`, `ledger/runs/` | **Severe memory contamination** — `ReSTIR`/GPU rules collide with `Agentic AI` rules inside the 30-rule cap |
| **Domain Evaluation (`domains/`)** | Already isolated per domain folder (`domains/<domain_pack>/`) | Cleanly separated; only needs a 1:1 pointer from each project's `project.yaml` |
| **Raw Blobs (`.zrc/blobs/`)** | Already **content-addressed by SHA-256** (`store_blob()`) | Ideal foundation for zero-duplication shared CAS across projects (needs reference-counted purge) |
| **Security Guardrails (`guard_verifiers.py`, `opencode.jsonc`)** | Locks `/vault/ledger/runs/` and `/vault/sources.lock.json` | Must be generalized to protect `vault/projects/*/ledger/runs/` and `vault/projects/*/sources.lock.json` |

---

## 2. December 2026 SOTA Research Evidence (Why Mixing Domains Fails)

Our architectural decision is grounded directly in 2025–2026 peer-reviewed retrieval and agent-memory research:

1. **BM25 IDF Collapse & Filter Starvation in Shared FTS5 Tables:**
   - SQLite FTS5 ranks chunks via BM25 using global Inverse Document Frequency $\text{IDF}(q_i) = \ln\!\left(\frac{N - n(q_i) + 0.5}{n(q_i) + 0.5} + 1\right)$ across the **entire** virtual table.
   - Unrelated domains like *Path Tracing* and *Agentic AI* share dozens of high-value polysemous technical terms (`sampling`, `importance`, `planning`, `tree`, `MCTS`, `cache`, `variance`, `trajectory`, `policy`, `graph`, `eval`, `latency`, `memory`, `routing`, `pipeline`).
   - Adding a mere `WHERE project_slug = ?` column filter inside one shared `chunks_fts` table **does NOT fix BM25 IDF distortion** (statistics remain computed over the mixed corpus) and triggers **Post-Filter Starvation** (top-$K$ FTS5 hits get stripped down to `0–2` chunks after filtering) while serializing all WAL writes on one file.
   - **2025–2026 Production Standard:** **Database-per-Project** (`one SQLite WAL + FTS5 file per project`) guarantees `100%` localized pure `BM25 IDF`, zero statistical bleed, zero filter starvation, and **linear WAL write concurrency** (Harvester can promote Project B while you query/evaluate Project A with zero lock contention).

2. **Hard Distracting Passages & Context Rot (`ACL 2025`, `ICLR 2026`):**
   - *The Distracting Effect: Understanding Irrelevant Passages in RAG* (Amiraz et al., **ACL 2025**) proved that **"hard distracting passages"**—documents sharing lexical/technical overlap (`tree search`, `importance sampling`, `caching`) from the wrong framing—actively derail LLM reasoning rather than being ignored.
   - *Beyond RAG vs. Long-Context: Learning Distraction-Aware Retrieval (LDAR)* (Shim et al., **ICLR 2026**) proved that mixing irrelevant/semi-related context amplifies **Context Rot** and degrades generation accuracy even in frontier 1M-token models.

3. **Cross-Project Agent Memory Contamination (`Letta MemFS`, `Anthropic`, `LangGraph` — 2026 Standard):**
   - Modern agentic frameworks reject flat shared memory stores: **Letta `MemFS`** enforces physical Git/directory tree isolation per project; **Anthropic** enforces filesystem-level isolation per workspace (`CLAUDE.md`); **LangGraph** enforces **reject-by-default** strict namespace scoping (never silently falling back across scopes).
   - Keeping `ANCHOR_SPEC.md`, `LESSONS.md`, `DEAD_ENDS.md`, and `HYPOTHESES.md` physically separated per project eliminates cross-project rule bleed and preserves the `<= 30`-rule hygiene budget for each research campaign.

4. **Shared Content-Addressable Storage (`CAS`) + Reference-Counted Cleanup:**
   - Enterprise multi-project RAG architectures decouple **immutable raw blobs** (stored once by `SHA-256` hash, saving `20–40%` disk and eliminating duplicate PDF/zoom renders when two projects share foundational papers) from **isolated per-project indices & ledgers**.
   - Purging a source from Project A must check reference counts across all projects before deleting or quarantining the underlying `.zrc/blobs/<sha256>` file.

5. **Scale-Invariant Cross-Project Federation (`Reciprocal Rank Fusion`, $k = 60$):**
   - Because raw BM25 scores across separate SQLite FTS5 files are mathematically incomparable (different $N$ and IDF distributions), opt-in interdisciplinary queries (`zrc search "..." --all-projects`) MUST fuse per-project ranked lists via **Reciprocal Rank Fusion (`RRF`)**:
     $$\text{RRF}(d) = \sum_{p \in \mathcal{P}} \frac{1}{60 + \text{rank}_p(d)}$$
     with every hit explicitly tagged with `"project_slug"` so the LLM never confuses domains.

---

## 3. Target Architecture (`ZRC v1.1` — Siloed Projects Over Shared CAS)

```mermaid
flowchart TB
    CLI["zrc CLI / Agent (--project <slug> | ZRC_PROJECT | .zrc/active_project)<br/>Reject-by-Default on Unknown Project"]

    CLI -->|"Default: Active Project ONLY (100% Pure BM25 IDF)"| P1
    CLI -.->|"Opt-In: --all-projects (Scale-Invariant RRF k=60)"| FED["Federated RRF Merger<br/>Tags every hit with project_slug"]
    FED -.-> P1 & P2

    subgraph P1["Project 1: path-tracing-neural-rendering"]
        DB1[".zrc/projects/path-tracing-neural-rendering/zrc_index.db<br/>(Isolated SQLite WAL + FTS5)"]
        V1["vault/projects/path-tracing-neural-rendering/<br/>ANCHOR_SPEC · LESSONS (<=30) · DEAD_ENDS · HYPOTHESES<br/>sources.lock.json · ledger/runs/ · hep/events/ · project.yaml"]
    end

    subgraph P2["Project 2: agentic-ai-systems"]
        DB2[".zrc/projects/agentic-ai-systems/zrc_index.db<br/>(Isolated SQLite WAL + FTS5)"]
        V2["vault/projects/agentic-ai-systems/<br/>ANCHOR_SPEC · LESSONS (<=30) · DEAD_ENDS · HYPOTHESES<br/>sources.lock.json · ledger/runs/ · hep/events/ · project.yaml"]
    end

    DB1 & DB2 -->|"SHA-256 Pointers (Ref-Counted Purge)"| CAS["Shared Immutable CAS (.zrc/blobs/)<br/>pdfs/ · arxiv/ · pptx/ · videos/ · web/ · notes/ · repos/ · zoom_cache/"]
```

### Canonical Directory Layout (`ZRC v1.1`)

```text
zyren-research-center/
├── AGENTS.md                                      # Static root protocol (< 2 KB)
├── budget.yaml                                    # Global compute & storage guardrails
├── opencode.jsonc                                 # Updated to lock vault/projects/*/ledger/runs/* & sources.lock.json
├── domains/
│   ├── path-tracing-neural-rendering/             # Domain Pack #1 (verifiers, eval.py)
│   └── <future-domain-pack>/                      # Domain Pack #2+
├── vault/
│   └── projects/
│       ├── path-tracing-neural-rendering/         # Project #1 (Git-tracked memory & manifest)
│       │   ├── project.yaml                       # Metadata: slug, title, domain_pack, harvester_topic, created_at
│       │   ├── ANCHOR_SPEC.md
│       │   ├── LESSONS.md                         # Clean <= 30-rule cap exclusively for Project #1
│       │   ├── DEAD_ENDS.md
│       │   ├── HYPOTHESES.md
│       │   ├── sources.lock.json                  # Git-tracked manifest strictly for Project #1
│       │   ├── ledger/runs/                       # Signed evaluation receipts
│       │   ├── hep/events/                        # Immutable HEP event logs
│       │   └── drafts/                            # Gitignored scratch drafts
│       └── agentic-ai-systems/                    # Project #2 (100% isolated)
│           └── ...
└── .zrc/                                          # Gitignored local runtime & indices
    ├── active_project                             # Plain UTF-8 active slug (e.g. "path-tracing-neural-rendering")
    ├── blobs/                                     # Shared SHA-256 CAS (pdfs, arxiv, notes, web, repos, zoom_cache)
    ├── quarantine/                                # Recoverable quarantine isolated by project_slug
    ├── runtime/                                   # GPU locks & process state
    └── projects/
        ├── path-tracing-neural-rendering/
        │   └── zrc_index.db                       # Isolated SQLite WAL + FTS5 (pure BM25 IDF)
        └── agentic-ai-systems/
            └── zrc_index.db                       # Isolated SQLite WAL + FTS5 (pure BM25 IDF)
```

### Project Resolution & Reject-by-Default Contract
Resolution precedence for every `zrc` command:
1. Explicit CLI flag `--project <slug>` / `-p <slug>`
2. Environment variable `ZRC_PROJECT=<slug>`
3. Local pointer file `.zrc/active_project`
4. **Legacy backward-compatibility fallback:** ONLY when `.zrc/projects/` does **not** exist at all (e.g., existing isolated `tmp_path` unit tests), `ZRCPaths` resolves to the legacy single-project root layout (`vault/sources.lock.json`, `.zrc/zrc_index.db`). Once `.zrc/projects/` exists, **unknown project slugs are HARD-REJECTED** (`exit code 2`) — never silently falling back to another project!

---

## 4. Zero-Ambiguity Phased Execution Plan (`ZRC v1.1`)

### Phase Z1 — `ZRCPaths` Multi-Project Resolution & `project.yaml` Schema
- **Files:** `engine/zrc/config.py`
- **Changes:**
  - Add `ProjectConfig(BaseModel)`: `slug` (`^[a-z0-9][a-z0-9-]{1,62}$`), `title`, `description`, `domain_pack` (optional), `harvester_topic` (defaults to `slug`), `created_at`.
  - Update `ZRCPaths(root: Path, project: Optional[str] = None)`:
    - Always keeps `self.blobs`, `self.zoom_cache`, `self.repos_dir`, `self.runs_blobs`, `self.runtime`, `self.keys_dir`, `self.quarantine` at shared `.zrc/` root.
    - Detects multi-project mode (`(root / ".zrc" / "projects").is_dir()` or explicit `project` passed):
      - Resolves `project_slug` via explicit arg → `ZRC_PROJECT` → `.zrc/active_project`.
      - Validates slug format and verifies project exists (unless `allow_create=True`); raises `ProjectNotFoundError` otherwise (**reject-by-default**).
      - Routes `self.project_vault = self.vault / "projects" / slug`, `self.db_path = self.zrc_dir / "projects" / slug / "zrc_index.db"`, `self.sources_lock = self.project_vault / "sources.lock.json"`, `self.anchor_spec`, `self.lessons`, `self.dead_ends`, `self.hypotheses_md`, `self.ledger_runs`, `self.hep_events`, `self.drafts`.
    - Adds `list_projects(root: Path) -> list[dict]` and `get_active_project(root: Path) -> str | None`.

### Phase Z2 — CLI Project Management, `--project` Flag & Opt-In RRF Federation
- **Files:** `engine/zrc/cli.py`, `engine/zrc/storage/db.py`, `engine/zrc/storage/blobs.py`, `engine/zrc/storage/hygiene.py`
- **New `zrc project` Subcommand Group:**
  - `zrc project create <slug> --title "..." [--domain <pack>] [--description "..."] [--use]` — scaffolds isolated `vault/projects/<slug>/` templates (`ANCHOR_SPEC.md`, `LESSONS.md`, `DEAD_ENDS.md`, `HYPOTHESES.md`, `sources.lock.json`, `project.yaml`) and initializes `.zrc/projects/<slug>/zrc_index.db`. Idempotent if `--exist-ok` is passed (used by Harvester auto-sync!).
  - `zrc project list` — lists all projects with source counts, chunk counts, active indicator, and linked domain pack.
  - `zrc project use <slug>` — atomically updates `.zrc/active_project` (hard-rejects unknown slugs).
  - `zrc project info [slug]` — prints project metadata, DB size, hygiene status, and `LESSONS.md` rule count.
- **Global `--project / -p` Flag:** Add `--project` to `doctor`, `ingest *`, `search`, `zoom`, `sanitize`, `purge`, `eval`, `critique`, `render-report`, and `pin-verifiers`.
- **Opt-In Cross-Project Search (`zrc search`):**
  - Default: searches active project's `.zrc/projects/<slug>/zrc_index.db` ONLY (`100%` isolated).
  - `--all-projects` or `--projects slug1,slug2`: runs independent BM25 lexical search on each project's SQLite DB (`k_per_project = max(limit * 2, 16)`), merges results via **Reciprocal Rank Fusion (`k = 60`)**, and attaches `"project_slug"` to every hit.
- **Reference-Counted CAS Purge (`zrc purge` / `zrc sanitize --fix`):**
  - Before quarantining/deleting a `.zrc/blobs/<hash>` file, scan all sibling `.zrc/projects/*/zrc_index.db` (`SELECT 1 FROM sources WHERE blob_path = ? LIMIT 1`). Only move the blob to `.zrc/quarantine/` if `ref_count == 0`.

### Phase Z3 — Zero-Loss In-Place Migration Command (`zrc migrate-projects`)
- **Files:** `engine/zrc/storage/migrate.py`, `engine/zrc/cli.py`
- **Behavior (`uv run zrc migrate-projects --default-project path-tracing-neural-rendering`):**
  1. Verifies `.zrc/zrc_index.db` exists and `.zrc/projects/<slug>/zrc_index.db` does not (fully idempotent if already migrated).
  2. Runs `PRAGMA wal_checkpoint(TRUNCATE)` on legacy `.zrc/zrc_index.db` so WAL/SHM flush cleanly.
  3. Moves `.zrc/zrc_index.db` → `.zrc/projects/<slug>/zrc_index.db`.
  4. Moves `vault/{ANCHOR_SPEC.md, LESSONS.md, DEAD_ENDS.md, HYPOTHESES.md, sources.lock.json, ledger/, hep/, drafts/}` → `vault/projects/<slug>/` (leaving `.zrc/blobs/` completely untouched so all `2,010+` existing blob paths stay 100% valid!).
  5. Writes `vault/projects/<slug>/project.yaml` and `.zrc/active_project`.
  6. Runs immediate post-migration `zrc doctor` verification asserting identical source/chunk counts (`0` lost, `0` missing blobs, `hygiene = CLEAN`).

### Phase Z4 — Security Guardrails, `.gitignore`, & Tests
- **Files:** `adapters/antigravity/hooks/guard_verifiers.py`, `opencode.jsonc`, `.gitignore`, `tests/test_multi_project_isolation.py`
- **Changes:**
  - Update `guard_verifiers.py` `PROTECTED_SEGMENTS` to match `/ledger/runs/` and `/sources.lock.json` across any project path (`vault/projects/*/ledger/runs/` & `vault/projects/*/sources.lock.json`).
  - Update `opencode.jsonc` deny patterns to include `vault/projects/*/ledger/runs/*` and `vault/projects/*/sources.lock.json`.
  - Update `.gitignore` to ignore `vault/projects/*/drafts/`.
  - Add **`8` dedicated adversarial & integration tests** in `tests/test_multi_project_isolation.py`:
    1. Pure localized `BM25 IDF` proof (adding 200 Agentic AI docs containing `"sampling"` / `"cache"` does **not** alter BM25 rank/scores in Path Tracing project).
    2. Reject-by-default unknown `--project` slug (never falls back silently).
    3. Isolated `LESSONS.md` / `DEAD_ENDS.md` / `ANCHOR_SPEC.md` per project.
    4. Shared CAS blob deduplication (`SHA-256` stored once across 2 projects).
    5. Reference-counted purge safety (purging a shared paper from Project A preserves the blob for Project B; purging from both quarantines the blob).
    6. Opt-in `--all-projects` RRF (`k=60`) federated search returning properly tagged `project_slug` hits.
    7. Zero-loss `zrc migrate-projects` test (migrating a populated legacy workspace preserves 100% sources, chunks, TOC, and `hygiene = CLEAN`).
    8. Backward compatibility: all `30/30` existing ZRC tests remain `100%` green.

---

## 5. Exit Gates (Definition of Done)

- All `30/30` existing ZRC tests + `8/8` new `test_multi_project_isolation.py` tests pass (`38/38`).
- Live migration of the existing `2,010+`-source `path-tracing-neural-rendering` vault completes in `< 5` seconds with `0` lost sources, `0` missing blobs, and `zrc doctor = OK / CLEAN`.
- Creating a second test project (`agentic-ai-systems`) proves `0` cross-domain bleed on `zrc search` and clean opt-in discovery with `zrc search --all-projects`.
- Companion plan in ŽYREN Harvester (`docs/harvester/05-multi-project-isolation-plan.md`) passes end-to-end auto-promotion into distinct ZRC projects simultaneously.
