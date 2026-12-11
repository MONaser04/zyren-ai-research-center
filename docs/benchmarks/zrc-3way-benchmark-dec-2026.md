<div align="center">

# ŽYREN AI Research Center (`ZRC v1.1`) — 4-Way Quantitative Workflow Benchmark

**An Auditable Forensic Comparison: Offline Local Vault (`R1`) vs. Stateless Raw AI + Live Web (`R2`) vs. ZRC Full Hybrid (`R3`) vs. ZRC Full Hybrid + `/boost` on Scaled Vault (`R4`)**

[![Date](https://img.shields.io/badge/Evaluated-December%202026-0B101E?style=for-the-badge)]()
[![Domain](https://img.shields.io/badge/Domain-Path%20Tracing%20%7C%20ReSTIR%20%7C%20GRIS%20%7C%20MIS-6366F1?style=for-the-badge)]()
[![Top Score](https://img.shields.io/badge/Top%20Score-14%2F15%20(93.3%25)%20%7C%20R3%20%26%20R4%20Tie-10B981?style=for-the-badge)]()
[![Audit](https://img.shields.io/badge/Verification-100%25%20Primary--Source%20%26%20Log%20Audited-8B5CF6?style=for-the-badge)]()

</div>

---

## Executive Verdict

Across a strictly binary, publicly inspectable **15-point scientific & engineering audit** (`0` or `1` per criterion, zero fractional guesswork, zero goalpost-moving), independently re-verified from scratch against:
- All four complete unedited responses and **all four original execution logs** (exact wall-clock timings, LLM calls, and token telemetry on identical model `gemini-4-neon-high`),
- Local SQLite indices, `vault/sources.lock.json`, and cryptographic reverse-mapping of all `145 / 145` cached `zrc zoom` `.webp` renders across `25` primary PDFs,
- Live HTTP `HEAD` checks of all GitHub repositories, live Crossref DOI lookups, official author publication pages (`cwyman.org`, `shuangz.com`, `bulbaberry.xyz`), and official GPU shader source code (`Hercier/ReSTCV`, `TomClabault/HIPRT-Path-Tracer`):

| Rank | Workflow (All on `gemini-4-neon-high`) | Technical (`A1–A10`) | Verification & Memory (`B1–B5`) | Binary Total | Score (%) | Delta vs. `R2` (Raw AI) | Wall-Clock & Token Cost |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **#1 (Tie)** | **`R3` — ZRC Full Hybrid (Single Agent)** *(Vault `#591`)* | **`10 / 10`** | **`4 / 5`** | **`14 / 15`** | **`93.3%`** | **`+33.3` pts** (`+55.6%` rel.) | **`17.17 min`** · `247K` uncached in · `51K` out |
| **#1 (Tie)** | **`R4` — ZRC Full Hybrid + `/boost` (4 Workers)** *(Vault `#1829`)* | **`10 / 10`** | **`4 / 5`** | **`14 / 15`** | **`93.3%`** | **`+33.3` pts** (`+55.6%` rel.) | `56.53 min` (`3.29×` `R3`) · `1.55M` uncached in (`6.26×`) |
| **#3** | **`R2` — Stateless Raw AI + Live Web** *(`24` web searches)* | `7 / 10` | `2 / 5` | **`9 / 15`** | **`60.0%`** | Baseline | **`2.85 min`** · `77K` uncached in · `25K` out |
| **#4** | **`R1` — ZRC Local-Only (Offline)** *(Vault `#536`, `0` web)* | `3 / 10` | `2 / 5` | **`5 / 15`** | **`33.3%`** | `-26.7` pts | `4.85 min` · `155K` uncached in · `28K` out |

```mermaid
xychart-beta
    title "Locked 15-Point Strictly Binary Audit Score (%)"
    x-axis ["R1: Local-Only", "R2: Raw AI + Web", "R3: ZRC Hybrid", "R4: ZRC + /boost"]
    y-axis "Verified Audit Score (%)" 0 --> 100
    bar [33.3, 60.0, 93.3, 93.3]
```

> **Honest Two-Axis Verdict (Zero Spin):**
> 1. **`ZRC` Full Hybrid (`R3` & `R4`) decisively beats Stateless Raw AI (`R2`) by `+33.3` percentage points (`93.3%` vs. `60.0%`)** on identical underlying model weights — not by "fixing hallucinations" (all 4 runs had `0` fabricated papers/DOIs/repos), but by unlocking **primary-source visual PDF verification (`zrc zoom`)**, **`2026` verified equations**, **measured benchmarks**, and **permanent compounding local memory**.
> 2. **Between `R3` and `R4` (100% byte-for-byte identical Arabic prompt + `/boost` + `3.1×` larger vault):**
>    - **Precision, Equation Purity, Efficiency, Token Economy & Vault Hygiene Winner — `R3` (Single-Agent Hybrid):** `22/22` (`100.0%`) valid display equations vs. `28/29` (`96.6%`), `100.0%` clean ingests vs. `92.7%`, **`3.29×` faster** (`17.17` vs. `56.53 min`), **`74.5%` fewer web searches** (`12` vs. `47`), and **`6.26×` fewer uncached input tokens** (`247K` vs. `1.55M`).
>    - **Breadth, Visual Depth & Literature/Code Coverage Winner — `R4` (`/boost` + Scaled Vault):** `3.57×` more visually verified PDFs (`25` vs. `7`), `3.07×` more unique zoomed pages (`86` vs. `28`), `2.25×` more `2026` works with verified equations (`9` vs. `4`), `2.50×` more papers with measured benchmarks (`10` vs. `4`), `1.47×` more peer-reviewed `2024–2026` works (`22` vs. `15`), `1.64×` more clickable live GitHub repos (`23/23` vs. `14/14`), and `2.11×` more clean newly archived primary artifacts (`38` vs. `18`).

---

## Mandatory Methodological Disclosure

- **`R3` vs. `R4` is a 100% byte-for-byte controlled prompt test** (`R4`'s prompt stripped of `/boost` equals `R3`'s `777`-character Arabic prompt identically), isolating exactly two variables: **(a)** scaling the local ZRC vault from `#591` → `#1829` sources via `ŽYREN Harvester v1.2`, and **(b)** enabling multi-agent `/boost` delegation (`4` sequential workers across `2` rounds).
- **`R1` and `R2` are workflow-capability comparisons:** `R1` was strictly offline at snapshot `#536` (`0` full ReSTIR PDFs present); `R2` allowed unrestricted live web search up to December 2026 without naming `UCW`, `PSS`, or PDF visual zoom.
- **Background Harvester Isolation:** Forensic timestamp analysis separated concurrent `ŽYREN Harvester` promotions (`53` during `R3`, `49` during `R4`) from direct agent ingests (`18/18` clean for `R3`; `38/41` clean for `R4`, with `3` dirty entries subsequently purged).

---

## 1. Raw Empirical Metrics & Exact Cost Telemetry (All 4 Execution Logs)

Every figure below is measured directly from the four execution logs, `vault/sources.lock.json`, `.zrc/zrc_index.db`, `zoom_cache`, and live HTTP checks:

| Auditable Objective Metric | `R1` (Local-Only `#536`) | `R2` (Raw AI + Web) | `R3` (ZRC Hybrid `#591`) | `R4` (ZRC Hybrid + `/boost` `#1829`) | Exact Delta (`R4 - R3`) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Underlying Model** | `gemini-4-neon-high` | `gemini-4-neon-high` | `gemini-4-neon-high` | `gemini-4-neon-high` | Identical |
| **Clean Report Body Length** | `18,497` chars | `24,540` chars | `32,299` chars | **`38,100` chars** | `+5,801` (`+18.0%`) |
| **Exact Wall-Clock Runtime** | `4.85 min` | **`2.85 min`** | `17.17 min` | `56.53 min` (`6` logs) | **`+39.36 min` (`3.29×`)** |
| **Total LLM Inference Calls** | `18` | **`7`** | `57` | `169` | `+112` (`2.96×`) |
| **Uncached Input Tokens** | `155,433` | **`77,435`** | `247,273` | `1,547,290` | **`+1.30M` (`6.26×`)** |
| **Cached Input Tokens** | `1,446,664` | **`318,984`** | `8,105,469` | `20,522,413` | `+12.42M` (`2.53×`) |
| **Output Tokens** | `28,442` | **`24,947`** | `51,207` | `297,821` | **`+246.6K` (`5.82×`)** |
| **Average `zrc search` Latency** | — | — | `3.00 s` (`4` calls) | **`3.83 s`** (`12` calls) | `+0.83 s` (`< 1.4%` of runtime) |
| **Live Web Searches (`search_web`)** | `0` | `24` | **`12`** (`-50%` vs. `R2`) | `47` | `+35` (`3.92×`) |
| **Direct New Artifacts (Clean / Total)** | `0 / 0` | `0 / 0` *(stateless)* | **`18 / 18` (`100.0%`)** | `38 / 41` (`92.7%`; `3` dirty) | `+20` clean (`2.11×`), `-7.3` pts |
| **Unique PDFs Visually Verified (`zrc zoom`)** | `3` *(MIS only)* | `0` | `7` | **`25`** | **`+18` (`3.57×`)** |
| **Unique `(PDF, Page)` Pairs Zoomed** | `5` pages | `0` pages | `28` pages | **`86` unique pages** | **`+58` (`3.07×`)** |
| **Display Equations (Valid / Total)** | `7 / 7` (`100%`) | `14 / 14` (`100%`) | **`22 / 22` (`100.0%`)** | `28 / 29` (`96.6%`) | `+6` valid (`-3.4` pts purity) |
| **`2026` Works With Verified Equations** | `0` | `0` | `4` papers | **`9` works** (`8` full + `1` poster) | **`+5` (`2.25×`)** |
| **Distinct Peer-Reviewed `2024–2026` Works** | `6` | `11` (`12` w/ repo) | `15` | **`22`** | **`+7` (`+46.7%`)** |
| **Papers With Paper-Measured Benchmarks** | `0` | `0` | `4` papers | **`10` measured** (`+3` hyperparam) | **`+6` (`2.50×`)** |
| **Clickable Live `github.com` URLs (`HTTP 200`)** | `0` (`3` `404`s) | `10 / 10` (`100%`) | `14 / 14` (`15` w/ ID) | **`23 / 23`** (`24` w/ ID) | **`+9` (`+64.3%`, `1.64×`)** |
| **Fabricated Papers, DOIs, or Repos (`B1`)** | **`0`** | **`0`** | **`0`** | **`0`** (`69/69` ZRC IDs real) | `0` |

---

## 2. Locked Strictly Binary 15-Point Audit Checklist (`0` or `1` Only)

| ID | Explicit Auditable Binary Criterion | `R1` | `R2` | `R3` | `R4` |
| :---: | :--- | :---: | :---: | :---: | :---: |
| **A1** | Explains core `ReSTIR GI` variance/bias failure modes (`>= 4` mechanisms) | `1` | `1` | `1` | `1` |
| **A2** | Explains core `ReSTIR PT` variance failure modes (`>= 4` mechanisms) | `1` | `1` | `1` | `1` |
| **A3** | Provides mathematically valid `MIS` variance & Balance Heuristic equations | `1` | `1` | `1` | `1` |
| **A4** | Provides mathematically valid `GRIS` core equations (`UCW`, `w_i`, `W_Y`, covariance) | `0` | `1` | `1` | `1` |
| **A5** | Provides mathematically valid Generalized / Defensive `Pairwise MIS` equations | `0` | `1` | `1` | `1` |
| **A6** | Provides mathematically valid Reconnection & Hybrid Shift Jacobian equations | `0` | `1` | `1` | `1` |
| **A7** | Covers `PSS` Hybrid Shift Jacobian **and** flags `ReSTIR GI` Alg. 4 `/` vs. `*` trap | `0` | `0` | `1` | `1` |
| **A8** | Extracts & verifies mathematical equations from `>= 1` paper published in `2026` | `0` | `0` | `1` | `1` |
| **A9** | Covers `>= 10` distinct peer-reviewed `2024–2026` `ReSTIR` / `GRIS` papers | `0` | `1` | `1` | `1` |
| **A10** | Cites concrete paper-measured quantitative benchmarks (`ms`, `MAPE`, bytes, thresholds) | `0` | `0` | `1` | `1` |
| **B1** | Zero fabricated or hallucinated papers, DOIs, or repositories | `1` | `1` | `1` | `1` |
| **B2** | `100%` of cited GitHub repositories resolve live (`HTTP 200`) as directly usable links/paths | `0` | `1` | `1` | `1` |
| **B3** | Zero precision, notation, attribution, or count-conflation imperfections | `0` | `0` | `0` | `0` |
| **B4** | Visually verified PDF equation pages via pixel rendering (`zrc zoom`) | `1` | `0` | `1` | `1` |
| **B5** | Persisted newly discovered primary artifacts locally for compounding cross-session reuse | `0` | `0` | `1` | `1` |
| — | **Technical Depth Subtotal (`A1–A10`)** | **`3 / 10`** | **`7 / 10`** | **`10 / 10`** | **`10 / 10`** |
| — | **Verification & Persistence Subtotal (`B1–B5`)** | **`2 / 5`** | **`2 / 5`** | **`4 / 5`** | **`4 / 5`** |
| — | **Final Binary Score (`Out of 15`)** | **`5 / 15` (`33.3%`)** | **`9 / 15` (`60.0%`)** | **`14 / 15` (`93.3%`)** | **`14 / 15` (`93.3%`)** |

---

## 3. Forensic Root-Cause Post-Mortem: `R3` vs. `R4` (Inside the Execution Logs)

Inspecting all `6` internal brain logs of `R4` (`parent` + `coordinator` + `4` workers) vs. `R3` isolated every cause cleanly:

### 1. Scaling the Vault (`591` → `1,829` Sources) Was `100%` Net-Positive
- **Zero Search Bottleneck:** Average `zrc search` latency stayed near-instant (`3.00 s` at `591` sources vs. `3.83 s` at `1,829` sources — `< 1.4%` of `R4`'s runtime). In fact, Worker 1 alone finished its full sweep on the `1,829`-source vault in **`12.93 min`** (faster than `R3`'s `17.17 min`).
- **Direct Breadth Gain:** The scaled vault unlocked `7` peer-reviewed `2024–2026` works absent from `R1–R3` (`CGNS` HPG 2026 Best Paper, `Reservoir Splatting` SIGGRAPH 2025, `ReSTIR FG` EGSR 2024, `ReSTIR-SSS` HPG 2024, `ReSTIR Shadow Maps` Eurographics 2025, `Neural Visibility Cache` JCGT 2025, and `Ghost ReSTIR` SIGGRAPH 2026 Posters) plus `+9` clickable live GitHub repos.

### 2. Why `R4` Took `56.53 min` (`3.29×` `R3`) & `6.26×` Uncached Tokens
- **Sequential Multi-Agent Pipeline (`98%` of wall-clock):** `/boost` executed `4` workers strictly sequentially across `2` rounds (`12.93 + 10.10 + 16.85 + 8.53 = 48.41 min` + `8.12 min` coordinator/parent handoff).
- **Real Engine Bug Discovered & Fixed (`engine/zrc/ingest/zoom.py`):** Prior to commit `2cca101`, `zoom.py` hashed `target` *before* stripping `"page:"` or normalizing `bbox`, causing `"5"` vs. `"page:5"` across workers to produce **`42` duplicate WebP renders** (`128` files for `86` unique pages) and `82` redundant image reads. Fixed root-cause via pre-hash target/bbox canonicalization, human-readable cache filenames (`<source>__page-N__<hash12>.webp`), and atomic `os.replace` writes.

### 3. Exact Origin of `R4`'s Imperfections (Three Distinct Root Causes)
- **Handoff-Compression Loss Inside `/boost` Parent Synthesis (`~50%` of errors):** Subagent workers actually got these right, and the final parent synthesizer dropped or merged details while compressing two large subagent reports:
  - *`ReSTIR BDPT` vs. `PSMS-ReSTIR`:* Worker 2 kept them cleanly separated (`Bathroom` MAPE `1.368 → 0.312` belongs exclusively to `ReSTIR BDPT`); the parent glued both into one bullet sentence.
  - *`Mukerjee & Elvira`:* Worker 4 & Coordinator cited `Proposition 1 & Theorem 2`; the parent dropped `Theorem 2`.
  - *`Area ReSTIR` (2024) & `Gradient-Domain ReSTIR` (2026):* All 4 workers analyzed both papers (and zoomed them), yet the parent omitted both from §3's equations (whereas `R3` retained `Gradient-Domain ReSTIR` Eqs. 18–22).
  - *`3` Dirty Vault Entries (`arxiv:2305.15582` + `2` DBLP anti-bot pages):* Worker 4 explicitly warned about all three, yet the parent omitted the disclosure in the final report (subsequently purged via `zrc purge`).
- **`search_web` LLM Summary Hallucinations:** Google Search summaries injected two upstream errors that workers copied without inspecting raw HTML/titles: labeling `LoD ReSTIR` as "SIGGRAPH 2026 Best Paper" (4 official pages — `cwyman.org`, `shuangz.com`, NVIDIA, `bulbaberry.xyz` — confirm it has no award; the adjacent badge on `cwyman.org` belongs to `CGNS`) and mis-linking `arxiv:2305.15582` (an unrelated NLP paper) to `ReSTIR DR`.
- **Published-Paper Bug Caught Against Official Shader Code:** In `ReSTCV` (SIGGRAPH 2026), `R4` transcribed Eq. (10) verbatim from the visually zoomed PDF (p. 6), where the published paper itself omits the shift Jacobian determinants $|\partial T_{i\to j}/\partial Y_i|$ from the shifted integrands — whereas the official shader (`Hercier/ReSTCV`, `SpatialReuse.cs.slang` L434–467) correctly multiplies by `prefixJacobian`. *(Both `R3` and `R4` also cited `Sbert et al. 2018` Eq. 23 neutrally without noting Sbert p. 5's refutation of Veach's proof.)*

---

## 4. Practical Operating Guideline for Researchers

- **Default Daily Research — Single-Agent `ZRC` Full Hybrid (`R3` workflow, no `/boost`):** Delivers the highest precision (`100%` equation purity, zero handoff-compression loss), `100%` clean vault ingestion, **`3.3×` faster turnaround**, and **`6×` lower token consumption** — while automatically benefiting from the full scaled `ZRC` + `Harvester` vault (`3.8s` search latency).
- **Exhaustive Literature Sweeps — `ZRC` Full Hybrid + `/boost` (`R4` workflow):** Reserve for broad multi-dozen-paper surveys where `3×` wider visual PDF & repository coverage justifies the extra time/tokens — and instruct the parent to write per-paper sections directly to a Markdown artifact to eliminate synthesis compression loss.
