<div align="center">

# Zyren Research Center (`ZRC v1.0`) — 3-Way Quantitative Workflow Benchmark

**An Auditable Forensic Comparison: Offline Local Vault (`R1`) vs. Stateless Raw AI + Live Web Search (`R2`) vs. ZRC Full Hybrid Mode (`R3`)**

[![Date](https://img.shields.io/badge/Evaluated-December%202026-0B101E?style=for-the-badge)]()
[![Domain](https://img.shields.io/badge/Domain-Path%20Tracing%20%7C%20ReSTIR%20%7C%20GRIS%20%7C%20MIS-6366F1?style=for-the-badge)]()
[![Winner](https://img.shields.io/badge/Winner-ZRC%20Full%20Hybrid%20(14%2F15%20%7C%2093.3%25)-10B981?style=for-the-badge)]()
[![Audit](https://img.shields.io/badge/Verification-100%25%20Primary--Source%20Audited-8B5CF6?style=for-the-badge)]()

</div>

---

## Executive Verdict

Across a strictly binary, publicly inspectable **15-point scientific & engineering audit** (`0` or `1` per criterion, zero fractional guesswork), verified directly against local SQLite indices, reverse-mapped `zrc zoom` WebP pixel caches, live GitHub HTTP checks (`25` repos), and live Crossref DOI lookups (`7` DOIs):

| Rank | Workflow | Technical (`A1–A10`) | Verification & Memory (`B1–B5`) | Binary Total | Score (%) | Margin vs. Runner-Up |
| :---: | :--- | :---: | :---: | :---: | :---: | :--- |
| **#1** | **R3 — `ZRC` Full Hybrid Mode** *(Local Vault + Live Web + `zrc ingest` + `zrc zoom`)* | **`10 / 10`** | **`4 / 5`** | **`14 / 15`** | **`93.3%`** | **`+33.3` pts** (`+55.6%` relative) over `R2` · **`+60.0` pts** (`+180.0%` relative) over `R1` |
| **#2** | **R2 — Stateless Raw AI + Live Web Search** *(`24` web searches, no vault)* | `7 / 10` | `2 / 5` | **`9 / 15`** | **`60.0%`** | **`+26.7` pts** (`+80.0%` relative) over `R1` |
| **#3** | **R1 — `ZRC` Local-Only Mode** *(Offline vault snapshot `#536`, web disabled)* | `3 / 10` | `2 / 5` | **`5 / 15`** | **`33.3%`** | Baseline (offline-only, `0` full ReSTIR PDFs present at snapshot) |

```mermaid
xychart-beta
    title "Strictly Binary 15-Point Audit Score (%)"
    x-axis ["R1: ZRC Local-Only", "R2: Raw AI + Web", "R3: ZRC Full Hybrid"]
    y-axis "Verified Audit Score (%)" 0 --> 100
    bar [33.3, 60.0, 93.3]
```

> **Core Scientific Takeaway (Zero Spin):**
> Stateless Raw AI + Live Web Search (`R2`) had **zero hallucinations** across `11` peer-reviewed `2024–2026` papers, `3` DOIs, `2` arXiv IDs, and `10 / 10` live GitHub repositories, and nailed classical Veach / GRIS solid-angle equations. The measurable, auditable advantage of **`ZRC` Full Hybrid Mode (`R3`)** is **not** "fixing hallucinations" — it is:
> 1. **50% fewer live web searches** (`12` vs. `24`) by starting from a persistent local vault,
> 2. **Primary-source visual PDF verification** (`28` zoomed WebP pages across `7` PDFs vs. `0`) unlocking verified equations from **4 papers published in 2026**, real paper-measured benchmarks (`ms`, `MAPE`, reservoir bytes, constants), the Primary-Sample Space (`PSS`) Hybrid Shift Jacobian, and the ReSTIR GI Algorithm 4 Jacobian sign/inversion convention trap,
> 3. **Permanent compounding memory** (`18` directly ingested primary artifacts — `12` full PDFs, `1` raw arXiv LaTeX bundle, and `5` official web/repo docs — retained permanently on disk vs. `0` retained after a stateless chat closes).

---

## Mandatory Methodological Disclosure

To maintain strict scientific honesty for public publication (including LinkedIn and technical blogs), this benchmark must be framed as a **3-Workflow Capability Comparison** rather than a single-prompt controlled A/B test because the three prompts differed in specificity:

- **Prompt 1 (`R1` — Offline Local Vault):** Restricted strictly to the local ZRC vault (`vault/sources.lock.json` snapshot `#536`, `2026-12-07T20:04:40Z`), did not permit web search, did not request `2024–2026` coverage, and did not name GRIS / Pairwise MIS / Jacobian equations. At `#536`, **`0` full-text ReSTIR/GRIS PDFs** existed locally (only MIS PDFs, SIGGRAPH transcripts, and paper/repo metadata cards).
- **Prompt 2 (`R2` — Raw AI + Live Web):** Permitted unrestricted web search up to December 2026 and asked for `2024–2026` papers, open-source repositories, and core MIS / path-reuse equations, without explicitly naming `UCW`, `PSS`, or PDF visual zoom.
- **Prompt 3 (`R3` — ZRC Full Hybrid):** Permitted local vault search + live web search + automatic `zrc ingest` + `zrc zoom`, and explicitly named `UCW`, `Pairwise MIS`, reconnection & hybrid shift Jacobians, and visual PDF verification.
- **Concurrent Background Harvester Isolation:** During `R3`'s execution (`#591` at `20:17:22Z` → `#662` at `20:34:44Z`, total vault delta `+71`), forensic timestamp analysis proved **`18` sources were directly ingested by `R3`** (`12` full PDFs + `1` arXiv LaTeX + `5` web/repo pages), while **`53` sources** were concurrently promoted by the background `ŽYREN Harvester` daemon. All metrics below strictly credit `R3` only for its **`18` direct ingests**.

---

## 1. Raw Countable Empirical Metrics (Zero Subjective Estimates)

Every number in the table below was independently verified against `vault/sources.lock.json`, `.zrc/zrc_index.db`, cryptographic reverse-mapping of all `32 / 32` cached images in `.zrc/blobs/zoom_cache/`, live GitHub API / HTTP `HEAD` checks, and the Crossref REST API:

| Auditable Objective Metric | R1: ZRC Local-Only | R2: Raw AI + Live Web | R3: ZRC Full Hybrid |
| :--- | :---: | :---: | :---: |
| **Live Web Searches Executed** | `0` | `24` | **`12`** (`-50%` vs. `R2`) |
| **Primary Artifacts Newly Archived by Agent** | `0` | `0` *(stateless)* | **`18` direct** *(`12` full PDFs + `1` arXiv LaTeX + `5` web/repo docs)* |
| **PDF Pages Visually Verified (`zrc zoom`)** | `5` pages *(`3` MIS PDFs)* | `0` pages | **`28` cached pages** *(`24` reported)* across **`7` PDFs** |
| **Core Equation Families Covered** *(MIS / GRIS / Pairwise MIS / Jacobians)* | `1 / 4` *(MIS only)* | `4 / 4` *(solid-angle only; mixed `r/q` vs. `x/y` notation)* | **`4 / 4`** *(solid-angle + `PSS` + Alg. 4 `/` vs. `*` warning)* |
| **2026 Papers With Extracted & Visually Verified Equations** | `0` | `0` | **`4` papers** *(ReSTIR PT Enhanced, ReSTCV, Stochastic Pairwise MIS, Gradient-Domain ReSTIR)* |
| **Paper-Measured Quantitative Benchmarks Cited** *(`ms`, `MAPE`, bytes, constants)* | `0` | `0` | **`4` papers** *(GRIS `5` vs. `12 ms`; ReSTIR GI `6`-frame / `M<=30, 500` / `64×32` `25%` RR; Enhanced `2–3×`, `50%` shifts, `c=0.02`, `88B→64B`; ReSTCV `MAPE 0.664→0.422→0.216`)* |
| **Distinct Peer-Reviewed 2024–2026 Papers Covered** | **`6`** *(missed `6` metadata cards already in vault)* | **`11`** *(`12` incl. Guided ReSTIR FG+ repo; caught ToF ReSTIR 2026)* | **`15`** *(`14` full + `1` I3D 2025 Companion; `+2` unrefereed GitHub projects; missed ToF ReSTIR)* |
| **Live GitHub Repositories Resolving (`HTTP 200`)** | `13` underlying repos *(cited via ZRC hyphenated IDs, not direct URLs)* | **`10 / 10`** *(`HTTP 200`; incl. official `guiqi134/Area-ReSTIR`)* | **`15 / 15`** *(`HTTP 200`: `11` official/author + `4` community/personal; missed `guiqi134/Area-ReSTIR`)* |
| **Fabricated / Hallucinated Papers, DOIs, or Repos** | **`0`** | **`0`** | **`0`** |

---

## 2. Strictly Binary 15-Point Audit Checklist (`0` or `1` Only)

| ID | Explicit Auditable Binary Criterion | R1 | R2 | R3 |
| :---: | :--- | :---: | :---: | :---: |
| **A1** | Explains core `ReSTIR GI` variance/bias failure modes (`>= 4` mechanisms) | `1` | `1` | `1` |
| **A2** | Explains core `ReSTIR PT` variance failure modes (`>= 4` mechanisms) | `1` | `1` | `1` |
| **A3** | Provides mathematically valid `MIS` variance & Balance Heuristic equations | `1` | `1` | `1` |
| **A4** | Provides mathematically valid `GRIS` core equations (`UCW`, `w_i`, `W_Y`, covariance) | `0` | `1` | `1` |
| **A5** | Provides mathematically valid Generalized / Defensive `Pairwise MIS` equations | `0` | `1` | `1` |
| **A6** | Provides mathematically valid Reconnection & Hybrid Shift Jacobian equations | `0` | `1` | `1` |
| **A7** | Covers Primary-Sample Space (`PSS`) Hybrid Shift Jacobian **and** flags `ReSTIR GI` Alg. 4 `/` vs. `*` Jacobian convention trap | `0` | `0` | `1` |
| **A8** | Extracts & verifies mathematical equations from `>= 1` paper published in `2026` | `0` | `0` | `1` |
| **A9** | Covers `>= 10` distinct peer-reviewed `2024–2026` `ReSTIR` / `GRIS` papers | `0` | `1` | `1` |
| **A10** | Cites concrete paper-measured quantitative benchmarks (`ms`, `MAPE`, bytes, thresholds) | `0` | `0` | `1` |
| **B1** | Zero fabricated or hallucinated papers, DOIs, or repositories | `1` | `1` | `1` |
| **B2** | `100%` of cited GitHub repositories resolve live (`HTTP 200`) as directly usable links/paths | `0` | `1` | `1` |
| **B3** | Zero precision, notation, attribution, or count-conflation imperfections | `0` | `0` | `0` |
| **B4** | Visually verified PDF equation pages via pixel rendering (`zrc zoom`) | `1` | `0` | `1` |
| **B5** | Persisted newly discovered primary artifacts locally for compounding cross-session reuse | `0` | `0` | `1` |
| — | **Technical Depth Subtotal (`A1–A10`)** | **`3 / 10`** | **`7 / 10`** | **`10 / 10`** |
| — | **Verification & Persistence Subtotal (`B1–B5`)** | **`2 / 5`** | **`2 / 5`** | **`4 / 5`** |
| — | **Final Binary Score (`Out of 15`)** | **`5 / 15` (`33.3%`)** | **`9 / 15` (`60.0%`)** | **`14 / 15` (`93.3%`)** |

---

## 3. Forensic Mathematical & Citation Findings

### Why `R3` Won Technical Depth (`10 / 10` vs. `7 / 10` vs. `3 / 10`)
- **Primary-Source Visual PDF Verification (`28` WebP pages across `7` PDFs):** By downloading the actual official PDFs and inspecting them with `zrc zoom`, `R3` captured details inaccessible from web search snippets alone:
  - **GRIS (`Lin et al., SIGGRAPH 2022`):** Verified `Eq. 9` (`UCW`), `Eq. 19` (piecewise shift-domain indicator `X_i ∈ D(T_i)`), `Eqs. 21–22`, **Theorem 1 finite-sample variance bound (`Eqs. 29–30`, p. 8)**, **Law of Total Variance decomposition (`Eq. 31`, p. 8)**, `Eq. 42` covariance sum, and `Eq. 54` (`PSS` Hybrid Shift Jacobian), plus exact equal-spp frame timings (`12 ms` vs. `5 ms`, pp. 15 & 19).
  - **ReSTIR GI (`Ouyang et al., HPG 2021`):** Visually verified `Eq. 11` (p. 6) and caught the classic **Algorithm 4 Line 11 Jacobian convention trap** (dividing by `|J_{q_n -> q}|` in `Alg. 4` vs. multiplying by `|∂T_i/∂X_i|` in `GRIS Eq. 19`), plus `Fig. 9` contact-shadow bias, `6`-frame validity checks, `M <= 30 / 500` caps, and `64×32` `25%` Russian Roulette blocks (pp. 7–8).
  - **Four `2026` Papers Visually Verified From Full PDFs:**
    1. *ReSTIR PT Enhanced* (`Lin, Kettunen, Wyman — I3D 2026 Best Paper`, DOI `10.1145/3804494`): `Eq. 2` unified `PSS` Jacobian, `Eq. 3` self-inverting reuse textures (`50%` fewer spatial shifts), `Eq. 5` Dual Ray Footprint Threshold (`c = 0.02`, p. 7), `88B → 64B` reservoir compaction, and Vector-Valued Marginalization (pp. 10–11).
    2. *ReSTCV* (`Shi, Wu, Wu, Xu — SIGGRAPH 2026 Honorable Mention`): `Eqs. 7–11` control variate estimator (`α_ij = min(ρ_i / ρ_j, 2.0)`) and `Fig. 2` measured color `MAPE` reduction (`0.664 → 0.422 → 0.216`, p. 5).
    3. *Stochastic Pairwise MIS* (`Hedstrom et al. — Eurographics 2026`): `Eqs. 11a–11b` & `Eqs. 15–19` unbiased stochastic estimator with `P(i) ∝ c_i p̂(X_i) W_{X_i}` and `c_Σ` scaling by `Ñ / M`.
    4. *Gradient-Domain ReSTIR Path Tracing* (`Wang et al. — Eurographics 2026`, DOI `10.1111/cgf.70328`): `Eqs. 18–22` exterior shift `T*(x̄, k) = (τ(x̄), γ(k))` and positivization.
- **Additional Core Literature Captured Exclusively by `R3`:** *Multi-Layer Reservoir Splatting for Temporal Reuse under Disocclusion* (`Hong et al., SIGGRAPH 2026`) and *PSMS-ReSTIR* (`Hong et al., SIGGRAPH Asia 2025` + `Utah-Graphics-Lab/PSMS-ReSTIR`), both missed by `R2`.

### Transparent Audit of Imperfections (Why None Scored `1` on `B3`)
- **`R1` (`ZRC Local-Only`):** Cited hyphenated ZRC internal `source_id` strings instead of direct `github.com` URLs; missed `6` harvested `2024–2026` paper cards already present in the local vault (`ReSTIR BDPT`, `Gradient-Domain ReSTIR`, `Decorrelating ReSTIR`, `ReSTIR PG`, `Area ReSTIR`, `ToF ReSTIR`); lacked `GRIS` / `ReSTIR` equations due to absence of full PDFs at snapshot `#536`.
- **`R2` (`Raw AI + Live Web`):** Mixed `r/q` superscripts on cosines with `x/y` on PDFs/distances inside the Hybrid Shift Jacobian; omitted the `PSS` Jacobian formulation and the `ReSTIR GI Alg. 4` sign/inversion trap; omitted a URL for *RGB ReSTIR (GRIVAPP 2026)*; performed `0` primary PDF visual checks and retained `0` local artifacts.
- **`R3` (`ZRC Full Hybrid`):** Missed *ToF ReSTIR (SIGGRAPH 2026)* despite `arxiv:2605.11536v2` already existing in the local ZRC vault; missed the official `guiqi134/Area-ReSTIR` repository (`192★`, captured by `R2`); listed `2` unrefereed personal GitHub projects (`Reservoir Cascades` [0★], `ReSTIR-GlobalReuse` [1★]) alongside peer-reviewed papers; reported the combined `+71` vault delta without separating its `18` direct ingests from `53` concurrent background Harvester promotions.

---

## 4. Recommended Evidence Assets for Public Sharing

- **Primary Visual Proof (from `.zrc/blobs/zoom_cache/`):**
  - `ReSTIR GI (2021) p. 6` (`Eq. 11` & `Alg. 4 Line 11`): `.zrc/blobs/zoom_cache/ffe2430a6414398dd783.webp`
  - `ReSTIR PT Enhanced (I3D 2026) p. 4` (`Eq. 2` unified `PSS` Hybrid Shift Jacobian): `.zrc/blobs/zoom_cache/88083f6c4d500c2b2b5d.webp`
- **Recommended Follow-Up for a Fully Controlled Paper/Blog Benchmark:** Freeze **one single identical prompt** across all 3 workflows with the background Harvester paused, and record wall-clock latency, token consumption, and blind scoring alongside the 15-point binary checklist above.
