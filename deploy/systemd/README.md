# systemd units for the scheduled jobs (DEP-006)

Six oneshot services, each with a timer, all running `scripts/jobs.py <job> --once` from the
checkout. They are **user units** (`~/.config/systemd/user/`), installed by
`deploy/scrape-host/setup.sh` (which fills in the checkout path; the files assume
`%h/rotorforge`) or by hand:

```
mkdir -p ~/.config/systemd/user
for u in deploy/systemd/rotorforge-validation.* deploy/systemd/rotorforge-backup.*; do
  sed "s#%h/rotorforge#$PWD#g" "$u" > ~/.config/systemd/user/$(basename "$u")
done
systemctl --user daemon-reload
systemctl --user enable --now rotorforge-validation.timer rotorforge-backup.timer
loginctl enable-linger $USER        # run while logged out
systemctl --user list-timers 'rotorforge-*'
```

| Unit | Host | Schedule | Command | Depends on |
|---|---|---|---|---|
| `rotorforge-validation` | server box | nightly 02:00 (+ 5 min jitter, persistent) | `jobs.py validation --once` → `rotorforge_engine.catalog.jobs.nightly_validation(CATALOG_DIR, catalog_data/reports)` | built (CAT-021) |
| `rotorforge-backup` | server box | nightly 03:30 (persistent) | `jobs.py backup --once` → pg_dump or the SQLite file + rsync of `catalog_data/raw` into `BACKUP_DIR` | `pg_dump` from postgresql-client for Postgres |
| `rotorforge-discover` | scrape host | weekly, Sunday 22:30 (+ 30 min jitter), inside `SCRAPE_WINDOW` | `jobs.py discover --once` → `rotorforge_scrape.jobs.discover(source)` for every built adapter with seeds: sitemaps, `products.json`, index pages → the frontier | SCR-009/SCR-019 (built 2026-10-10); the register rows |
| `rotorforge-specs` | scrape host | nightly 00:30 (+ 30 min jitter), inside `SCRAPE_WINDOW` | `jobs.py specs --once` → `rotorforge_scrape.jobs.refresh_specs(source)`: due pages, PDFs and `.dat` files → captures → candidate files | SCR-019 (built 2026-10-10); exits 1 when a source was blocked |
| `rotorforge-listings` | scrape host | nightly 23:00 (+ 30 min jitter), inside `SCRAPE_WINDOW` | `jobs.py listings --once` → `rotorforge_scrape.jobs.refresh_listings(store=None, dry_run=False)` | SCR-030 (built 2026-10-10); Chrome, the UC profile and the gated-source credentials from `.env`; stores whose terms prohibit crawling are skipped (docs/SOURCES.md GAT-014) |
| `rotorforge-fx` | scrape host | daily 18:00 (persistent) | `jobs.py fx --once` → `rotorforge_scrape.jobs.refresh_fx(dry_run=False)` | SCR-027/030; one small request to the ECB |

Every service: `Type=oneshot`, `WorkingDirectory=` the checkout, the venv first on `PATH`
(so `/usr/bin/env python` is the checkout's interpreter), `EnvironmentFile=-<checkout>/.env`
(`-`: optional) for `DATABASE_URL`, `CATALOG_DIR`, `RAW_DIR`, `BACKUP_DIR` and the scrape
variables, `Nice=10`. Logs go to the journal:
`journalctl --user -u rotorforge-validation --since yesterday`.

Running the same units system-wide (a service account on the box) works as well: copy them to
`/etc/systemd/system/`, add `User=rotorforge` to each `[Service]` section and replace `%h` with
the account's home. `systemd-analyze verify deploy/systemd/*.service deploy/systemd/*.timer`
checks the files; `tests_deploy/test_jobs.py` runs it when systemd is present and falls back
to a key/value check.

The four acquisition jobs exit 1 when a source was blocked or errored, so the timer shows as
`failed` in `systemctl --user --failed` and the operator reads `python -m rotorforge_scrape.cli
status` (docs/ACQUISITION.md); a block is never retried by the timer. On a checkout where
`rotorforge_scrape.jobs` is missing they end with exit code 3 and a message: a timer that
silently succeeded while fetching nothing would hide the gap. A dry run of any acquisition job
(`python scripts/jobs.py specs --once --dry-run`) prints the plan as JSON and fetches nothing;
the deployment test runs all four with sockets blocked.
