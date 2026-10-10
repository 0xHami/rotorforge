#!/usr/bin/env bash
# Rotorforge nightly backup, by hand or from cron (docs/14_DEPLOYMENT.md DEP-006). The work is done by
# `scripts/jobs.py backup --once`: the Postgres dump (pg_dump custom format) or the SQLite file through the online
# backup API, plus an rsync of catalog_data/raw into BACKUP_DIR (default backups/ in the checkout), keeping the last
# 30 dumps. The systemd timer (deploy/systemd/rotorforge-backup.timer) calls jobs.py directly; this wrapper exists for
# cron lines and for restores drills.  Options go through:  deploy/backup.sh --dry-run   deploy/backup.sh --target /mnt/backup
#
# Restore: Postgres  pg_restore --clean --if-exists --dbname="$DATABASE_URL" backups/rotorforge_<stamp>.dump
#          SQLite    stop the api, copy backups/rotorforge_<stamp>.sqlite3 over the database file, start it
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi
PY="${PYTHON:-$REPO/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
exec "$PY" scripts/jobs.py backup --once "$@"
