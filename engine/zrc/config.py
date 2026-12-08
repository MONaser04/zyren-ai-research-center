"""Project root discovery, multi-project workspace resolution, and budget.yaml models for ZRC v1.1."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

import yaml
from pydantic import BaseModel, Field


_PROJECT_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")


class ProjectNotFoundError(FileNotFoundError):
    """Raised when an unknown project slug is requested (reject-by-default isolation)."""


def validate_project_slug(slug: str) -> str:
    clean = str(slug or "").strip().lower()
    if not _PROJECT_SLUG_RE.fullmatch(clean):
        raise ValueError(
            f"Invalid project slug {slug!r}: must be 2-63 lowercase chars [a-z0-9-] starting with alphanumeric."
        )
    return clean


class ProjectConfig(BaseModel):
    slug: str
    title: str
    description: str = ""
    domain_pack: Optional[str] = None
    harvester_topic: Optional[str] = None
    created_at: str = ""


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


def is_multi_project_workspace(root: Path) -> bool:
    r = root.resolve()
    return (r / ".zrc" / "projects").is_dir() or (r / "vault" / "projects").is_dir()


def get_active_project(root: Path) -> Optional[str]:
    ptr = root.resolve() / ".zrc" / "active_project"
    if ptr.is_file():
        val = ptr.read_text(encoding="utf-8").strip()
        if val:
            return val
    return None


def set_active_project(root: Path, slug: str) -> str:
    clean = validate_project_slug(slug)
    r = root.resolve()
    proj_vault = r / "vault" / "projects" / clean
    proj_zrc = r / ".zrc" / "projects" / clean
    if not (proj_vault.is_dir() or proj_zrc.is_dir()):
        raise ProjectNotFoundError(
            f"Project '{clean}' does not exist under {r}. Create it first with `zrc project create {clean}`."
        )
    ptr = r / ".zrc" / "active_project"
    ptr.parent.mkdir(parents=True, exist_ok=True)
    ptr.write_text(clean + "\n", encoding="utf-8")
    return clean


def list_project_slugs(root: Path) -> list[str]:
    r = root.resolve()
    slugs: set[str] = set()
    for base in (r / "vault" / "projects", r / ".zrc" / "projects"):
        if base.is_dir():
            for child in base.iterdir():
                if child.is_dir() and _PROJECT_SLUG_RE.fullmatch(child.name):
                    slugs.add(child.name)
    return sorted(slugs)


class ZRCPaths:
    """
    Resolved canonical paths for a ZRC v1.1 workspace.

    - Shared immutable CAS blobs live at `<root>/.zrc/blobs/` across all projects.
    - In multi-project mode (when `.zrc/projects/` or `vault/projects/` exists, or `--project` / `ZRC_PROJECT` is set),
      each project has its own isolated SQLite FTS5 DB (`<root>/.zrc/projects/<slug>/zrc_index.db`)
      and isolated Git MemFS vault (`<root>/vault/projects/<slug>/`).
    - Unknown project slugs are hard-rejected (`ProjectNotFoundError`) unless `allow_create=True`.
    - Legacy single-project workspaces without `projects/` remain 100% backward-compatible.
    """

    def __init__(self, root: Path, project: Optional[str] = None, *, allow_create: bool = False):
        self.root = root.resolve()
        self.vault_root = self.root / "vault"
        self.domains = self.root / "domains"
        self.adapters = self.root / "adapters"
        self.zrc_dir = self.root / ".zrc"
        # Shared Content-Addressable Storage (CAS) & runtime across all projects
        self.blobs = self.zrc_dir / "blobs"
        self.runtime = self.zrc_dir / "runtime"
        self.zoom_cache = self.blobs / "zoom_cache"
        self.repos_dir = self.blobs / "repos"
        self.runs_blobs = self.blobs / "runs"
        self.keys_dir = self.zrc_dir / "keys"
        self.quarantine = self.zrc_dir / "quarantine"
        self.projects_zrc_dir = self.zrc_dir / "projects"
        self.projects_vault_dir = self.vault_root / "projects"
        self.active_project_file = self.zrc_dir / "active_project"
        self.budget_file = self.root / "budget.yaml"

        env_project = (os.environ.get("ZRC_PROJECT") or "").strip() or None
        explicit_project = (project or "").strip() or env_project
        multi_mode = is_multi_project_workspace(self.root) or bool(explicit_project)

        if multi_mode:
            resolved_slug = explicit_project or get_active_project(self.root)
            if not resolved_slug:
                existing = list_project_slugs(self.root)
                if len(existing) == 1:
                    resolved_slug = existing[0]
                else:
                    raise ProjectNotFoundError(
                        "No active project selected. Pass `--project <slug>` or run `zrc project use <slug>`."
                    )
            clean_slug = validate_project_slug(resolved_slug)
            proj_vault = self.projects_vault_dir / clean_slug
            proj_zrc = self.projects_zrc_dir / clean_slug
            if not allow_create and not (proj_vault.is_dir() or proj_zrc.is_dir()):
                raise ProjectNotFoundError(
                    f"Unknown ZRC project '{clean_slug}'. Available: {list_project_slugs(self.root)}. "
                    f"Run `zrc project create {clean_slug}` first (reject-by-default isolation)."
                )
            self.project_slug: Optional[str] = clean_slug
            self.vault = proj_vault
            self.project_zrc_dir = proj_zrc
            self.db_path = proj_zrc / "zrc_index.db"
            self.project_yaml = proj_vault / "project.yaml"
        else:
            # Legacy single-project layout (backward-compatible for existing tests/workspaces)
            self.project_slug = None
            self.vault = self.vault_root
            self.project_zrc_dir = self.zrc_dir
            self.db_path = self.zrc_dir / "zrc_index.db"
            self.project_yaml = self.vault_root / "project.yaml"

        self.sources_lock = self.vault / "sources.lock.json"
        self.drafts = self.vault / "drafts"
        self.ledger_runs = self.vault / "ledger" / "runs"
        self.hep_events = self.vault / "hep" / "events"
        self.anchor_spec = self.vault / "ANCHOR_SPEC.md"
        self.dead_ends = self.vault / "DEAD_ENDS.md"
        self.lessons = self.vault / "LESSONS.md"
        self.hypotheses_md = self.vault / "HYPOTHESES.md"

    def ensure_dirs(self) -> None:
        for d in (
            self.vault,
            self.domains,
            self.zrc_dir,
            self.project_zrc_dir,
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
