---
name: zrc-research-sweep
description: >-
  Use automatically whenever the user asks to search, investigate, gather literature, find implementations,
  or explore ideas on any research topic inside ŽYREN AI Research Center (ZRC v1.0).
  Routes queries automatically across local ZRC vault, academic search tools (arXiv, Paper Finder, Europe PMC),
  GitHub repos, and web/video sources, and archives EVERY discovered source into ZRC automatically.
---

# ZRC Automatic Multi-Source Search & Capture (`zrc-research-sweep`)

When the user asks a general research question (without naming specific search tools), ALWAYS execute this automatic 3-stage pipeline:

## Stage 1 — Local Vault First (Instant, Offline)
1. Run `uv run zrc search "<query>"` to check already-ingested papers, `.pptx` slides, video transcripts, reference repos, and `vault/DEAD_ENDS.md`.

## Stage 2 — Automatic Online Tool Routing (No Manual Prompting Needed)
Select the best combination of online channels automatically by intent:
- **Academic Papers, Equations & Theory:** Prioritize installed academic search skills (`literature-search-arxiv`, `paper-finder`, `literature-search-europepmc`, `pubmed-database`) PLUS `search_web` for SIGGRAPH/ACM TOG/EGSR/NeurIPS papers not on arXiv.
- **Shaders, Kernels & SOTA Implementations:** Search GitHub repositories and official documentation (NVIDIA, Khronos Slang, Mitsuba, Nerfstudio/gsplat).
- **Technical Blogs, Talks, Benchmarks & Videos:** Use `search_web` to find engineering deep-dives, course pages, and lecture talks.

## Stage 3 — Mandatory Auto-Capture (Never "Skim and Forget")
For **EVERY** relevant source discovered during the sweep — even if it later turns out to be a weak lead or negative result (preserving it prevents future re-reading and records why it wasn't useful):
- arXiv paper -> `uv run zrc ingest arxiv <arxiv_id>` (raw lossless LaTeX)
- Downloaded PDF/PPTX/Video/Folder -> `uv run zrc ingest auto <path>` (3-tier smart content deduplication)
- Web page, blog post, docs, or online talk/video page -> `uv run zrc ingest web "<url>" --notes "<relevance/verdict>"`
- Reference GitHub codebase -> `uv run zrc ingest repo "<repo_url>"`

After archiving, synthesize findings citing exact `source_id`s from `ZRC`.
