"""Settings from the environment (docs/14_DEPLOYMENT.md). No pydantic-settings dependency: a dataclass and os.environ."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return default if v is None or v == "" else v


def _flag(name: str, default: bool) -> bool:
    v = _env(name)
    return default if v is None else v.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    database_url: str = "sqlite+aiosqlite:///./rotorforge.db"
    catalog_dir: str = "catalog_data/sourced"
    catalogue_source: str = "auto"  # auto: the sourced directory when it has parts, else the synthetic fixture (with a banner); "fixture"; "dir"
    policy_path: str = "catalog_data/policy/default.json"
    profiles_dir: str = "catalog_data/profiles"
    api_key: str | None = None  # when set, every /api and /ws call needs X-API-Key (API-014)
    llm_enabled: bool = False
    anthropic_api_key: str | None = None
    web_dir: str = "rotorforge_web"
    vite_dev_url: str | None = None  # e.g. http://localhost:5173 while developing the pages
    migrate_on_start: bool = True
    seed_on_start: bool = True
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    repo_root: Path = REPO_ROOT

    @classmethod
    def from_env(cls) -> "Settings":
        s = cls()
        s.database_url = _env("DATABASE_URL", s.database_url) or s.database_url
        s.catalog_dir = _env("CATALOG_DIR", s.catalog_dir) or s.catalog_dir
        s.catalogue_source = _env("ROTORFORGE_CATALOGUE", s.catalogue_source) or s.catalogue_source
        s.policy_path = _env("POLICY_PATH", s.policy_path) or s.policy_path
        s.profiles_dir = _env("PROFILES_DIR", s.profiles_dir) or s.profiles_dir
        s.api_key = _env("API_KEY")
        s.llm_enabled = _flag("LLM_ENABLED", False)
        s.anthropic_api_key = _env("ANTHROPIC_API_KEY")
        s.web_dir = _env("WEB_DIR", s.web_dir) or s.web_dir
        s.vite_dev_url = _env("VITE_DEV_URL")
        s.migrate_on_start = _flag("MIGRATE_ON_START", True)
        s.seed_on_start = _flag("SEED_ON_START", True)
        origins = _env("CORS_ORIGINS")
        if origins:
            s.cors_origins = [o.strip() for o in origins.split(",") if o.strip()]
        return s

    def path(self, p: str | Path) -> Path:
        q = Path(p)
        return q if q.is_absolute() else self.repo_root / q
