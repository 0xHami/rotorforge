"""Scheduled jobs for the Rotorforge box and the scrape host (docs/SERVICE.md, DEP-006).

    python scripts/jobs.py validation --once [--catalogue DIR] [--reports DIR]
    python scripts/jobs.py discover   --once [--source NAME] [--dry-run]
    python scripts/jobs.py specs      --once [--source NAME] [--dry-run]
    python scripts/jobs.py reparse    --once [--source NAME] [--dry-run]
    python scripts/jobs.py listings   --once [--dry-run]
    python scripts/jobs.py fx         --once [--dry-run]
    python scripts/jobs.py backup     --once [--dry-run] [--target DIR] [--raw-dir DIR] [--keep N]

Each job runs one pass and exits: the systemd timers in deploy/systemd/ are the schedule, there is no daemon mode,
and `--once` on the command line says so. `reparse` has no timer: it is run by hand after a parser fix and parses the
saved captures again without the network (SCR-042). Exit codes: 0 done; 1 the job failed or a source was blocked (the
message says why); 2 bad arguments; 3 the job's code is not in this checkout (`discover`, `specs`, `reparse`, `listings`
and `fx` call `rotorforge_scrape.jobs`, SCR-019/SCR-030). Configuration comes from the environment (`.env` through the
units' EnvironmentFile): DATABASE_URL, CATALOG_DIR, RAW_DIR, BACKUP_DIR and the scrape variables; command-line options
override it. `discover`, `specs` and `reparse` without `--source` run every built adapter that has seeds (manufacturers
and databases; stores are the `listings` job).

Assumptions: the working directory is the checkout (the units set it; relative paths are resolved against it);
`pg_dump` is on PATH when DATABASE_URL names Postgres (postgresql-client); `rsync` copies the raw captures when
present, `shutil.copytree` otherwise. The SQLite copy uses the online backup API, so the api may be running.
This is a command line, so it prints; the library modules it calls do not.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import os
import shlex
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    # `python scripts/jobs.py` puts scripts/ first on sys.path, not the checkout; the checkout's packages must win even
    # when the venv's editable install predates one of them (its finder maps only the packages present at install time).
    sys.path.insert(0, str(ROOT))
EXIT_OK, EXIT_FAILED, EXIT_NOT_BUILT = 0, 1, 3
JOBS = ("validation", "discover", "specs", "reparse", "listings", "fx", "backup")
SCRAPE_JOBS = {"listings": "refresh_listings", "fx": "refresh_fx"}
SOURCE_JOBS = {"discover": "discover", "specs": "refresh_specs", "reparse": "reparse"}
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./rotorforge.db"


def _env_path(name: str, default: str) -> Path:
    """`$name` as a path, else `default`; an empty variable counts as unset (same rule as rotorforge_api.settings)."""
    v = os.environ.get(name, "").strip()
    return Path(v or default)


# ----------------------------------------------------------------------------- validation (CAT-021)
def job_validation(catalogue: Path, reports: Path, policy: Path | None = None) -> int:
    """Run `nightly_validation` over `catalogue` and write `validation_<date>.json` into `reports`, with the policy in force
    (`policy`, default POLICY_PATH or catalog_data/policy/default.json, as the api reads it) audited beside the catalogue when the
    file exists.

    Refuses a catalogue directory that does not exist (a typo must not produce an empty report); an existing empty
    directory gives a truthful report with zero components.
    """
    from rotorforge_engine.catalog.jobs import nightly_validation
    from rotorforge_engine.policy import Policy

    if not catalogue.is_dir():
        print(f"validation: no catalogue directory at {catalogue} (CATALOG_DIR or --catalogue)", file=sys.stderr)
        return EXIT_FAILED
    pol_path = policy if policy is not None else _env_path("POLICY_PATH", "catalog_data/policy/default.json")
    report = nightly_validation(catalogue, reports, policy=Policy.load(pol_path) if pol_path.is_file() else None)
    v, ls = report["validation"], report["listings"]
    print(f"validation: {report['components']} components ({report['sourced']} sourced); "
          f"{v['errors']} errors, {v['warnings']} warnings, {v['infos']} infos; {len(report['conflicts'])} conflicts; "
          f"listings {ls['total']} ({ls['stale']} stale, {ls['old']} older than {ls['older_than_days']} d); "
          f"{len(report['unpriced_components'])} unpriced -> {report['report_path']}")
    return EXIT_OK


# ----------------------------------------------------------------------------- listings and fx (rotorforge_scrape.jobs, SCR-030)
def load_scrape_job(name: str) -> Callable[..., dict] | None:
    """`rotorforge_scrape.jobs.<name>` when this checkout has it, else None (the module belongs to another round).

    Raises ImportError when the module exists but cannot be imported (a missing dependency, a half-written
    neighbour): that is a broken checkout, not an unbuilt job, and the message must say which.
    """
    try:
        mod = importlib.import_module("rotorforge_scrape.jobs")
    except ModuleNotFoundError as e:
        if e.name in ("rotorforge_scrape", "rotorforge_scrape.jobs"):
            return None
        raise
    fn = getattr(mod, name, None)
    return fn if callable(fn) else None


def job_scrape(job: str, dry_run: bool) -> int:
    """Run `refresh_listings(store=None, dry_run=...)` or `refresh_fx(dry_run=...)` once and print its result as JSON.

    Exit 1 when the report holds an error: the job's own `error`, a store with `errors`, or hosts that sat the run out
    (`paused_hosts`), so the timer shows as failed and the report is read (DEP-009), as `job_sources` does."""
    name = SCRAPE_JOBS[job]
    try:
        fn = load_scrape_job(name)
    except ImportError as e:
        print(f"{job}: rotorforge_scrape.jobs exists but does not import ({e!r}); is the scrape extra installed (pip install -e '.[scrape]')?", file=sys.stderr)
        return EXIT_FAILED
    if fn is None:
        print(f"{job}: rotorforge_scrape.jobs.{name} is not in this checkout yet (docs/ACQUISITION.md SCR-030); nothing was run", file=sys.stderr)
        return EXIT_NOT_BUILT
    result = fn(store=None, dry_run=dry_run) if job == "listings" else fn(dry_run=dry_run)
    print(json.dumps(result, indent=1, default=str, sort_keys=True))
    bad = bool(result.get("error") or result.get("paused_hosts") or any(st.get("errors") for st in result.get("stores", [])))
    return EXIT_FAILED if bad else EXIT_OK


def built_sources() -> list[str]:
    """The adapters `discover` and `specs` run without `--source`: built, with seeds, manufacturers and databases."""
    from rotorforge_scrape.adapters import adapters

    return [a.name for a in adapters(status="built") if a.seeds and a.kind in ("manufacturer", "database")]


def job_sources(job: str, source: str | None, dry_run: bool) -> int:
    """Run `discover(source=..)`, `refresh_specs(source=..)` or `reparse(source=..)` once per source and print the results as a JSON list.

    Exit 1 when any source reports a block, an error (a URL not read, a request without a response, a parse failure), a host
    that sat the run out or no browser that could be started, so the timer shows as failed and the status report is read
    (docs/ACQUISITION.md); a block never retries by itself.
    """
    name = SOURCE_JOBS[job]
    try:
        fn = load_scrape_job(name)
    except ImportError as e:
        print(f"{job}: rotorforge_scrape.jobs exists but does not import ({e!r}); is the scrape extra installed (pip install -e '.[scrape]')?", file=sys.stderr)
        return EXIT_FAILED
    if fn is None:
        print(f"{job}: rotorforge_scrape.jobs.{name} is not in this checkout (docs/ACQUISITION.md SCR-019); nothing was run", file=sys.stderr)
        return EXIT_NOT_BUILT
    names = [source] if source else built_sources()
    results: list[dict] = []
    for n in names:
        try:
            results.append(fn(source=n, dry_run=dry_run))
        except Exception as e:
            results.append({"source": n, "error": f"{type(e).__name__}: {e}"})
    print(json.dumps(results, indent=1, default=str, sort_keys=True))
    bad = any(r.get("error") or r.get("errors") or r.get("blocked") or r.get("paused_hosts") or r.get("no_browser") for r in results)
    return EXIT_FAILED if bad else EXIT_OK


# ----------------------------------------------------------------------------- backup
@dataclass
class Step:
    """One backup action: the command as it is printed (passwords hidden), the callable that performs it, and the file it writes (dumps)."""

    shown: list[str]
    run: Callable[[], None]
    output: Path | None = None


def _split_url(database_url: str) -> tuple[str, str]:
    """(dialect, rest) of a SQLAlchemy URL: 'postgresql+asyncpg://u:p@h/db' -> ('postgresql', 'u:p@h/db')."""
    scheme, sep, rest = database_url.partition("://")
    if not sep:
        raise ValueError(f"not a database URL: {database_url!r}")
    return scheme.split("+", 1)[0].lower(), rest


def redact_url(database_url: str) -> str:
    """The URL with the password replaced by '***', for printing."""
    _dialect, rest = _split_url(database_url)
    if "@" in rest:
        creds, _, host = rest.rpartition("@")
        user, has_pw, _ = creds.partition(":")
        if has_pw:
            creds = f"{user}:***"
        rest = f"{creds}@{host}"
    scheme = database_url.split("://", 1)[0]
    return f"{scheme}://{rest}"


def _libpq_url(database_url: str) -> str:
    """The URL libpq understands: the SQLAlchemy driver suffix (+asyncpg) dropped."""
    scheme, _, rest = database_url.partition("://")
    return f"{scheme.split('+', 1)[0]}://{rest}"


def _pg_dump_step(database_url: str, dump: Path) -> Step:
    secret = _libpq_url(database_url)
    shown = ["pg_dump", "--format=custom", "--no-password", f"--file={dump}", f"--dbname={_libpq_url(redact_url(database_url))}"]

    def run() -> None:
        if shutil.which("pg_dump") is None:
            raise RuntimeError("pg_dump not found: install postgresql-client (the compose db publishes 127.0.0.1:${DB_PORT:-55432}), "
                               "or dump inside the container: docker compose --profile postgres exec -T db pg_dump -Fc -U rotorforge rotorforge > file")
        subprocess.run(["pg_dump", "--format=custom", "--no-password", f"--file={dump}", f"--dbname={secret}"], check=True)

    return Step(shown, run, dump)


def _sqlite_step(database_url: str, dump: Path) -> Step:
    _, rest = _split_url(database_url)
    # sqlite+aiosqlite:////data/x.db -> '/data/x.db'; sqlite+aiosqlite:///./x.db -> './x.db' (relative to the checkout)
    src = Path(rest[1:] if rest.startswith("/") else rest)
    shown = ["sqlite3", str(src), f".backup {dump}"]

    def run() -> None:
        if not src.is_file():
            raise RuntimeError(f"no SQLite database at {src}")
        con, out = sqlite3.connect(src), sqlite3.connect(dump)
        try:
            con.backup(out)
        finally:
            out.close()
            con.close()

    return Step(shown, run, dump)


def database_step(database_url: str, target: Path, stamp: str) -> Step:
    """The dump step for `database_url`: pg_dump custom format for Postgres, the online backup API for SQLite."""
    dialect, _ = _split_url(database_url)
    if dialect in ("postgresql", "postgres"):
        return _pg_dump_step(database_url, target / f"rotorforge_{stamp}.dump")
    if dialect == "sqlite":
        return _sqlite_step(database_url, target / f"rotorforge_{stamp}.sqlite3")
    raise ValueError(f"backup: no dump method for the {dialect!r} dialect in {redact_url(database_url)}")


def raw_step(raw_dir: Path, target_raw: Path) -> Step:
    """Copy the verbatim captures: rsync -a when rsync is installed, shutil.copytree otherwise (shown as cp -a)."""
    if shutil.which("rsync"):
        argv = ["rsync", "-a", f"{raw_dir}/", f"{target_raw}/"]
        return Step(argv, lambda: subprocess.run(argv, check=True))
    argv = ["cp", "-a", f"{raw_dir}/.", str(target_raw)]
    return Step(argv, lambda: shutil.copytree(raw_dir, target_raw, dirs_exist_ok=True))


def prune_steps(target: Path, keep: int, pending: Path) -> list[Step]:
    """Remove the oldest dumps so that `keep` remain once `pending` (the dump this run writes) is counted; 0 keeps all.

    Names carry the timestamp, so sorting by name is chronological.
    """
    if keep <= 0:
        return []
    dumps = sorted({p for p in target.glob("rotorforge_*") if p.suffix in (".dump", ".sqlite3") and p.is_file()} | {pending})
    return [Step(["rm", str(p)], lambda p=p: p.unlink()) for p in dumps[:-keep] if p != pending] if len(dumps) > keep else []


def job_backup(database_url: str, raw_dir: Path, target: Path, dry_run: bool, keep: int, now: dt.datetime | None = None) -> int:
    """Dump the database and copy `raw_dir` into `target`; `dry_run` prints the commands and touches nothing."""
    now = now or dt.datetime.now()
    stamp = now.strftime("%Y-%m-%dT%H%M")
    try:
        dump = database_step(database_url, target, stamp)
    except ValueError as e:
        print(f"backup: {e}", file=sys.stderr)
        return EXIT_FAILED
    steps = [dump]
    if raw_dir.is_dir():
        steps.append(raw_step(raw_dir, target / "raw"))
    else:
        print(f"backup: no raw captures at {raw_dir}; only the database is backed up")
    assert dump.output is not None
    steps += prune_steps(target, keep, dump.output)
    print(f"backup: database {redact_url(database_url)} -> {target} ({'dry run' if dry_run else 'running'})")
    if dry_run:
        for s in steps:
            print(f"dry-run: {shlex.join(s.shown)}")
        return EXIT_OK
    target.mkdir(parents=True, exist_ok=True)
    (target / "raw").mkdir(exist_ok=True) if raw_dir.is_dir() else None
    for s in steps:
        print(f"+ {shlex.join(s.shown)}")
        try:
            s.run()
        except (RuntimeError, OSError, subprocess.CalledProcessError, sqlite3.Error) as e:
            print(f"backup: failed: {e}", file=sys.stderr)
            return EXIT_FAILED
    print(f"backup: done at {now.isoformat(timespec='seconds')}")
    return EXIT_OK


# ----------------------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    """The argument parser (exposed for tests)."""
    ap = argparse.ArgumentParser(prog="python scripts/jobs.py", description="Rotorforge scheduled jobs: one pass each, run by the systemd timers in deploy/systemd/.")
    sub = ap.add_subparsers(dest="job", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--once", action="store_true", help="run one pass and exit (the only mode; stated for the unit files' readability)")
    p = sub.add_parser("validation", parents=[common], help="nightly catalogue validation report (CAT-021)")
    p.add_argument("--catalogue", default=None, help="sourced catalogue directory (default: $CATALOG_DIR or catalog_data/sourced)")
    p.add_argument("--reports", default="catalog_data/reports", help="where validation_<date>.json is written")
    for job in SOURCE_JOBS:
        p = sub.add_parser(job, parents=[common], help=f"rotorforge_scrape.jobs.{SOURCE_JOBS[job]} once per built source (or --source)")
        p.add_argument("--source", default=None, help="one adapter name (default: every built adapter with seeds)")
        p.add_argument("--dry-run", action="store_true", help="plan only, write nothing" if job == "reparse" else "plan only, no fetches")
    for job in SCRAPE_JOBS:
        p = sub.add_parser(job, parents=[common], help=f"rotorforge_scrape.jobs.{SCRAPE_JOBS[job]} once")
        p.add_argument("--dry-run", action="store_true", help="plan only, no fetches")
    p = sub.add_parser("backup", parents=[common], help="database dump + copy of the raw captures")
    p.add_argument("--dry-run", action="store_true", help="print the commands, run nothing")
    p.add_argument("--target", default=None, help="backup directory (default: $BACKUP_DIR or backups/)")
    p.add_argument("--raw-dir", default=None, help="raw captures to copy (default: $RAW_DIR or catalog_data/raw)")
    p.add_argument("--keep", type=int, default=30, help="dumps to keep in the target directory, oldest removed first (0 = keep all; default 30)")
    p.add_argument("--database-url", default=None, help="override $DATABASE_URL")
    return ap


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point; returns the exit code."""
    a = build_parser().parse_args(argv)
    if a.job == "validation":
        return job_validation(Path(a.catalogue) if a.catalogue else _env_path("CATALOG_DIR", "catalog_data/sourced"), Path(a.reports))
    if a.job in SOURCE_JOBS:
        return job_sources(a.job, a.source, a.dry_run)
    if a.job in SCRAPE_JOBS:
        return job_scrape(a.job, a.dry_run)
    url = a.database_url or os.environ.get("DATABASE_URL", "").strip() or DEFAULT_DATABASE_URL
    return job_backup(url, Path(a.raw_dir) if a.raw_dir else _env_path("RAW_DIR", "catalog_data/raw"),
                      Path(a.target) if a.target else _env_path("BACKUP_DIR", "backups"), a.dry_run, a.keep)


if __name__ == "__main__":
    sys.exit(main())
