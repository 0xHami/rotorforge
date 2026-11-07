# The scrape host (DEP-008)

The acquisition layer (`rotorforge_scrape`, docs/ACQUISITION.md) runs on a KRC machine, not on the server:
it needs a real Chrome with the owner's membership logins, network access to manufacturer and
store sites, and a night window. This folder sets that machine up. The runbook for what to do
on a block is docs/ACQUISITION.md; the gated sources (memberships, keys, permissions) are docs/SOURCES.md.

```
git clone <repo> ~/rotorforge && cd ~/rotorforge
make install                                  # .venv with everything (setuptools included: undetected-chromedriver needs it)
cp .env.example .env                          # fill in the gated-source credentials and the scrape variables below
deploy/scrape-host/setup.sh                   # profile dir, Chrome check, the four timers, the status command
python -m rotorforge_scrape.cli browser       # one headed run: log in to the membership sources, press Enter
python -m rotorforge_scrape.cli status        # before and after every night
```

`setup.sh` is idempotent (run it after every pull); `--dry-run` shows what it would do,
`--no-enable` installs the unit files without touching systemd, `--jobs all` adds the server
box's validation and backup timers, `--help` lists the options.

## Chrome

Install Google Chrome (`google-chrome-stable` from Google's apt repository) or Chromium from
the distribution. undetected-chromedriver downloads the matching chromedriver by itself on first
use (network, once per Chrome version; the version is read from `CHROME_BINARY --version`).

**Snap Chromium** (`/snap/bin/chromium` on Ubuntu) is not found by undetected-chromedriver's
auto-detection: set `CHROME_BINARY=/snap/bin/chromium` in `.env`. `setup.sh` prints the line
when it sees the snap. The snap cannot read hidden directories in your home, so put the profile
under `~/snap/chromium/common/` (for example `UC_PROFILE_DIR=~/snap/chromium/common/rotorforge-profile`).
This is how the browser path was proven on the dev machine on 2026-10-10 (Chromium 154,
docs/ACQUISITION.md). Any other non-standard install path goes in `CHROME_BINARY` too.

## `UC_PROFILE_DIR`: the persistent profile and the first headed run

The browser profile (cookies, logins) lives in `UC_PROFILE_DIR` (default
`~/.rotorforge/chrome-profile`, mode 700; `setup.sh` creates it empty). The logins get into it
once, by hand, in a **headed** run on the machine's screen (or over `ssh -X` / a VNC session):

1. `python -m rotorforge_scrape.cli browser --url https://www.ecalc.ch/` opens Chrome on the
   profile (undetected-chromedriver, headed) and waits.
2. Log in to each membership source listed by `python -m rotorforge_scrape.gated status`
   (eCalc's xcopterCalc membership, store accounts if ever needed).
   Tick "stay logged in" where offered. Press Enter in the terminal; the browser closes.
3. The night runs are headless on the same profile and reuse the sessions. When a login expires
   the status report shows the source as blocked with a screenshot; repeat the headed run.

Never copy the profile to another machine or into the repository: it holds the owner's
sessions. Back it up with the machine's own backup, not with `jobs.py backup`.

## The night window and the timers

Acquisition runs only inside `SCRAPE_WINDOW` (default `22-06`, local time; docs/ACQUISITION.md),
one request at a time per host, with the per-host daily budgets. The timers only start the
jobs; the jobs check the budgets and the frontier decides what is due.

| Timer | When | Job | Status |
|---|---|---|---|
| `rotorforge-discover.timer` | weekly, Sunday 22:30 (+ up to 30 min jitter) | `scripts/jobs.py discover --once` → `rotorforge_scrape.jobs.discover` for every built adapter with seeds (sitemaps weekly, index pages monthly by the frontier's cadence) | built (SCR-009/SCR-019) |
| `rotorforge-listings.timer` | nightly 23:00 (+ up to 30 min jitter) | `scripts/jobs.py listings --once` → `rotorforge_scrape.jobs.refresh_listings` | built (SCR-030); stores whose terms prohibit scraping are reported as skipped, never fetched (docs/SOURCES.md GAT-014) |
| `rotorforge-specs.timer` | nightly 00:30 (+ up to 30 min jitter) | `scripts/jobs.py specs --once` → `rotorforge_scrape.jobs.refresh_specs`: due product pages, datasheet PDFs and `.dat` files → verbatim captures → candidate files | built (SCR-019); a blocked source makes the unit fail so it is read |
| `rotorforge-fx.timer` | daily 18:00 | `scripts/jobs.py fx --once` → `rotorforge_scrape.jobs.refresh_fx` (ECB daily file) | built (SCR-027/030) |
| `rotorforge-validation.timer` | nightly 02:00 | catalogue validation (CAT-021) | runs; belongs on the server box (`--jobs all` here) |
| `rotorforge-backup.timer` | nightly 03:30 | database dump + raw rsync | runs; belongs on the server box |

User timers run only while the user is logged in unless lingering is enabled:
`loginctl enable-linger $USER` (setup.sh reminds you). Check with
`systemctl --user list-timers 'rotorforge-*'` and
`journalctl --user -u rotorforge-specs -u rotorforge-listings --since yesterday`.

On a block (a unit `failed`, `status` showing a blocked URL or host): read the reason or the
screenshot in `catalog_data/raw/<host>/`, decide API / paid / permission / wait, record the
decision on the register row and in docs/SOURCES.md, and clear the frontier record by hand;
never retry blindly (docs/ACQUISITION.md).

## Getting the results to the server

Everything the scrape host produces is files under `catalog_data/`:

- `catalog_data/raw/<host>/…` verbatim captures with `index.jsonl` (SCR-007), never committed;
- `catalog_data/frontier/*.jsonl` the URL frontier per source (SCR-008);
- `catalog_data/candidates/<source>_<timestamp>.json` parsed candidates (SCR-019);
- `catalog_data/listings/listings_latest.jsonl` and its history, unmatched, unpriced and gone
  files (SCR-029) for `python -m rotorforge_engine.catalog.ingest.cli listings`;
- `catalog_data/fx/ecb_<date>.json` the day's rates.

Two ways to move them, pick one per site:

1. **Shared `catalog_data/`**: rsync the directories to the server's checkout after each night,
   then promote there (`python -m rotorforge_engine.catalog.ingest.cli promote --candidates
   catalog_data/candidates --out catalog_data/sourced` or the admin page):
   ```
   rsync -a --relative catalog_data/./raw catalog_data/./frontier catalog_data/./candidates catalog_data/./listings catalog_data/./fx server:rotorforge/
   ```
2. **Push through the api**: `POST /api/ingest/candidates` with the candidate JSON (API-011;
   `X-API-Key` when the server has `API_KEY` set); held records show on the admin ingest page
   with their reasons, promote from there. Raw captures and listings still go by rsync (the api
   does not take them).

## Variables (`.env`, names in `.env.example`; read by `rotorforge_scrape.settings`)

| Var | Meaning | Default |
|---|---|---|
| `RAW_DIR` | where fetched pages are saved verbatim | `catalog_data/raw` |
| `FRONTIER_DIR`, `LISTINGS_DIR`, `FX_DIR`, `CANDIDATES_DIR`, `STATUS_DIR` | the frontier files, the listing files, the rates, the candidate files, the reports and paid-call ledger | `catalog_data/frontier`, `…/listings`, `…/fx`, `…/candidates`, `…/reports` |
| `CATALOG_DIR` | the sourced catalogue listings are matched against | `catalog_data/sourced` |
| `DATABASE_URL` | when set, parts in saved builds are the hot set refreshed daily | unset (weekly for everything) |
| `CHROME_BINARY` | the Chrome/Chromium undetected-chromedriver drives | auto-detect (set for snap Chromium) |
| `UC_PROFILE_DIR` | persistent browser profile with the logins | `~/.rotorforge/chrome-profile` (snap: under `~/snap/chromium/common/`) |
| `UC_HEADLESS` | headless night runs | `true` |
| `SCRAPE_WINDOW` | hours of day acquisition may run, start-end local | `22-06` |
| `SCRAPE_CONTACT` | the e-mail in the user agent `Rotorforge/<version> (+contact)` | the owner's |
| `SCRAPE_BUDGET_MANUFACTURER` / `_STORE` / `_DATABASE` | daily page budgets per host class | 500 / 300 / 200 |
| `FX_SOURCE` | daily exchange-rate source | `ecb` (the only one wired) |
| `ACCESS_REGISTER` | the access and cost register | `catalog_data/access_register.json` |
| gated-source credentials | docs/SOURCES.md (`ECALC_USER`, `KEEPA_API_KEY`, …) | unset = gate closed |

## Smoke test

`tests_deploy/test_scrape_host.py`: `bash -n setup.sh`, a `--dry-run` and a `--no-enable`
install into a temporary `XDG_CONFIG_HOME`, `python -m rotorforge_scrape.cli status` and
`python -m rotorforge_scrape.gated status` on this checkout, and this README's coverage. The
three live acquisition tests (`pytest tests_scrape --live`) are the browser and fetcher smoke
on a KRC machine.
