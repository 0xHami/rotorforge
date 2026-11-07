#!/usr/bin/env bash
# Rotorforge scrape-host setup (docs/SERVICE.md DEP-008; runbook docs/ACQUISITION.md). Idempotent: run it again
# after every `git pull`; it only creates what is missing and rewrites the unit files from deploy/systemd.
#
#   deploy/scrape-host/setup.sh [--repo DIR] [--profile-dir DIR] [--jobs "discover specs listings fx" | all] [--no-enable] [--dry-run]
#
# 1. creates UC_PROFILE_DIR, the persistent Chrome profile undetected-chromedriver drives (the membership logins are
#    put into it by the first *headed* run, see README.md; this script never logs in anywhere);
# 2. finds Chrome/Chromium and says when CHROME_BINARY has to be set (snap Chromium);
# 3. installs the systemd *user* units and timers for the chosen jobs from deploy/systemd with the checkout path
#    filled in, then `daemon-reload` + `enable --now` (skipped with --no-enable or without systemctl);
# 4. prints the status command to run before and after each night.
# Defaults: --repo is the checkout this script lives in; --profile-dir is UC_PROFILE_DIR from .env or
# ~/.rotorforge/chrome-profile (snap Chromium: put it under ~/snap/chromium/common/); --jobs is
# "discover specs listings fx" (the scrape host's four timers; `all` adds validation and backup, which belong on the
# server box). --dry-run prints every action instead of doing it.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE_DIR=""
JOBS="discover specs listings fx"
ENABLE=1
DRY=0

while [ $# -gt 0 ]; do
  case "$1" in
    --repo) REPO="$(cd "$2" && pwd)"; shift 2 ;;
    --profile-dir) PROFILE_DIR="$2"; shift 2 ;;
    --jobs) JOBS="$2"; shift 2 ;;
    --no-enable) ENABLE=0; shift ;;
    --dry-run) DRY=1; shift ;;
    -h|--help) sed -n '2,17p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "unknown argument: $1 (try --help)" >&2; exit 2 ;;
  esac
done
[ "$JOBS" = "all" ] && JOBS="validation discover specs listings fx backup"

run() {  # run or print a command
  if [ "$DRY" = 1 ]; then echo "would: $*"; else "$@"; fi
}

# --- .env: UC_PROFILE_DIR and CHROME_BINARY when set there (names only in .env.example) --------------------------
ENV_FILE="$REPO/.env"
env_value() {  # env_value NAME -> the value from .env (last assignment wins), empty when absent
  [ -f "$ENV_FILE" ] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- | sed -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}
[ -n "$PROFILE_DIR" ] || PROFILE_DIR="$(env_value UC_PROFILE_DIR)"
[ -n "$PROFILE_DIR" ] || PROFILE_DIR="$HOME/.rotorforge/chrome-profile"
PROFILE_DIR="${PROFILE_DIR/#\~/$HOME}"
CHROME_BINARY="${CHROME_BINARY:-$(env_value CHROME_BINARY)}"

echo "Rotorforge scrape host setup"
echo "  checkout:     $REPO"
echo "  profile dir:  $PROFILE_DIR"
echo "  jobs:         $JOBS"
[ -f "$ENV_FILE" ] || echo "  note: no $ENV_FILE yet; copy .env.example and fill in the gated-source credentials (docs/SOURCES.md)"

# --- 1. the UC profile directory -----------------------------------------------------------------------------------
if [ -d "$PROFILE_DIR" ]; then
  echo "  profile dir exists (logins persist there; nothing changed)"
else
  run mkdir -p "$PROFILE_DIR"
  run chmod 700 "$PROFILE_DIR"
  echo "  profile dir $([ "$DRY" = 1 ] && echo "would be ")created; log in once with a headed run (README.md 'UC_PROFILE_DIR') before the first night"
fi

# --- 2. Chrome / Chromium ------------------------------------------------------------------------------------------
if [ -n "$CHROME_BINARY" ]; then
  if [ -x "$CHROME_BINARY" ]; then echo "  chrome:       $CHROME_BINARY (CHROME_BINARY)"; else echo "  chrome:       CHROME_BINARY=$CHROME_BINARY is not executable" >&2; fi
else
  FOUND=""
  for c in google-chrome google-chrome-stable chromium chromium-browser; do
    if command -v "$c" >/dev/null 2>&1; then FOUND="$(command -v "$c")"; break; fi
  done
  if [ -z "$FOUND" ]; then
    echo "  chrome:       none found; install Google Chrome or Chromium (README.md 'Chrome')" >&2
  elif [ "${FOUND#/snap/}" != "$FOUND" ] || [ "$(readlink -f "$FOUND" 2>/dev/null)" = "/usr/bin/snap" ]; then
    echo "  chrome:       $FOUND is the snap Chromium; set CHROME_BINARY=$FOUND in $ENV_FILE so undetected-chromedriver finds it"
  else
    echo "  chrome:       $FOUND"
  fi
fi

# --- 3. systemd user units and timers --------------------------------------------------------------------------------
UNIT_SRC="$REPO/deploy/systemd"
UNIT_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
run mkdir -p "$UNIT_DIR"
for job in $JOBS; do
  for ext in service timer; do
    src="$UNIT_SRC/rotorforge-$job.$ext"
    [ -f "$src" ] || { echo "  no unit file $src" >&2; exit 1; }
    dst="$UNIT_DIR/rotorforge-$job.$ext"
    if [ "$DRY" = 1 ]; then
      echo "would: install $src -> $dst (checkout path $REPO)"
    else
      sed "s#%h/rotorforge#$REPO#g" "$src" > "$dst"
      echo "  installed $dst"
    fi
  done
done
if [ "$ENABLE" = 1 ] && command -v systemctl >/dev/null 2>&1; then
  run systemctl --user daemon-reload
  for job in $JOBS; do run systemctl --user enable --now "rotorforge-$job.timer"; done
  if command -v loginctl >/dev/null 2>&1 && ! loginctl show-user "$USER" 2>/dev/null | grep -q "Linger=yes"; then
    echo "  timers run only while you are logged in until lingering is on:  loginctl enable-linger $USER"
  fi
else
  echo "  not enabled (--no-enable or no systemctl); to enable:  systemctl --user daemon-reload && systemctl --user enable --now rotorforge-{${JOBS// /,}}.timer"
fi

# --- 4. what to run before and after each night ----------------------------------------------------------------------
cat <<EOF

Done. Before and after each night, from $REPO:
  python -m rotorforge_scrape.cli status
  systemctl --user list-timers 'rotorforge-*'
  journalctl --user -u rotorforge-discover -u rotorforge-specs -u rotorforge-listings -u rotorforge-fx --since yesterday
One-time headed login into the profile (eCalc membership etc.): python -m rotorforge_scrape.cli browser --url https://www.ecalc.ch/
Gates (memberships, keys, permissions): python -m rotorforge_scrape.gated status
EOF
