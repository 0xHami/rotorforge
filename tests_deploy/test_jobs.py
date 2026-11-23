"""DEP-006: scripts/jobs.py (validation, listings, fx, backup) and the systemd units that schedule it."""
from __future__ import annotations

import configparser
import importlib.util
import json
import os
import re
import shutil
import socket
import sqlite3
import sys
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

from .conftest import ROOT, run

JOBS = ROOT / "scripts" / "jobs.py"
UNITS = ROOT / "deploy" / "systemd"
JOB_NAMES = ("validation", "discover", "specs", "listings", "fx", "backup")
sys.path.insert(0, str(ROOT / "tests" / "fixtures"))


def load_jobs_module() -> ModuleType:
    """scripts/jobs.py imported as a module (it is a script, not a package), for the in-process tests."""
    spec = importlib.util.spec_from_file_location("rotorforge_jobs_script", JOBS)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # dataclasses resolves the script's postponed annotations through sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def fixture_catalogue(tmp_path: Path) -> Path:
    """The synthetic fixture written as a catalogue directory under tmp (never into catalog_data/)."""
    from synthetic_catalogue import synthetic_catalogue

    d = tmp_path / "catalogue"
    synthetic_catalogue().save_dir(d)
    return d


# ----------------------------------------------------------------------------- validation
def test_validation_once_writes_a_dated_report_into_the_directory_given(tmp_path: Path, fixture_catalogue: Path) -> None:
    reports = tmp_path / "reports"
    cp = run([sys.executable, str(JOBS), "validation", "--once", "--catalogue", str(fixture_catalogue), "--reports", str(reports)], check=True)
    files = sorted(reports.glob("validation_*.json"))
    assert len(files) == 1 and files[0].name == f"validation_{date.today().isoformat()}.json"
    report = json.loads(files[0].read_text())
    assert report["components"] > 0 and report["components"] == report["sourced"] + len(report["unsourced"])
    assert set(report["validation"]) == {"errors", "warnings", "infos"}
    assert {"findings", "conflicts", "listings", "unpriced_components", "paid_sources", "licence_flags", "catalogue_hash"} <= set(report)
    assert str(files[0]) in cp.stdout and f"{report['components']} components" in cp.stdout


def test_validation_refuses_a_missing_catalogue_directory(tmp_path: Path) -> None:
    cp = run([sys.executable, str(JOBS), "validation", "--once", "--catalogue", str(tmp_path / "nowhere"), "--reports", str(tmp_path / "r")])
    assert cp.returncode == 1 and "no catalogue directory" in cp.stderr
    assert not (tmp_path / "r").exists()


def test_validation_default_catalogue_is_the_sourced_directory_from_the_environment(tmp_path: Path, fixture_catalogue: Path) -> None:
    env = {**os.environ, "CATALOG_DIR": str(fixture_catalogue)}
    cp = run([sys.executable, str(JOBS), "validation", "--once", "--reports", str(tmp_path / "r")], env=env, check=True)
    assert (tmp_path / "r" / f"validation_{date.today().isoformat()}.json").exists(), cp.stdout


# ----------------------------------------------------------------------------- backup
def _raw(tmp_path: Path) -> Path:
    raw = tmp_path / "raw"
    (raw / "example.host").mkdir(parents=True)
    (raw / "example.host" / "page.html").write_text("<html>captured</html>")
    return raw


def test_backup_dry_run_prints_the_commands_and_touches_nothing(tmp_path: Path) -> None:
    raw = _raw(tmp_path)
    db = tmp_path / "rotorforge.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    cp = run([sys.executable, str(JOBS), "backup", "--once", "--dry-run", "--target", str(tmp_path / "bk"), "--raw-dir", str(raw)], env=env, check=True)
    assert "dry run" in cp.stdout
    assert re.search(rf"dry-run: sqlite3 {re.escape(str(db))} '\.backup .*rotorforge_\d{{4}}-\d\d-\d\dT\d{{4}}\.sqlite3'", cp.stdout), cp.stdout
    assert re.search(r"dry-run: (rsync -a|cp -a) .*raw", cp.stdout), cp.stdout
    assert not (tmp_path / "bk").exists(), "a dry run must not create the target"


def test_backup_dry_run_for_postgres_uses_pg_dump_and_hides_the_password(tmp_path: Path) -> None:
    url = "postgresql+asyncpg://rotorforge:s3cret-pw@db:5432/rotorforge"
    cp = run([sys.executable, str(JOBS), "backup", "--once", "--dry-run", "--target", str(tmp_path / "bk"), "--raw-dir", str(tmp_path / "none"), "--database-url", url], check=True)
    assert "pg_dump" in cp.stdout and "--format=custom" in cp.stdout and ".dump" in cp.stdout
    assert "s3cret-pw" not in cp.stdout and "rotorforge:***@db:5432/rotorforge" in cp.stdout
    assert "postgresql://" in cp.stdout and "+asyncpg" not in cp.stdout.split("dry-run:", 1)[1], "pg_dump gets a libpq URL without the SQLAlchemy driver suffix"
    assert "no raw captures" in cp.stdout


def test_backup_once_copies_the_sqlite_database_and_the_raw_captures(tmp_path: Path) -> None:
    raw = _raw(tmp_path)
    db = tmp_path / "rotorforge.db"
    con = sqlite3.connect(db)
    con.execute("create table t (x integer)")
    con.execute("insert into t values (7)")
    con.commit()
    con.close()
    bk = tmp_path / "bk"
    cp = run([sys.executable, str(JOBS), "backup", "--once", "--target", str(bk), "--raw-dir", str(raw), "--database-url", f"sqlite+aiosqlite:///{db}"], check=True)
    dumps = list(bk.glob("rotorforge_*.sqlite3"))
    assert len(dumps) == 1, cp.stdout
    copy = sqlite3.connect(dumps[0])
    assert copy.execute("select x from t").fetchall() == [(7,)]
    copy.close()
    assert (bk / "raw" / "example.host" / "page.html").read_text() == "<html>captured</html>"
    assert "backup: done" in cp.stdout


def test_backup_prunes_the_oldest_dumps_beyond_keep(tmp_path: Path) -> None:
    db = tmp_path / "rotorforge.db"
    sqlite3.connect(db).close()
    bk = tmp_path / "bk"
    bk.mkdir()
    for day in ("01", "02", "03"):
        (bk / f"rotorforge_2020-01-{day}T0000.sqlite3").write_bytes(b"old")
    run([sys.executable, str(JOBS), "backup", "--once", "--target", str(bk), "--raw-dir", str(tmp_path / "none"), "--keep", "2", "--database-url", f"sqlite+aiosqlite:///{db}"], check=True)
    left = sorted(p.name for p in bk.glob("rotorforge_*.sqlite3"))
    assert len(left) == 2 and left[0] == "rotorforge_2020-01-03T0000.sqlite3" and left[1].startswith(f"rotorforge_{date.today().isoformat()}")


def test_backup_refuses_a_missing_sqlite_file_when_not_dry(tmp_path: Path) -> None:
    cp = run([sys.executable, str(JOBS), "backup", "--once", "--target", str(tmp_path / "bk"), "--raw-dir", str(tmp_path / "none"), "--database-url", f"sqlite+aiosqlite:///{tmp_path / 'absent.db'}"])
    assert cp.returncode == 1 and "no SQLite database" in cp.stderr


# ----------------------------------------------------------------------------- listings and fx
def test_listings_and_fx_exit_3_with_a_message_while_the_scrape_jobs_are_not_built(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    jobs = load_jobs_module()
    monkeypatch.setattr(jobs, "load_scrape_job", lambda name: None)
    assert jobs.main(["listings", "--once"]) == 3
    assert "rotorforge_scrape.jobs.refresh_listings" in capsys.readouterr().err
    assert jobs.main(["fx", "--once", "--dry-run"]) == 3
    assert "rotorforge_scrape.jobs.refresh_fx" in capsys.readouterr().err


def test_listings_and_fx_call_the_scrape_jobs_with_the_agreed_signatures(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """refresh_listings(store=None, dry_run=False) -> dict and refresh_fx(dry_run=False) -> dict, their result printed as JSON."""
    jobs = load_jobs_module()
    calls: list[tuple[str, dict]] = []

    def fake(name: str):
        def fn(**kw):
            calls.append((name, kw))
            return {"job": name, "planned": 3}

        return fn

    monkeypatch.setattr(jobs, "load_scrape_job", fake)
    assert jobs.main(["listings", "--once", "--dry-run"]) == 0
    assert jobs.main(["fx", "--once"]) == 0
    assert calls == [("refresh_listings", {"store": None, "dry_run": True}), ("refresh_fx", {"dry_run": False})]
    out = capsys.readouterr().out
    assert json.loads(out.split("}\n{", 1)[0] + "}")["job"] == "refresh_listings"


def test_a_failed_listings_or_fx_night_exits_1(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """DEP-009: a store's errors, hosts that sat the run out or the fx job's error make the run exit 1, so the timer shows as
    failed; a clean report exits 0."""
    jobs = load_jobs_module()
    reports = {
        "store_errors": {"stores": [{"store": "kde_store", "errors": ["NetworkError: no response"]}], "paused_hosts": {}},
        "paused": {"stores": [], "paused_hosts": {"www.kdedirect.com": "429 until 03:00"}},
        "fx_error": {"error": "the ECB file did not answer"},
        "clean": {"stores": [{"store": "kde_store", "errors": []}], "paused_hosts": {}},
    }
    for key, report in reports.items():
        monkeypatch.setattr(jobs, "load_scrape_job", lambda name, r=report: (lambda **kw: r))
        job = "fx" if key == "fx_error" else "listings"
        assert jobs.main([job, "--once"]) == (0 if key == "clean" else 1), key
    capsys.readouterr()


def test_discover_and_specs_run_every_built_source_with_the_agreed_signatures(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """discover(source=, dry_run=) and refresh_specs(source=, dry_run=) once per built adapter with seeds, or for --source; a block fails the run."""
    jobs = load_jobs_module()
    calls: list[tuple[str, dict]] = []

    def fake(name: str):
        def fn(**kw):
            calls.append((name, kw))
            return {"source": kw["source"], "blocked": 1 if kw["source"] == "apc" and name == "refresh_specs" else 0, "errors": []}

        return fn

    monkeypatch.setattr(jobs, "load_scrape_job", fake)
    assert jobs.main(["discover", "--once", "--dry-run"]) == 0
    names = [kw["source"] for n, kw in calls if n == "discover"]
    assert {"kde", "apc", "tmotor"} <= set(names) and all(kw["dry_run"] for _n, kw in calls) and "kde_store" not in names, "stores belong to the listings job"
    out = json.loads(capsys.readouterr().out)
    assert isinstance(out, list) and len(out) == len(names)
    assert jobs.main(["specs", "--once", "--source", "kde"]) == 0 and calls[-1] == ("refresh_specs", {"source": "kde", "dry_run": False})
    capsys.readouterr()
    assert jobs.main(["specs", "--once"]) == 1, "a blocked source makes the timer show as failed"
    capsys.readouterr()
    for report in ({"source": "kde", "errors": [], "no_browser": "NoBrowser: no browser session could be started", "left_due": 2},
                   {"source": "kde", "errors": [], "paused_hosts": {"www.kdedirect.com": "5 requests in a row got no response"}}):
        monkeypatch.setattr(jobs, "load_scrape_job", lambda name, r=report: (lambda **kw: r))
        assert jobs.main(["specs", "--once", "--source", "kde"]) == 1, "no browser, or a host that sat the run out, shows the timer as failed"
    capsys.readouterr()
    monkeypatch.setattr(jobs, "load_scrape_job", lambda name: None)
    assert jobs.main(["discover", "--once"]) == 3 and "rotorforge_scrape.jobs.discover" in capsys.readouterr().err


@pytest.mark.parametrize("job,func", [("discover", "discover"), ("specs", "refresh_specs"), ("listings", "refresh_listings"), ("fx", "refresh_fx")])
def test_scrape_jobs_run_once_in_dry_run_when_built(job: str, func: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """`jobs.py listings|fx --once --dry-run` through the real rotorforge_scrape.jobs, in-process with sockets blocked: a dry run plans and never fetches (SCR-033)."""
    mod = pytest.importorskip("rotorforge_scrape.jobs", reason="rotorforge_scrape.jobs not built yet (SCR-030); jobs.py exits 3 until it lands")
    if not callable(getattr(mod, func, None)):
        pytest.skip(f"rotorforge_scrape.jobs.{func} not built yet (SCR-030)")

    def blocked(*args, **kwargs):
        raise RuntimeError("network access is blocked in tests_deploy: a --dry-run job must not fetch")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    jobs = load_jobs_module()
    assert jobs.main([job, "--once", "--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert isinstance(out, list if job in ("discover", "specs") else dict)


# ----------------------------------------------------------------------------- systemd units
def test_systemd_units_exist_for_the_six_jobs_and_parse() -> None:
    for job in JOB_NAMES:
        service, timer = UNITS / f"rotorforge-{job}.service", UNITS / f"rotorforge-{job}.timer"
        assert service.exists() and timer.exists(), job
        s = configparser.ConfigParser(strict=False, interpolation=None)
        s.read_string(service.read_text())
        assert s["Service"]["Type"] == "oneshot"
        assert s["Service"]["ExecStart"].endswith(f"scripts/jobs.py {job} --once"), s["Service"]["ExecStart"]
        assert s["Service"]["WorkingDirectory"] == "%h/rotorforge" and "EnvironmentFile" in s["Service"]
        assert s["Service"]["Environment"].startswith("PYTHONUNBUFFERED") or ".venv/bin" in service.read_text()
        t = configparser.ConfigParser(strict=False, interpolation=None)
        t.read_string(timer.read_text())
        assert re.fullmatch(r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?\*-\*-\* \d\d:\d\d:\d\d", t["Timer"]["OnCalendar"]), t["Timer"]["OnCalendar"]
        assert t["Install"]["WantedBy"] == "timers.target"
        if job in ("discover", "specs", "listings"):
            hour = int(t["Timer"]["OnCalendar"].split()[-1][:2])
            assert hour >= 22 or hour < 6, f"{job} starts inside the 22-06 scrape window"
    validation = configparser.ConfigParser(strict=False, interpolation=None)
    validation.read_string((UNITS / "rotorforge-validation.timer").read_text())
    assert validation["Timer"]["OnCalendar"] == "*-*-* 02:00:00", "validation runs nightly at 02:00 (docs/SERVICE.md)"
    listings = configparser.ConfigParser(strict=False, interpolation=None)
    listings.read_string((UNITS / "rotorforge-listings.timer").read_text())
    hour = int(listings["Timer"]["OnCalendar"].split()[1][:2])
    assert hour >= 22 or hour < 6, "the listing refresh starts inside the 22-06 scrape window"


def test_systemd_units_verify() -> None:
    """`systemd-analyze verify` on every unit when systemd is present (it checks keys, sections, the executable and the timer's service); the parse test above is the fallback."""
    analyze = shutil.which("systemd-analyze")
    if analyze is None:
        pytest.skip("systemd-analyze is not installed; the key/value parse test covers the unit files")
    paths = [str(p) for p in sorted(UNITS.glob("rotorforge-*.service"))] + [str(p) for p in sorted(UNITS.glob("rotorforge-*.timer"))]
    cp = run([analyze, "verify", *paths], timeout=120)
    ours = [l for l in (cp.stdout + cp.stderr).splitlines() if "rotorforge-" in l]
    assert cp.returncode == 0 and not ours, "\n".join(ours) or cp.stderr
