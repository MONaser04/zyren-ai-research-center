---
name: zrc-research-sweep
description: >-
  Use automatically whenever the user asks to search, investigate, gather literature, find implementations,
  or explore ideas on any research topic inside ŽYREN AI Research Center (ZRC v1.1).
  Automatically detects and switches to the right isolated ZRC project from natural language (zero CMD needed by the user),
  routes queries across local ZRC vault, academic search tools (arXiv, Paper Finder, Europe PMC),
  GitHub repos, and web/video sources, and archives EVERY discovered source into that project automatically.
---

# ZRC Automatic Multi-Source Search & Capture (`zrc-research-sweep`)

When the user asks any research question in natural language (without naming tools or CLI flags), ALWAYS execute this automatic 4-stage pipeline silently — **NEVER ask the user to open CMD or run `zrc` commands manually**:

## Stage 0 — Automatic Conversational Project Routing (Zero CMD)
1. Run `uv run zrc project list` to see existing isolated projects and which one is currently active.
2. Match the user's natural-language request against existing projects:
   - If the user names or describes an existing project (e.g. "path tracing / rendering" -> `path-tracing-neural-rendering`, or "agentic AI" -> `agentic-ai-systems`), switch automatically via `uv run zrc project use <slug>` (if not already active).
   - If the user is clearly starting a brand-new unrelated research field that has no matching project yet, create & activate an isolated project automatically via `uv run zrc project create <slug> --title "<Title>" --use` so the old project's BM25 index is never polluted.
   - Briefly mention in plain language which project you searched/activated (no CLI instructions needed).

## Stage 1 — Isolated Local Vault First (Instant, Offline)
1. Run `uv run zrc search "<query>"` inside the matched project (strictly isolated by default; pass `--all-projects` ONLY if the user explicitly asks to search across all projects).
2. Inspect `vault/projects/<slug>/DEAD_ENDS.md` for prior negative results in that project.

## Stage 2 — Automatic Online Tool Routing (No Manual Prompting Needed)
Select the best combination of online channels automatically by intent:
- **Academic Papers, Equations & Theory:** Prioritize installed academic search skills (`literature-search-arxiv`, `paper-finder`, `literature-search-europepmc`, `pubmed-database`) PLUS `search_web` for SIGGRAPH/ACM TOG/EGSR/NeurIPS/ICLR papers not on arXiv.
- **Code, Frameworks & SOTA Implementations:** Search GitHub repositories and official documentation.
- **Technical Blogs, Talks, Benchmarks & Videos:** Use `search_web` to find engineering deep-dives, course pages, and lecture talks.

## Stage 3 — Mandatory Auto-Capture Into the Matched Project (Never "Skim and Forget")
For **EVERY** relevant source discovered during the sweep — even weak leads or negative results — archive into the matched isolated project (`--project <slug>`):
- arXiv paper -> `uv run zrc ingest arxiv <arxiv_id> --project <slug>` (raw lossless LaTeX)
- Downloaded PDF/PPTX/Video/Folder -> `uv run zrc ingest auto <path> --project <slug>`
- Web page, blog post, docs, or talk page -> `uv run zrc ingest web "<url>" --notes "<relevance/verdict>" --project <slug>`
- Reference GitHub codebase -> `uv run zrc ingest repo "<repo_url>" --project <slug>`

After archiving, synthesize findings citing exact `source_id`s from `ZRC`.
