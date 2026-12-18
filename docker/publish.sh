#!/usr/bin/env bash
# Publish the day's feed: commit the two data files and push them.
#
# Only ever called by job.sh, after the checks passed, and only when the readings came from today's
# live aqi.in pages.
#
# It keeps its own checkout in the state volume, so publishing needs no checkout on the host and
# leaves no root-owned files in one. The first publish clones; later ones pull. It copies two files
# into that checkout and commits them and nothing else.
#
# Needs: PUBLISH=1, GIT_REPO_URL (https), GIT_TOKEN (contents:write), optionally GIT_BRANCH.
# The token goes to git through a credential helper, not the command line, so it stays out of the
# process list and the job log.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$APP_DIR"

: "${STATE_DIR:=/state}"
: "${GIT_BRANCH:=main}"
: "${GIT_REPO_URL:=}"
: "${GIT_TOKEN:=}"

if [ -z "$GIT_REPO_URL" ] || [ -z "$GIT_TOKEN" ]; then
  echo "publish: PUBLISH=1 needs GIT_REPO_URL and GIT_TOKEN. The feed is written and not pushed." >&2
  exit 1
fi

TODAY="$(date +%F)"
FILES="web/data/nifty.json web/data/history.json"
for f in $FILES; do
  [ -s "$f" ] || { echo "publish: $f is missing or empty, refusing to publish" >&2; exit 1; }
done

CHECKOUT="$STATE_DIR/publish-checkout"
auth() {
  # One credential helper for every git call below: no token in argv, no token on disk.
  git -c credential.helper='!f() { echo username=x-access-token; echo "password=${GIT_TOKEN}"; }; f' "$@"
}

if [ -d "$CHECKOUT/.git" ]; then
  auth -C "$CHECKOUT" fetch --quiet origin "$GIT_BRANCH"
  git -C "$CHECKOUT" reset --hard --quiet "origin/$GIT_BRANCH"
else
  echo "publish: cloning $GIT_REPO_URL into $CHECKOUT"
  mkdir -p "$STATE_DIR"
  auth clone --quiet --branch "$GIT_BRANCH" --single-branch "$GIT_REPO_URL" "$CHECKOUT"
fi

for f in $FILES; do
  mkdir -p "$CHECKOUT/$(dirname "$f")"
  cp -p "$f" "$CHECKOUT/$f"
done

cd "$CHECKOUT"
if git diff --quiet -- $FILES; then
  echo "publish: the published feed already carries $TODAY, nothing to push"
  exit 0
fi

git config user.name "${GIT_AUTHOR_NAME:-aqi-forecast-bot}"
git config user.email "${GIT_AUTHOR_EMAIL:-aqi-forecast-bot@users.noreply.github.com}"
git add -- $FILES
git commit --quiet -m "Daily forecast feed for $TODAY"
auth push --quiet origin "HEAD:${GIT_BRANCH}"
echo "publish: pushed $TODAY to $GIT_REPO_URL ($GIT_BRANCH)"
echo "publish: the page reads it from the raw URL of data/forecast_today.csv on that branch"
