"""Configuration models, path resolution, and secret-safe .env loading for ZRC Harvester v1.0."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


_ENV_ALIASES: dict[str, tuple[str, ...]] = {
    "NVIDIA_API_KEY": ("NVIDIA_API_KEY", "NVIDIA_NIM_API_KEY", "NIM_API_KEY", "NVAPI_KEY"),
    "OPENALEX_API_KEY": ("OPENALEX_API_KEY",),
    "GITHUB_TOKEN": ("GITHUB_TOKEN", "GH_TOKEN"),
    "YOUTUBE_API_KEY": ("YOUTUBE_API_KEY", "YT_API_KEY"),
    "HF_TOKEN": ("HF_TOKEN", "HUGGINGFACE_TOKEN"),
    "STACKEXCHANGE_KEY": ("STACKEXCHANGE_KEY", "SE_API_KEY"),
    "TAVILY_API_KEY": ("TAVILY_API_KEY",),
    "S2_API_KEY": ("S2_API_KEY", "SEMANTIC_SCHOLAR_API_KEY"),
}


class ProviderConfig(BaseModel):
    base_url: str = "https://integrate.api.nvidia.com/v1"
    api_key_env: str = "NVIDIA_API_KEY"
    max_rpm: int = Field(default=30, ge=1, le=40)
    max_concurrent: int = Field(default=3, ge=1, le=3)
    max_daily_nim_calls: int = Field(default=0, ge=0)  # 0 = Unlimited
    circuit_breaker_threshold: int = Field(default=3, ge=1)
    circuit_cooldown_seconds: int = Field(default=900, ge=30)


class ChatRoleConfig(BaseModel):
    model: str
    full_url: str = "https://integrate.api.nvidia.com/v1/chat/completions"
    fallback_model: str | None = None
    fallback_url: str | None = None
    reasoning_effort: Literal["high", "low", "none"] | None = "high"
    extra_body: dict[str, Any] = Field(
        default_factory=lambda: {"chat_template_kwargs": {"enable_thinking": True}}
    )
    temperature: float = 1.0
    top_p: float = 0.95
    max_input_tokens: int = 16000
    max_tokens: int = 16384
    max_batch_items: int = 12


class RerankerRoleConfig(BaseModel):
    model: str = "nvidia/nemotron-3.5-rerank-8b"
    full_url: str = "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking"
    fallback_model: str | None = "nvidia/nemotron-3.5-rerank-1b"
    fallback_url: str | None = "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-1b/reranking"
    schema_type: str = Field(default="nvidia_retrieval_rerank", alias="schema")
    truncate: str = "END"
    max_input_tokens: int = 4096
    max_batch_items: int = 32
    logit_center: float = -3.20
    logit_scale: float = 2.0
    relevance_floor: float = Field(default=0.55, ge=0.0, le=1.0)

    model_config = {"populate_by_name": True}


class EmbeddingRoleConfig(BaseModel):
    backend: Literal["nim", "local_fastembed"] = "nim"
    model: str = "nvidia/nemotron-3.5-embed-8b"
    full_url: str = "https://integrate.api.nvidia.com/v1/embeddings"
    fallback_model: str | None = "nvidia/nemotron-3.5-embed-1b"
    fallback_url: str | None = "https://integrate.api.nvidia.com/v1/embeddings"
    circuit_breaker_local_model: str = "BAAI/bge-small-en-v1.5"
    input_type: str = "passage"
    encoding_format: str = "float"
    truncate: str = "END"
    max_input_tokens: int = 4096
    max_batch_items: int = 32


class RolesConfig(BaseModel):
    planner_llm: ChatRoleConfig
    triage_llm: ChatRoleConfig
    reranker_model: RerankerRoleConfig
    embedding_model: EmbeddingRoleConfig


class ModelsConfig(BaseModel):
    provider: ProviderConfig = Field(default_factory=ProviderConfig)
    roles: RolesConfig


class SeedChannel(BaseModel):
    name: str
    channel_id: str


class CadenceConfig(BaseModel):
    social_github_youtube_rss_hours: int = 2
    academic_forward_hours: int = 6
    academic_daily_utc_hour: int = 2
    seminal_backfill_days: int = 7


class LimitsConfig(BaseModel):
    openalex_daily_budget_usd: float = 0.90
    max_binary_downloads_per_hour: int = 10
    max_arxiv_eprint_per_hour: int = 6
    max_yt_caption_fetches_per_hour: int = 8
    max_yt_caption_fetches_per_day: int = 40
    max_yt_search_calls_per_day: int = 60
    yt_sub_langs: str = "en"
    yt_sleep_subtitles_s: int = 5
    max_pdf_mb: int = 50
    max_tarball_mb: int = 100
    download_video_mp4: bool = False
    clone_repos_on_promote: bool = False
    min_free_disk_gb: float = 15.0
    max_harvest_disk_gb: float = 30.0
    unpromoted_binary_ttl_days: int = 14
    backfill_floor_date: str = "2018-01-01"
    drill_pages_per_cycle: int = 4
    dry_well_empty_pages: int = 5


class RankingWeightsConfig(BaseModel):
    relevance: float = 0.50
    recency: float = 0.30
    importance: float = 0.20
    recency_half_life_days: float = 90.0


class TopicConfig(BaseModel):
    slug: str
    prompt: str
    scope_exclusions: list[str] = Field(default_factory=list)
    seed_youtube_channels: list[SeedChannel] = Field(default_factory=list)
    seed_blog_feeds: list[str] = Field(default_factory=list)
    cadence: CadenceConfig = Field(default_factory=CadenceConfig)
    limits: LimitsConfig = Field(default_factory=LimitsConfig)
    ranking_weights: RankingWeightsConfig = Field(default_factory=RankingWeightsConfig)


class HarvesterPaths:
    """Resolved workspace paths for ZRC Harvester v1.0 (strictly isolated from main ZRC vault)."""

    def __init__(self, root: Path | None = None) -> None:
        if root is None:
            # Resolve worktree root containing `harvester/`
            cwd = Path.cwd().resolve()
            if (cwd / "models.yaml").exists() and cwd.name == "harvester":
                root = cwd.parent
            elif (cwd / "harvester" / "models.yaml").exists():
                root = cwd
            else:
                # Fallback to package parent layout: <root>/harvester/src/zrc_harvester/config.py
                pkg_root = Path(__file__).resolve().parents[3]
                root = pkg_root if (pkg_root / "harvester").exists() else cwd
        self.root = root.resolve()
        self.harvester_dir = self.root / "harvester"
        self.models_yaml = self.harvester_dir / "models.yaml"
        self.topics_dir = self.harvester_dir / "topics"
        self.state_dir = self.root / ".harvester"
        self.staging_dir = self.state_dir / "staging"
        self.locks_dir = self.state_dir / "locks"
        self.db_path = self.state_dir / "harvester_state.db"
        self.harvest_dir = self.root / "harvest"

    def ensure_dirs(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.locks_dir.mkdir(parents=True, exist_ok=True)
        self.harvest_dir.mkdir(parents=True, exist_ok=True)


def load_env_safely(paths: HarvesterPaths) -> None:
    """Load local .env files into process environment without ever logging or returning values."""
    for candidate in (paths.root / ".env", paths.harvester_dir / ".env"):
        if candidate.is_file():
            load_dotenv(dotenv_path=candidate, override=False)


def get_secret(primary_env: str) -> str | None:
    """Read an API key from process env using standard aliases; never logs secret values."""
    aliases = _ENV_ALIASES.get(primary_env, (primary_env,))
    for name in aliases:
        val = os.getenv(name)
        if val and val.strip():
            return val.strip()
    return None


def has_secret(primary_env: str) -> bool:
    """Return boolean presence only (safe for logs, doctor output, and Mission Control UI)."""
    return get_secret(primary_env) is not None


def load_models_config(paths: HarvesterPaths) -> ModelsConfig:
    data = yaml.safe_load(paths.models_yaml.read_text(encoding="utf-8"))
    return ModelsConfig.model_validate(data)


def load_topic_config(paths: HarvesterPaths, topic: str | Path) -> TopicConfig:
    p = Path(topic)
    if not p.is_file():
        candidate = paths.topics_dir / f"{topic}.yaml"
        if candidate.is_file():
            p = candidate
        else:
            raise FileNotFoundError(f"Topic config not found: {topic}")
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    return TopicConfig.model_validate(data)


def list_topics(paths: HarvesterPaths) -> list[TopicConfig]:
    out: list[TopicConfig] = []
    if not paths.topics_dir.exists():
        return out
    for p in sorted(paths.topics_dir.glob("*.yaml")):
        if p.name.endswith(".plan.yaml"):
            continue
        try:
            out.append(TopicConfig.model_validate(yaml.safe_load(p.read_text(encoding="utf-8"))))
        except Exception:
            continue
    return out
