"""Command line: `python -m rotorforge_db upgrade|downgrade|seed|current [--url URL]`.

The URL comes from `--url`, else `DATABASE_URL`, else `sqlite+aiosqlite:///./rotorforge.db`.
`seed` loads the profiles of catalog_data/profiles/ (the six reference aircraft and the 21 foundational types, DAT-016) and the default
policy table from catalog_data/policy/default.json as policy version history (DAT-017); both
are idempotent. This module is the command line, so it prints; the library modules do not.
"""
from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy.engine import make_url

from rotorforge_engine.policy import Policy

from .engine import database_url, make_engine, session_factory
from .migrate import current_revision, downgrade_url, upgrade_url
from .repo import DEFAULT_POLICY_NAME, PolicyRepo, ProfileRepo

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILES_DIR = REPO_ROOT / "catalog_data" / "profiles"
DEFAULT_POLICY_FILE = REPO_ROOT / "catalog_data" / "policy" / "default.json"


def redact(url: str) -> str:
    """The URL with its password hidden, for printing."""
    return make_url(url).render_as_string(hide_password=True)


async def seed(url: str, profiles_dir: Path, policy_file: Path | None) -> dict[str, int]:
    """Seed profiles (and the default policy when `policy_file` is given and not already stored at that version and hash). Returns counts."""
    engine = make_engine(url)
    counts = {"profiles": 0, "policies": 0}
    try:
        async with session_factory(engine)() as session:
            counts["profiles"] = len(await ProfileRepo(session).seed_from_dir(profiles_dir))
            if policy_file is not None and policy_file.exists():
                policy = Policy.load(policy_file)
                repo = PolicyRepo(session)
                latest = await repo.latest(DEFAULT_POLICY_NAME)
                if latest is None or latest.version != policy.version or PolicyRepo.load(latest).hash() != policy.hash():
                    await repo.save(policy, created_by="seed", name=DEFAULT_POLICY_NAME)
                    counts["policies"] = 1
            await session.commit()
    finally:
        await engine.dispose()
    return counts


async def current(url: str) -> str | None:
    """The database's current Alembic revision."""
    engine = make_engine(url)
    try:
        return await current_revision(engine)
    finally:
        await engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    """The argument parser (exposed for `--help` tests)."""
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--url", default=None, help="database URL (async driver); default: $DATABASE_URL or sqlite+aiosqlite:///./rotorforge.db")
    ap = argparse.ArgumentParser(prog="python -m rotorforge_db", description="Rotorforge database: Alembic migrations and seeds.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("upgrade", parents=[common], help="migrate up (default: head)")
    p.add_argument("--revision", default="head")
    p = sub.add_parser("downgrade", parents=[common], help="migrate down (default: base, drops every table)")
    p.add_argument("--revision", default="base")
    p = sub.add_parser("seed", parents=[common], help="seed the reference profiles and the default policy")
    p.add_argument("--profiles", default=str(DEFAULT_PROFILES_DIR), help="directory of profile JSON files")
    p.add_argument("--policy", default=str(DEFAULT_POLICY_FILE), help="policy JSON to store as version history")
    p.add_argument("--no-policy", action="store_true", help="seed profiles only")
    sub.add_parser("current", parents=[common], help="print the current revision")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the process exit code."""
    args = build_parser().parse_args(argv)
    url = database_url(args.url)
    if args.cmd == "upgrade":
        upgrade_url(url, args.revision)
        print(f"{redact(url)}: upgraded to {args.revision}")
    elif args.cmd == "downgrade":
        downgrade_url(url, args.revision)
        print(f"{redact(url)}: downgraded to {args.revision}")
    elif args.cmd == "seed":
        counts = asyncio.run(seed(url, Path(args.profiles), None if args.no_policy else Path(args.policy)))
        print(f"{redact(url)}: seeded {counts['profiles']} profiles, {counts['policies']} policy version(s)")
    elif args.cmd == "current":
        print(f"{redact(url)}: {asyncio.run(current(url)) or 'not migrated'}")
    return 0
