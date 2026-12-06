"""DEP-003: the settings module and .env.example. The example is parsed for its names (no file is read at runtime: Settings.from_env() reads os.environ only)."""
from __future__ import annotations

import dataclasses
import re

import pytest

from rotorforge_api import Settings

from .conftest import ROOT

ENV_EXAMPLE = ROOT / ".env.example"

DEPLOYMENT_NAMES = ["DATABASE_URL", "CATALOG_DIR", "POLICY_PATH", "PROFILES_DIR", "DESIGNS_DIR", "MODELS_DIR", "API_KEY", "LLM_ENABLED",
                    "LLM_PROVIDER", "ROTORFORGE_LLM_MODEL", "ROTORFORGE_DESIGN_MODEL", "WEB_DIR", "VITE_DEV_URL", "MIGRATE_ON_START", "SEED_ON_START", "CORS_ORIGINS"]
SCRAPE_HOST_NAMES = ["RAW_DIR", "CHROME_BINARY", "UC_PROFILE_DIR", "SCRAPE_WINDOW", "FX_SOURCE"]


def env_example_names() -> list[str]:
    """The variable names in .env.example; fails when a line carries a value (the file is names only, docs/SERVICE.md)."""
    names: list[str] = []
    for n, raw in enumerate(ENV_EXAMPLE.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        assert sep == "=" and re.fullmatch(r"[A-Z][A-Z0-9_]*", name), f".env.example:{n}: not a NAME= line: {raw!r}"
        assert value == "", f".env.example:{n}: {name} carries a value; the example holds names only"
        names.append(name)
    return names


def test_env_example_lists_every_deployment_and_scrape_host_variable_with_a_comment() -> None:
    names = env_example_names()
    assert len(names) == len(set(names)), "a variable is listed twice"
    missing = [n for n in DEPLOYMENT_NAMES + SCRAPE_HOST_NAMES + ["ANTHROPIC_API_KEY", "BACKUP_DIR"] if n not in names]
    assert not missing, f"missing from .env.example: {missing}"
    lines = ENV_EXAMPLE.read_text().splitlines()
    for name in DEPLOYMENT_NAMES + SCRAPE_HOST_NAMES:
        i = next(k for k, l in enumerate(lines) if l.startswith(f"{name}="))
        # one comment each: the line above is a comment, or the variable shares a comment block with its neighbours (ports)
        above = next((lines[j] for j in range(i - 1, -1, -1) if not re.fullmatch(r"[A-Z][A-Z0-9_]*=", lines[j].strip())), "")
        assert above.startswith("#"), f"{name} has no comment above it"


def test_settings_load_from_the_example_environment_with_the_documented_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every name set to the empty string (as a freshly copied .env would) loads and keeps the defaults: empty means unset."""
    for name in env_example_names():
        monkeypatch.setenv(name, "")
    s = Settings.from_env()
    defaults = Settings()
    for f in dataclasses.fields(Settings):
        assert getattr(s, f.name) == getattr(defaults, f.name), f"{f.name} changed under an empty environment"
    # the defaults docs/SERVICE.md's table documents
    assert s.database_url == "sqlite+aiosqlite:///./rotorforge.db"
    assert s.catalog_dir == "catalog_data/sourced" and s.policy_path == "catalog_data/policy/default.json"
    assert not hasattr(s, "catalogue_source") and s.profiles_dir == "catalog_data/profiles" and s.designs_dir == "catalog_data/designs" and s.models_dir == "catalog_data/models"  # no fixture switch: the service serves sourced parts or nothing
    assert s.api_key is None and s.llm_enabled is False and s.anthropic_api_key is None and s.llm_provider is None
    assert s.web_dir == "rotorforge_web" and s.vite_dev_url is None
    assert s.migrate_on_start is True and s.seed_on_start is True
    assert s.cors_origins == ["http://localhost:5173", "http://127.0.0.1:5173"]
    assert s.path("catalog_data/sourced") == ROOT / "catalog_data" / "sourced", "relative paths resolve against the checkout"


def test_settings_take_values_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in env_example_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://rotorforge:pw@db:5432/rotorforge")
    monkeypatch.setenv("CATALOG_DIR", "/srv/catalogue")
    monkeypatch.setenv("API_KEY", "k1")
    monkeypatch.setenv("LLM_ENABLED", "true")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("VITE_DEV_URL", "http://localhost:5173")
    monkeypatch.setenv("MIGRATE_ON_START", "false")
    monkeypatch.setenv("SEED_ON_START", "0")
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example")
    s = Settings.from_env()
    assert s.database_url.startswith("postgresql+asyncpg://") and s.catalog_dir == "/srv/catalogue"
    assert s.path(s.catalog_dir).as_posix() == "/srv/catalogue", "absolute paths are kept"
    assert s.api_key == "k1" and s.llm_enabled is True and s.llm_provider == "fake" and s.vite_dev_url == "http://localhost:5173"
    assert s.migrate_on_start is False and s.seed_on_start is False
    assert s.cors_origins == ["https://a.example", "https://b.example"]
