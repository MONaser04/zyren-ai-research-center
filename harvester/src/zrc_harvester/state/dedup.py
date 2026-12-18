"""4-tier cross-day deduplication & modality-partitioned soft clustering with Identity-Distinctness Veto."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from zrc_harvester.gateway.security import canonicalize_url
from zrc_harvester.state.store import HarvesterStore


_ARXIV_RE = re.compile(r"(?:arxiv\.org/(?:abs|pdf|e-print)/|arxiv:|10\.48550/arxiv\.)(\d{4}\.\d{4,5})(v(\d+))?", re.IGNORECASE)
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
_YT_RE = re.compile(r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|live/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")
_YT_REJECT_RE = re.compile(r"youtube\.com/(?:shorts/|playlist\?|@|c/|channel/|user/)", re.IGNORECASE)
_GH_RE = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.IGNORECASE)
_OPENREVIEW_RE = re.compile(r"openreview\.net/(?:forum|pdf)\?id=([A-Za-z0-9_-]+)", re.IGNORECASE)
_HF_SPACE_RE = re.compile(r"huggingface\.co/spaces/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.IGNORECASE)
_HF_MODEL_RE = re.compile(r"huggingface\.co/(?!papers/|spaces/|datasets/|blog/|docs/)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", re.IGNORECASE)
_CCC_RE = re.compile(r"media\.ccc\.de/v/([A-Za-z0-9_.-]+)", re.IGNORECASE)
_SE_RE = re.compile(r"https?://([a-z0-9]+)\.(?:stackexchange\.com|stackoverflow\.com)/q(?:uestions)?/(\d+)", re.IGNORECASE)
_ORDINAL_RE = re.compile(
    r"\b(?:part|pt\.?|lecture|lec\.?|chapter|ch\.?|episode|ep\.?|session|week|module|volume|vol\.?)\s*#?\s*(\d+|[ivx]+)\b|\bv(\d+)\b",
    re.IGNORECASE,
)


def compute_normalized_text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def normalize_paper_title(title: str) -> str:
    """Canonical lowercase alphanumeric form for exact paper title deduplication across sources."""
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def compute_readme_shingles(readme_text: str, *, max_shingles: int = 80) -> list[str]:
    """Deterministic 5-word shingle fingerprint of a GitHub README (The Stack v2 clone-detection spec)."""
    cleaned = re.sub(r"https?://\S+", " ", readme_text or "")
    words = re.findall(r"[a-z0-9]+", cleaned.lower())
    if len(words) < 30:
        return []
    shingles = sorted({" ".join(words[i : i + 5]) for i in range(0, min(len(words) - 4, 500), 2)})
    return shingles[:max_shingles]


def readme_jaccard(shingles_a: list[str] | set[str], shingles_b: list[str] | set[str]) -> float:
    """Compute Jaccard similarity between two README 5-gram shingle sets."""
    if not shingles_a or not shingles_b:
        return 0.0
    sa = set(shingles_a)
    sb = set(shingles_b)
    union = len(sa | sb)
    return (len(sa & sb) / union) if union else 0.0


def extract_canonical_identity(
    url: str,
    arxiv_id: str | None = None,
    doi: str | None = None,
    youtube_id: str | None = None,
    github_repo: str | None = None,
) -> tuple[str, str | None, int | None]:
    """Return (canonical_id, arxiv_base_id_or_None, arxiv_version_or_None)."""
    if arxiv_id:
        m = _ARXIV_RE.search(arxiv_id) or re.search(r"(\d{4}\.\d{4,5})(v(\d+))?", arxiv_id)
        if m:
            base = m.group(1)
            ver = int(m.group(3)) if m.group(3) else 1
            return f"arxiv:{base}v{ver}", base, ver
    # Detect arXiv DOIs (10.48550/arXiv.XXXX.XXXXX) BEFORE generic doi: branch to prevent Tier-1 duplicates!
    if doi:
        am = _ARXIV_RE.search(doi)
        if am:
            base = am.group(1)
            ver = int(am.group(3)) if am.group(3) else 1
            return f"arxiv:{base}v{ver}", base, ver
    m = _ARXIV_RE.search(url)
    if m and ("arxiv.org" in url.lower() or "10.48550/arxiv." in url.lower()):
        base = m.group(1)
        ver = int(m.group(3)) if m.group(3) else 1
        return f"arxiv:{base}v{ver}", base, ver

    if doi:
        clean_doi = doi.strip().lower().removeprefix("https://doi.org/").removeprefix("http://doi.org/").rstrip(".")
        return f"doi:{clean_doi}", None, None
    dm = _DOI_RE.search(url)
    if dm and "doi.org" in url.lower():
        return f"doi:{dm.group(1).lower().rstrip('.')}", None, None

    if youtube_id:
        return f"yt:{youtube_id.strip()}", None, None
    if not _YT_REJECT_RE.search(url):
        ym = _YT_RE.search(url)
        if ym:
            return f"yt:{ym.group(1)}", None, None

    cm = _CCC_RE.search(url)
    if cm:
        return f"ccc:{cm.group(1).lower()}", None, None

    om = _OPENREVIEW_RE.search(url)
    if om:
        return f"openreview:{om.group(1)}", None, None

    if github_repo:
        return f"gh:{github_repo.strip().lower().rstrip('/')}", None, None
    gm = _GH_RE.search(url)
    if gm:
        repo = gm.group(1).lower().rstrip("/").removesuffix(".git")
        if repo.count("/") == 1 and not repo.startswith(("features/", "topics/", "explore/", "orgs/")):
            return f"gh:{repo}", None, None

    hs = _HF_SPACE_RE.search(url)
    if hs:
        return f"hf:space/{hs.group(1).lower().rstrip('/')}", None, None
    hm = _HF_MODEL_RE.search(url)
    if hm:
        return f"hf:model/{hm.group(1).lower().rstrip('/')}", None, None

    sm = _SE_RE.search(url)
    if sm:
        site_key = "stackoverflow" if "stackoverflow.com" in url.lower() else sm.group(1).lower()
        return f"se:{site_key}/{sm.group(2)}", None, None

    canon_url = canonicalize_url(url)
    return f"url:{hashlib.sha256(canon_url.encode('utf-8')).hexdigest()[:16]}", None, None


def classify_url_modality(url: str, canonical_id: str) -> tuple[str, str, dict[str, Any]]:
    """
    Reclassify links discovered on HN / Lobste.rs / Blogs / Web Search into their true modality
    so YouTube talks never get scraped by trafilatura as web_article.
    Returns (kind, modality, extra_fields).
    """
    if canonical_id.startswith("yt:"):
        vid = canonical_id.split(":", 1)[1]
        return "video_transcript", "video", {"video_id": vid}
    if canonical_id.startswith("ccc:"):
        return "video_transcript", "video", {"video_id": ""}
    if canonical_id.startswith("gh:"):
        repo = canonical_id.split(":", 1)[1]
        return "github_repo", "code", {"repo_full_name": repo, "default_branch": "main"}
    if canonical_id.startswith("hf:"):
        return "hf_artifact", "code", {}
    if canonical_id.startswith("arxiv:"):
        base_ver = canonical_id.split(":", 1)[1]
        return (
            "arxiv_latex",
            "paper",
            {
                "download_url": f"https://arxiv.org/e-print/{base_ver}",
                "fallback_pdf_url": f"https://arxiv.org/pdf/{base_ver}.pdf",
            },
        )
    if canonical_id.startswith("openreview:"):
        fid = canonical_id.split(":", 1)[1]
        return "pdf", "paper", {"download_url": f"https://openreview.net/pdf?id={fid}"}
    return "web_article", "web", {}


def extract_title_ordinals(title: str) -> tuple[str, ...]:
    """Extract Part/Lecture/Chapter/Version ordinals to prevent false duplicate merges."""
    hits: list[str] = []
    for m in _ORDINAL_RE.finditer(title or ""):
        token = (m.group(1) or m.group(2) or "").lower()
        if token:
            hits.append(f"{m.group(0).split()[0].lower()}:{token}")
    return tuple(hits)


def _arxiv_base_prefix(canonical_id: str) -> str:
    """Strip trailing arXiv version suffix (`v1`, `v2`, ...) WITHOUT splitting on the 'v' inside 'arxiv:'."""
    return re.sub(r"v\d+$", "", canonical_id)


def titles_have_distinct_identity(title_a: str, title_b: str, canon_a: str, canon_b: str) -> bool:
    """Identity-Distinctness Veto: return True when two items MUST NOT be dropped as duplicates."""
    # Distinct canonical DOIs or arXiv base IDs are ALWAYS distinct works
    if canon_a.startswith("doi:") and canon_b.startswith("doi:") and canon_a != canon_b:
        return True
    if canon_a.startswith("arxiv:") and canon_b.startswith("arxiv:"):
        base_a = _arxiv_base_prefix(canon_a)
        base_b = _arxiv_base_prefix(canon_b)
        if base_a != base_b:
            return True
    # Distinct Part/Lecture/Chapter/vN ordinals are NEVER duplicates
    ord_a = extract_title_ordinals(title_a)
    ord_b = extract_title_ordinals(title_b)
    if (ord_a or ord_b) and ord_a != ord_b:
        return True
    return False


@dataclass
class DedupDecision:
    action: str  # KEEP | DROP_TIER0_ZRC | DROP_TIER1_ID | DROP_TIER2_SHA | DROP_TIER3_TEXT | DROP_TIER4_DUP
    reason: str
    work_cluster_id: str
    supersedes_item_id: str | None = None
    matched_item_id: str | None = None


class DedupEngine:
    """4-tier deduplication + cross-modal work_cluster_id linker backed by SQLite WAL."""

    def __init__(
        self, store: HarvesterStore, zrc_db_path: Path | None = None, topic_slug: str | None = None
    ) -> None:
        self.store = store
        self.zrc_db_path = zrc_db_path
        self.topic_slug = topic_slug

    def _exists_in_zrc_vault(
        self,
        canonical_id: str,
        file_sha256: str | None = None,
        content_sha256: str | None = None,
    ) -> str | None:
        """Tier 0: read-only check against main ZRC v1.0 .zrc/zrc_index.db."""
        if not self.zrc_db_path or not self.zrc_db_path.is_file():
            return None
        try:
            uri = f"file:{self.zrc_db_path.as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=3.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only=ON")
            try:
                if file_sha256:
                    r = conn.execute("SELECT source_id FROM sources WHERE sha256 = ? LIMIT 1", (file_sha256,)).fetchone()
                    if r:
                        return str(r["source_id"])
                if content_sha256:
                    r = conn.execute(
                        "SELECT source_id FROM sources WHERE content_sha256 = ? LIMIT 1", (content_sha256,)
                    ).fetchone()
                    if r:
                        return str(r["source_id"])
                if canonical_id.startswith("arxiv:"):
                    base = _arxiv_base_prefix(canonical_id)
                    r = conn.execute(
                        "SELECT source_id FROM sources WHERE source_id = ? OR source_id LIKE ? LIMIT 1",
                        (base, f"{base}v%"),
                    ).fetchone()
                    if r:
                        return str(r["source_id"])
            finally:
                conn.close()
        except Exception:
            return None
        return None

    def evaluate_candidate(
        self,
        *,
        item_id: str,
        canonical_id: str,
        arxiv_base_id: str | None,
        arxiv_version: int | None,
        title: str,
        modality: str,
        file_sha256: str | None = None,
        content_sha256: str | None = None,
        embedding: np.ndarray | None = None,
        embed_model_id: str | None = None,
        topic_slug: str | None = None,
    ) -> DedupDecision:
        scope = topic_slug if topic_slug is not None else self.topic_slug
        default_cluster = f"wc_{hashlib.sha256(canonical_id.encode('utf-8')).hexdigest()[:8]}"

        # Tier 0: Already manually ingested into target project's ZRC vault
        zrc_hit = self._exists_in_zrc_vault(canonical_id, file_sha256=file_sha256, content_sha256=content_sha256)
        if zrc_hit and not (arxiv_base_id and arxiv_version and arxiv_version > 1):
            return DedupDecision(
                action="DROP_TIER0_ZRC",
                reason=f"Already present in ZRC vault ({zrc_hit})",
                work_cluster_id=default_cluster,
                matched_item_id=zrc_hit,
            )

        # Tier 1: Canonical ID exact match + arXiv version revision awareness (strictly topic-scoped)
        existing = self.store.find_committed_by_canonical(canonical_id, topic_slug=scope)
        if existing:
            return DedupDecision(
                action="DROP_TIER1_ID",
                reason=f"Exact canonical ID already committed ({canonical_id})",
                work_cluster_id=existing.get("work_cluster_id") or default_cluster,
                matched_item_id=existing["item_id"],
            )

        supersedes_id: str | None = None
        cluster_id = default_cluster
        if arxiv_base_id and arxiv_version is not None:
            prior_versions = self.store.find_committed_arxiv_versions(arxiv_base_id, topic_slug=scope)
            for pv in prior_versions:
                m = _ARXIV_RE.search(pv["canonical_id"])
                prev_ver = int(m.group(3)) if (m and m.group(3)) else 1
                if arxiv_version <= prev_ver:
                    return DedupDecision(
                        action="DROP_TIER1_ID",
                        reason=f"arXiv {arxiv_base_id}v{arxiv_version} <= committed v{prev_ver}",
                        work_cluster_id=pv.get("work_cluster_id") or default_cluster,
                        matched_item_id=pv["item_id"],
                    )
                # Higher arXiv version (e.g. v2 superseding v1) -> KEEP and link cluster!
                supersedes_id = pv["item_id"]
                cluster_id = pv.get("work_cluster_id") or default_cluster

        # Tier 2: Exact file byte SHA-256 (strictly topic-scoped)
        if file_sha256:
            sha_hit = self.store.find_committed_by_sha(file_sha256=file_sha256, topic_slug=scope)
            if sha_hit:
                return DedupDecision(
                    action="DROP_TIER2_SHA",
                    reason=f"Exact file SHA-256 matches {sha_hit['item_id']}",
                    work_cluster_id=sha_hit.get("work_cluster_id") or cluster_id,
                    matched_item_id=sha_hit["item_id"],
                )

        # Tier 3: Normalized full-text SHA-256 (strictly topic-scoped)
        if content_sha256:
            txt_hit = self.store.find_committed_by_sha(content_sha256=content_sha256, topic_slug=scope)
            if txt_hit and not titles_have_distinct_identity(
                title, txt_hit["title"], canonical_id, txt_hit["canonical_id"]
            ):
                return DedupDecision(
                    action="DROP_TIER3_TEXT",
                    reason=f"Normalized text SHA-256 matches {txt_hit['item_id']}",
                    work_cluster_id=txt_hit.get("work_cluster_id") or cluster_id,
                    matched_item_id=txt_hit["item_id"],
                )

        # Tier 3B: Cross-source exact normalized title deduplication for papers (e.g., arXiv vs OpenAlex vs OpenReview)
        if modality == "paper":
            norm_title = normalize_paper_title(title)
            if len(norm_title) >= 25:
                title_hit = self.store.find_committed_by_normalized_title(title, modality="paper", topic_slug=scope)
                if title_hit and title_hit["item_id"] != item_id:
                    ord_a = extract_title_ordinals(title)
                    ord_b = extract_title_ordinals(title_hit["title"])
                    if not ((ord_a or ord_b) and ord_a != ord_b):
                        return DedupDecision(
                            action="DROP_TIER3_TITLE",
                            reason=f"Exact normalized paper title already committed ({title_hit['item_id']})",
                            work_cluster_id=title_hit.get("work_cluster_id") or cluster_id,
                            matched_item_id=title_hit["item_id"],
                        )

        # Tier 4: Modality-Partitioned Soft Clustering (strictly topic-scoped; NEVER drops across modalities!)
        if embedding is not None and embed_model_id and embedding.size > 0:
            vec = np.asarray(embedding, dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            if norm > 0:
                vec = vec / norm
            existing_vecs = self.store.load_vectors(embed_model_id, int(vec.shape[0]), topic_slug=scope)
            best_sim = -1.0
            best_match: tuple[str, str] | None = None
            for other_id, other_mod, other_vec in existing_vecs:
                if other_id == item_id or other_vec.shape != vec.shape:
                    continue
                sim = float(np.dot(vec, other_vec))
                if sim > best_sim:
                    best_sim = sim
                    best_match = (other_id, other_mod)

            if best_match and best_sim >= 0.78:
                other_id, other_mod = best_match
                with self.store.connect() as conn:
                    if scope is not None:
                        other_row = conn.execute(
                            "SELECT * FROM items WHERE topic_slug = ? AND item_id = ?", (scope, other_id)
                        ).fetchone()
                    else:
                        other_row = conn.execute("SELECT * FROM items WHERE item_id = ?", (other_id,)).fetchone()
                if other_row:
                    other_dict = dict(other_row)
                    other_cluster = other_dict.get("work_cluster_id") or cluster_id
                    if other_mod != modality:
                        # Cross-modal match (Paper <-> Repo <-> YouTube Talk): KEEP & LINK cluster!
                        cluster_id = other_cluster
                    else:
                        # Same-modality match: only link cluster unless near-identical AND passes veto
                        if best_sim >= 0.96 and not titles_have_distinct_identity(
                            title, other_dict["title"], canonical_id, other_dict["canonical_id"]
                        ):
                            return DedupDecision(
                                action="DROP_TIER4_DUP",
                                reason=f"Same-modality near-duplicate (cos={best_sim:.3f}) of {other_id}",
                                work_cluster_id=other_cluster,
                                matched_item_id=other_id,
                            )
                        cluster_id = other_cluster

        return DedupDecision(
            action="KEEP",
            reason="Novel candidate" if not supersedes_id else f"Revision superseding {supersedes_id}",
            work_cluster_id=cluster_id,
            supersedes_item_id=supersedes_id,
        )
