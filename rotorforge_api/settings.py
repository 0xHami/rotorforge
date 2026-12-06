"""Settings from the environment (docs/SERVICE.md). No pydantic-settings dependency: a dataclass and os.environ."""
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
    catalog_dir: str = "catalog_data/sourced"  # the only catalogue the service serves: sourced parts, or nothing (the synthetic fixture lives in tests/ and never reaches a page)
    policy_path: str = "catalog_data/policy/default.json"
    profiles_dir: str = "catalog_data/profiles"
    designs_dir: str = "catalog_data/designs"  # the design library: verified designs and what the engine answers to each seeded profile
    models_dir: str = "catalog_data/models"  # manufacturer 3D models by component id with their licence (OUT-016)
    api_key: str | None = None  # when set, every /api and /ws call needs X-API-Key (API-014)
    llm_enabled: bool = False
    anthropic_api_key: str | None = None
    llm_provider: str | None = None  # anthropic | fake | off; None = anthropic when enabled with a key, else off (docs/SERVICE.md)
    llm_model: str | None = None  # ROTORFORGE_LLM_MODEL; the package default otherwise
    web_dir: str = "rotorforge_web"
    vite_dev_url: str | None = None  # e.g. http://localhost:5173 while developing the pages
    migrate_on_start: bool = True
    seed_on_start: bool = True
    cors_origins: list[str] = field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])
    repo_root: Path = REPO_ROOT

    @classmethod
    def from_env(cls) -> Settings:
        s = cls()
        s.database_url = _env("DATABASE_URL", s.database_url) or s.database_url
        s.catalog_dir = _env("CATALOG_DIR", s.catalog_dir) or s.catalog_dir
        s.policy_path = _env("POLICY_PATH", s.policy_path) or s.policy_path
        s.profiles_dir = _env("PROFILES_DIR", s.profiles_dir) or s.profiles_dir
        s.designs_dir = _env("DESIGNS_DIR", s.designs_dir) or s.designs_dir
        s.models_dir = _env("MODELS_DIR", s.models_dir) or s.models_dir
        s.api_key = _env("API_KEY")
        s.llm_enabled = _flag("LLM_ENABLED", False)
        s.anthropic_api_key = _env("ANTHROPIC_API_KEY")
        s.llm_provider = _env("LLM_PROVIDER")
        s.llm_model = _env("ROTORFORGE_LLM_MODEL")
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

    def llm_settings(self):
        """The Mode 3 settings: provider from these settings, prices/timeouts from the environment (rotorforge_llm.LLMSettings)."""
        from rotorforge_llm import LLMSettings

        base = LLMSettings.from_env()
        provider = (self.llm_provider or "").strip().lower() or ("anthropic" if (self.llm_enabled and self.anthropic_api_key) else "off")
        if provider == "anthropic" and not self.anthropic_api_key:
            provider = "off"
        base.provider = provider
        base.api_key = self.anthropic_api_key
        if self.llm_model:
            base.model = self.llm_model
        return base
