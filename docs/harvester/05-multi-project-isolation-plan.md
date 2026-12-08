<div align="center">

# ŽYREN Harvester (`v1.3`) — End-to-End Multi-Topic Isolation & ZRC Project Routing Plan

**Closing All 5 Multi-Topic Isolation Gaps in SQLite State, Dedup, Disk Slots, Promotion Bridge, and ŽYREN FRAME Mission Control UI**

[![Status](https://img.shields.io/badge/Status-Design%20%26%20Execution%20Blueprint-6366F1?style=for-the-badge)]()
[![Target](https://img.shields.io/badge/Target-Harvester%20v1.3%20%2B%20ZRC%20v1.1-10B981?style=for-the-badge)]()
[![Compatibility](https://img.shields.io/badge/Migration-Zero%20Loss%20%7C%20Legacy%20Slot%20Safe-8B5CF6?style=for-the-badge)]()

</div>

---

## 1. Current Multi-Topic Audit in `ŽYREN Harvester v1.2`

While `ŽYREN Harvester` already exposes **`Create New Research Topic`** in Mission Control (`POST /api/topics/save`) and tags `crawl_cursors`, `runs`, `seen_candidates`, and `claim_queued_items()` with `topic_slug`, a line-by-line audit of `store.py`, `dedup.py`, `orchestrator.py`, `promote.py`, and `ui/server.py` uncovered **5 concrete isolation leaks** that occur as soon as you add a second topic (e.g., `agentic-ai-systems` alongside `path-tracing-neural-rendering`):

| # | Leakage Point (Exact File) | Current Behavior | Consequence Under Multi-Topic Use |
| :---: | :--- | :--- | :--- |
| **1** | **Global `items` Primary Key** (`state/store.py` L64) | `items` uses `item_id TEXT PRIMARY KEY` (no `topic_slug` in PK) | If Topic A and Topic B discover the same paper (e.g. a shared NeurIPS paper), Topic B overwrites Topic A's `topic_slug`, `rerank_prob`, `final_score`, and `state` |
| **2** | **Cross-Topic Dedup & Vectors Leak** (`state/dedup.py`, `state/store.py` L93) | `vectors` table and Tier-1/2/3/4 dedup checks query `items` globally without `WHERE topic_slug = ?` | A paper already in `path-tracing-neural-rendering` gets silently dropped as a duplicate if `agentic-ai-systems` needs it, and Tier-4 semantic clustering clusters unrelated topics together |
| **3** | **Global Harvest Slots & Single Watermark** (`orchestrator.py`, `bridge/promote.py`) | Slots write to `harvest/<YYYY-MM-DD>/<slot>/` and share ONE `last_promoted_slot` watermark | A single promotion stall in Topic A blocks Topic B; `promote.py` calls `zrc ingest` **without `--project <topic_slug>`**, dumping Topic B into Topic A's ZRC index |
| **4** | **Unfiltered Mission Control UI** (`ui/server.py` L125, L163, L214; `app.js`) | `_load_recent_items()`, `_load_pending_items()`, and `get_item_counts()` ignore `active_topic` | Switching to a brand-new topic in the UI still displays `2,010+` items from `path-tracing-neural-rendering` in `Research Feed` and `Synced` KPIs |
| **5** | **Disconnected Topic Creation** (`ui/server.py` L1090 `POST /api/topics/save`) | Creates `topics/<slug>.yaml` locally in Harvester without provisioning a matching ZRC project | Researcher has to manually set up `ZRC` folders or risk polluting the default project |

---

## 2. Target Architecture (`ŽYREN Harvester v1.3` — 100% Topic-Scoped End-to-End)

Every topic slug (e.g. `path-tracing-neural-rendering`, `agentic-ai-systems`) becomes a **first-class isolated lane** from discovery → dedup → ranking → queue → disk slot → ZRC promotion → Mission Control UI:

```mermaid
flowchart LR
    subgraph UI["ŽYREN FRAME UI (Navbar Topic Switcher + 'All Topics' Opt-In Pill)"]
        SW["Active Topic: agentic-ai-systems<br/>Scoped KPIs · Feed · Pending · Drill Depth"]
    end

    subgraph DB["SQLite WAL State (.harvester/harvester_state.db — Schema v2)"]
        T1["items: PK (topic_slug, item_id)<br/>vectors: PK (topic_slug, item_id, model_id)<br/>crawl_cursors · seen_candidates · runs (all topic_slug-scoped)<br/>watermarks: last_promoted_slot:<topic_slug>"]
    end

    subgraph DISK["Topic-Scoped Atomic Harvest Slots"]
        S1["harvest/path-tracing-neural-rendering/YYYY-MM-DD/slot/"]
        S2["harvest/agentic-ai-systems/YYYY-MM-DD/slot/"]
    end

    subgraph ZRC["Zyren Research Center (ZRC v1.1 — Database-per-Project)"]
        ZP1["zrc --project path-tracing-neural-rendering<br/>(.zrc/projects/path-tracing.../zrc_index.db)"]
        ZP2["zrc --project agentic-ai-systems<br/>(.zrc/projects/agentic-ai.../zrc_index.db)"]
    end

    UI <--> DB
    DB --> S1 -->|"promote.py --project path-tracing..."| ZP1
    DB --> S2 -->|"promote.py --project agentic-ai..."| ZP2
```

---

## 3. Zero-Ambiguity Phased Execution Plan (`Harvester v1.3`)

### Phase H6.1 — SQLite Schema v2 In-Place Zero-Loss Migration (`state/store.py`)
- **Files:** `harvester/src/zrc_harvester/state/store.py`
- **Exact Migration (`_migrate_to_topic_scoped_v2()`):**
  - Check `PRAGMA table_info(items)` / `sqlite_master` for compound primary key `(topic_slug, item_id)`.
  - If running on legacy `v1` schema (single-column `item_id PRIMARY KEY`):
    1. Backfill any blank `topic_slug = ''` rows to the default active topic (`path-tracing-neural-rendering`).
    2. Inside a single atomic `BEGIN IMMEDIATE` transaction:
       - Create `items_v2` with `PRIMARY KEY (topic_slug, item_id)` + index `idx_items_topic_state(topic_slug, state, updated_at DESC)` and copy `100%` of existing rows (`0` data loss).
       - Create `vectors_v2` with `PRIMARY KEY (topic_slug, item_id, model_id)` and copy `100%` of existing vectors (joining `items.topic_slug`).
       - Swap tables (`DROP TABLE items; ALTER TABLE items_v2 RENAME TO items;`, same for `vectors`).
       - Copy legacy watermark `last_promoted_slot` → `last_promoted_slot:<default_topic>` (keeping legacy key intact for backward reference).
  - Update all `HarvesterStore` item & vector methods (`upsert_item`, `enqueue_item`, `set_item_state`, `get_item_counts(topic_slug=...)`, `claim_queued_items`, `reap_stale_running_items`, `store_vector`, `find_similar_vectors`) to accept and enforce `topic_slug`.

### Phase H6.2 — Topic-Scoped 4-Tier Deduplication (`state/dedup.py` & `agents/orchestrator.py`)
- **Files:** `harvester/src/zrc_harvester/state/dedup.py`, `harvester/src/zrc_harvester/agents/orchestrator.py`
- **Changes:**
  - Pass `topic_slug = self.topic.slug` into `DedupEngine` Tier-1 (`canonical_id` / arXiv prefix check), Tier-2 (`url_hash`), Tier-3 (`text_hash`), and Tier-4 (vector cosine similarity & `work_cluster_id`).
  - Result: A foundational paper already collected in `path-tracing-neural-rendering` can be independently collected, scored by `agentic-ai-systems`'s reranker pillars, and stored in `agentic-ai-systems` without false duplicate drops or cross-topic clustering.

### Phase H6.3 — Topic-Scoped Harvest Slots & ZRC `--project` Promotion Bridge (`agents/orchestrator.py` & `bridge/promote.py`)
- **Files:** `harvester/src/zrc_harvester/agents/orchestrator.py`, `harvester/src/zrc_harvester/bridge/promote.py`, `harvester/src/zrc_harvester/cli.py`
- **Changes:**
  - **Slot Path:** Write new harvest slots to `harvest/<topic_slug>/<YYYY-MM-DD>/<HH-MM-SSZ_ulid6>/` with `"topic_slug": self.topic.slug` guaranteed in `MANIFEST.json`.
  - **Backward-Compatible Reader:** `find_pending_manifests(paths, topic_slug=...)` reads BOTH new `harvest/<topic_slug>/*/*/MANIFEST.json` AND legacy `harvest/<YYYY-MM-DD>/<slot>/MANIFEST.json` (matching `m["topic_slug"]` or default `path-tracing-neural-rendering`).
  - **Per-Topic Watermark:** `promote_since_watermark(paths, store, zrc_root, topic_slug=...)` uses watermark key `last_promoted_slot:<topic_slug>`, so a stalled item in Topic A **never** blocks Topic B.
  - **ZRC Project Routing:** Before promoting a topic's manifests, `promote.py` ensures the target ZRC project exists (`zrc project create <topic_slug> --exist-ok`), then passes **`--project <topic_slug>`** to every `zrc ingest` CLI invocation.
  - **O(1) Skip Preserved:** Keep the `v1.2.2` O(1) `ALREADY_PROMOTED` lookup scoped strictly to `(topic_slug, item_id)`.

### Phase H6.4 — Topic-Scoped Mission Control Web UI & Instant Topic Switcher (`ui/server.py`, `ui/static/index.html`, `ui/static/app.js`)
- **Files:** `harvester/src/zrc_harvester/ui/server.py`, `harvester/src/zrc_harvester/ui/static/index.html`, `harvester/src/zrc_harvester/ui/static/app.js`
- **Changes:**
  - **Scoped Snapshot (`_collect_snapshot`):**
    - Scope `counts`, `recent_items`, `pending_items`, `runs`, `drill_progress`, and `drill_summary` strictly to `active_topic` by default (optional query param `?scope=all` to view combined library across all topics).
    - Include `topics_summary`: list of all topics with their live `promoted_count`, `queued_count`, `drill_pct`, and `floor_date`.
  - **Navbar Topic Switcher (`index.html` & `app.js`):**
    - Add a compact **Topic Switcher dropdown** directly in the top navigation bar (and an optional **"All Topics"** filter chip inside `Research Feed`) so switching between `path-tracing-neural-rendering` and `agentic-ai-systems` is 1 click — immediately switching KPIs, drill depth, `Research Feed`, and `Pending Sync`.
  - **Auto-Provision ZRC Project on Topic Creation (`POST /api/topics/save`):**
    - When creating a new research topic in the UI, automatically invoke `zrc project create <slug> --title "<slug>" --exist-ok` against `resolved_zrc` so the isolated ZRC database and `vault/projects/<slug>/` folder are ready immediately before Cycle #1 even begins!
  - **Safe Topic Switch While Running:** If Continuous Stream is running and the user switches topics, cleanly stop or finish the active cycle before switching `active_topic` so no items ever cross lanes.

### Phase H6.5 — Automated Regression & Isolation Tests
- **Files:** `harvester/tests/test_multi_topic_isolation.py`
- **Test Cases (`7` new tests alongside all `38/38` existing tests):**
  1. Schema v1 → v2 zero-loss migration test (existing `items`, `vectors`, and `last_promoted_slot` preserved intact).
  2. Shared paper ingested independently into BOTH Topic A and Topic B with distinct `rerank_prob`, `final_score`, and `state` (zero PK overwrite, zero cross-topic Tier-1/4 dedup drop).
  3. Per-topic harvest slot paths (`harvest/<topic_slug>/...`) + legacy slot backward compatibility.
  4. Per-topic promotion watermarks: simulated failure in Topic A does **not** stall Topic B promotion.
  5. `promote.py` passes `--project <topic_slug>` to ZRC CLI and calls `zrc project create <slug> --exist-ok`.
  6. Mission Control `/api/snapshot` strictly isolates `counts`, `recent_items`, and `pending_items` per `active_topic` (and supports `?scope=all`).
  7. End-to-end integration test: Harvester promotes Topic A and Topic B into two physically separate ZRC `zrc_index.db` files sharing `.zrc/blobs/`.

---

## 4. Rollout Order & Safety Guarantees

1. **Execute `ZRC v1.1` (Phases `Z1 → Z4`) first**, verify `38/38` ZRC tests pass, and run `zrc migrate-projects --default-project path-tracing-neural-rendering` (verified via `zrc doctor = OK / CLEAN`).
2. **Execute `Harvester v1.3` (Phases `H6.1 → H6.5`) second**, verify `45/45` Harvester tests pass, and run automatic schema v2 migration on `.harvester/harvester_state.db` while briefly pausing Continuous Stream.
3. **Zero Re-Harvesting Guarantee:** All `2,010+` already-harvested `path-tracing-neural-rendering` items, blobs, cursors, and ZRC chunks migrate in place in `< 5` seconds without losing a single paper, video, or repo.
