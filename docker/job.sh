#!/usr/bin/env bash
# One run's work, in the order RUNBOOK.md describes. Every step either succeeds or stops the job.
#
# The guarantee this script exists for: a run that fails part way through leaves web/data exactly as
# it found it, and says which step failed. The page never shows a half-written run.
#
# Usage: job.sh [morning|evening]
set -euo pipefail

LABEL="${1:-morning}"
case "$LABEL" in
  morning|evening) ;;
  *) echo "job.sh: label must be morning or evening, not '$LABEL'" >&2; exit 2 ;;
esac

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

: "${STATE_DIR:=/state}"
: "${PUBLISH:=0}"
: "${TZ:=Asia/Kolkata}"
mkdir -p "$STATE_DIR"

export TZ
TODAY="$(date +%F)"
STARTED="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
LIVE="web/data/nifty.json"
HISTORY="web/data/history.json"

state() { python3 docker/state.py set --date "$TODAY" --label "$LABEL" --started "$STARTED" "$@"; }

# The two published files are backed up before anything can touch them, and put back if a later step
# fails. A failed run therefore leaves the page showing the last run that was good.
BACKUP="$STATE_DIR/backup-$TODAY-$LABEL"
mkdir -p "$BACKUP"
for f in "$LIVE" "$HISTORY"; do
  [ -f "$f" ] && cp -p "$f" "$BACKUP/$(basename "$f")"
done
restore() {
  for f in "$BACKUP"/*.json; do
    [ -e "$f" ] || continue
    cp -p "$f" "web/data/$(basename "$f")"
  done
}

fail() {
  local step="$1"; shift
  restore
  state --status failed --step "$step" --detail "$*"
  echo "JOB FAILED at $step: $*"
  exit 1
}

state --status running --step start --detail ""
echo "=== $LABEL run for $TODAY ==="

echo "--- step 1/2 model, page data, history, checks ---"
python3 run_daily.py "$LABEL" || fail model "run_daily.py $LABEL"

echo "--- step 2/2 publish ---"
if [ "$PUBLISH" = "1" ]; then
  docker/publish.sh || fail publish "git push failed"
else
  echo "PUBLISH=0: the page data is written and not pushed. Set PUBLISH=1 to publish."
fi

state --status ok --step done --detail "publish=$PUBLISH"
echo "JOB OK $TODAY ($LABEL, publish=$PUBLISH)"
