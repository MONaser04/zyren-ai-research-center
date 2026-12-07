"""Project root discovery, configuration, and budget.yaml models for ZRC v1.0."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


class RunnerBudget(BaseModel):
    max_usd_per_run: float = Field(default=15.0, gt=0)
    max_tokens_per_step: int = Field(default=64000, gt=0)
    max_wall_minutes: int = Field(default=240, gt=0)
    max_consecutive_build_fails: int = Field(default=3, ge=1)
    max_no_improve_evals: int = Field(default=10, ge=1)
    failure_log_max_bytes: int = Field(default=4096, ge=256)


class RoutingConfig(BaseModel):
    syntax_repair_model: str = "fast-tier"
    hypothesis_model: str = "frontier-tier"
    blind_critic_model: str = "cross-family-tier"


class StorageConfig(BaseModel):
    zoom_lru_cache_mb: int = Field(default=500, ge=10)
    zoom_max_dimension_px: int = Field(default=1024, ge=128)
    zoom_webp_quality: int = Field(default=82, ge=10, le=100)
    lessons_max_active_rules: int = Field(default=30, ge=1)
    lessons_max_tokens: int = Field(default=1500, ge=100)


class BudgetConfig(BaseModel):
    runner: RunnerBudget = Field(default_factory=RunnerBudget)
    routing: RoutingConfig = Field(default_factory=RoutingConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)


class ZRCPaths:
    """Resolved canonical paths for a ZRC v1.0 workspace."""

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.vault = self.root / "vault"
        self.domains = self.root / "domains"
        self.adapters = self.root / "adapters"
        self.zrc_dir = self.root / ".zrc"
        self.blobs = self.zrc_dir / "blobs"
        self.runtime = self.zrc_dir / "runtime"
        self.zoom_cache = self.blobs / "zoom_cache"
        self.repos_dir = self.blobs / "repos"
        self.runs_blobs = self.blobs / "runs"
        self.keys_dir = self.zrc_dir / "keys"
        self.quarantine = self.zrc_dir / "quarantine"
        self.db_path = self.zrc_dir / "zrc_index.db"
        self.sources_lock = self.vault / "sources.lock.json"
        self.drafts = self.vault / "drafts"
        self.ledger_runs = self.vault / "ledger" / "runs"
        self.hep_events = self.vault / "hep" / "events"
        self.anchor_spec = self.vault / "ANCHOR_SPEC.md"
        self.dead_ends = self.vault / "DEAD_ENDS.md"
        self.lessons = self.vault / "LESSONS.md"
        self.hypotheses_md = self.vault / "HYPOTHESES.md"
        self.budget_file = self.root / "budget.yaml"

    def ensure_dirs(self) -> None:
        for d in (
            self.vault,
            self.domains,
            self.zrc_dir,
            self.blobs,
            self.runtime,
            self.zoom_cache,
            self.repos_dir,
            self.runs_blobs,
            self.ledger_runs,
            self.hep_events,
        ):
            d.mkdir(parents=True, exist_ok=True)


def find_project_root(start: Optional[Path] = None) -> Path:
    """Locate the ZRC project root by walking upward from start or ZRC_ROOT."""
    env_root = os.environ.get("ZRC_ROOT")
    if env_root:
        return Path(env_root).resolve()

    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / "budget.yaml").exists() or (candidate / "AGENTS.md").exists():
            return candidate
    return cur


def load_budget(paths: ZRCPaths) -> BudgetConfig:
    if not paths.budget_file.exists():
        return BudgetConfig()
    data = yaml.safe_load(paths.budget_file.read_text(encoding="utf-8")) or {}
    return BudgetConfig.model_validate(data)
