"""Normalized [0, 1] hybrid ranking ('newest + most important') with relevance floor & BM25 fallback."""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any

from zrc_harvester.config import RankingWeightsConfig


def _parse_age_days(published_date: str | None) -> float:
    if not published_date:
        return 30.0
    raw = published_date.strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(raw[:25], fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            delta = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
            return max(0.0, delta)
        except ValueError:
            continue
    # Fallback year-only
    m = re.match(r"(\d{4})", raw)
    if m:
        year = int(m.group(1))
        dt = datetime(year, 6, 15, tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    return 30.0


_BM25_STOPWORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "from", "into", "onto", "that", "this", "these", "those",
        "are", "was", "were", "have", "has", "had", "not", "but", "all", "any", "can", "will",
        "through", "about", "over", "under", "between", "using", "used", "use", "via", "per",
        "open", "source", "sources", "paper", "papers", "article", "articles", "blog", "blogs",
        "video", "videos", "talk", "talks", "lecture", "lectures", "course", "courses", "slide",
        "slides", "tutorial", "tutorials", "code", "repo", "repos", "github", "implementation",
        "implementations", "algorithm", "algorithms", "method", "methods", "approach", "system",
        "systems", "model", "models", "technical", "research", "study", "analysis", "review",
        "new", "real", "time", "fast", "high", "low", "based", "data", "how", "why", "what",
    }
)


def compute_bm25_probs(query: str, texts: list[str]) -> list[float]:
    """Deterministic stopword-filtered local BM25 [0, 1] relevance score used when NIM circuit breaker is open."""
    raw_terms = [t for t in re.findall(r"[a-z0-9]{2,}", query.lower()) if len(t) > 2]
    q_terms = {t for t in raw_terms if t not in _BM25_STOPWORDS}
    if not q_terms:
        q_terms = set(raw_terms)
    if not q_terms or not texts:
        return [0.0 for _ in texts]
    docs_tokens = [re.findall(r"[a-z0-9]{2,}", (t or "").lower()) for t in texts]
    avgdl = sum(len(d) for d in docs_tokens) / max(1, len(docs_tokens))
    df: dict[str, int] = {}
    for d in docs_tokens:
        for tok in set(d):
            if tok in q_terms:
                df[tok] = df.get(tok, 0) + 1

    n_docs = len(docs_tokens)
    k1, b = 1.5, 0.75
    raw_scores: list[float] = []
    for d in docs_tokens:
        dl = max(1, len(d))
        tf: dict[str, int] = {}
        for tok in d:
            if tok in q_terms:
                tf[tok] = tf.get(tok, 0) + 1
        score = 0.0
        for qt in q_terms:
            f = tf.get(qt, 0)
            if f == 0:
                continue
            idf = math.log(1.0 + (n_docs - df.get(qt, 0) + 0.5) / (df.get(qt, 0) + 0.5))
            score += idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / max(1.0, avgdl)))
        raw_scores.append(score)

    # Sigmoid-like squashing into [0, 1]
    return [1.0 - math.exp(-0.35 * s) for s in raw_scores]


def score_and_rank_candidates(
    candidates: list[dict[str, Any]],
    weights: RankingWeightsConfig,
    relevance_floor: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Compute normalized [0, 1] hybrid scores, enforce relevance_floor, and return (accepted, rejected).
    """
    if not candidates:
        return [], []

    # Compute P95 impact per modality so citations, GitHub stars, HN points, and video views never mix scales
    by_mod: dict[str, list[float]] = {}
    for c in candidates:
        mod = c.get("modality", "web")
        imp = float(c.get("raw_impact", 0.0) or 0.0)
        by_mod.setdefault(mod, []).append(max(0.0, imp))

    p95_by_mod: dict[str, float] = {}
    for mod, vals in by_mod.items():
        s = sorted(vals)
        idx = min(len(s) - 1, max(0, int(math.ceil(0.95 * len(s))) - 1))
        p95_by_mod[mod] = max(10.0, s[idx])

    lam = math.log(2.0) / max(1.0, weights.recency_half_life_days)
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for c in candidates:
        rerank_prob = float(c.get("rerank_prob", 0.0) or 0.0)
        age_days = _parse_age_days(c.get("published_date"))
        recency = math.exp(-lam * age_days)

        mod = c.get("modality", "web")
        src = str(c.get("source") or "")
        raw_imp = max(0.0, float(c.get("raw_impact", 0.0) or 0.0))
        if raw_imp == 0.0 and (age_days < 7.0 or src in {"arxiv", "openreview", "crossref", "media_ccc", "peertube"}):
            # Fair prior for brand-new items & citation-free APIs (e.g. arXiv full LaTeX) so they aren't starved behind OpenAlex stubs
            importance = 0.45
        else:
            p95 = p95_by_mod.get(mod, 10.0)
            importance = min(1.0, math.log1p(raw_imp) / math.log1p(p95))

        if c.get("direction") == "backward":
            # Historical Backward Drill uses recency-neutral weights so landmark older papers/repos aren't crushed
            final_score = 0.65 * rerank_prob + 0.35 * importance
        else:
            final_score = (
                weights.relevance * rerank_prob
                + weights.recency * recency
                + weights.importance * importance
            )
        c["scores"] = {
            "final": round(final_score, 4),
            "rerank_prob": round(rerank_prob, 4),
            "recency": round(recency, 4),
            "importance": round(importance, 4),
        }
        c["final_score"] = round(final_score, 4)

        if rerank_prob >= relevance_floor:
            accepted.append(c)
        else:
            c["reject_reason"] = f"Below relevance_floor ({rerank_prob:.3f} < {relevance_floor:.3f})"
            rejected.append(c)

    accepted.sort(key=lambda x: x["final_score"], reverse=True)
    return accepted, rejected
