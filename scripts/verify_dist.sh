#!/bin/sh
# Build guard: refuses to publish an output the page cannot run from.
#
# A Pages project answers a path it does not have with the page HTML at 200, so a
# missing bundle or stylesheet does not fail anything - the site just loads broken.
# This checks the files the page actually asks for before the deploy can happen.
#
# Usage: sh scripts/verify_dist.sh <output-dir> <required-file>...
set -eu
out="${1:-build}"
shift || true

fail() { echo "build guard: $1" >&2; exit 1; }

[ -d "$out" ] || fail "output directory $out does not exist"
for f in "$@"; do
  [ -s "$out/$f" ] || fail "$out/$f is missing or empty"
done

# The run history is part of the page now: without it the tabs have nothing to read,
# and a Pages project would answer the missing path with the page HTML at 200.
[ -s "$out/data/history.json" ] || fail "$out/data/history.json is missing or empty"

# Every local asset index.html points at has to be in the output.
grep -o 'src="[^"]*"\|href="[^"]*"' "$out/index.html" \
  | sed 's/^[a-z]*="//; s/"$//' \
  | grep -v '^http' \
  | while read -r ref; do
      [ -z "$ref" ] && continue
      case "$ref" in \#*|data:*|mailto:*) continue;; esac
      path="${ref#./}"; path="${path%%\?*}"
      [ -s "$out/$path" ] || fail "$out/index.html points at $ref, which is not in the output"
    done

echo "build guard: $out has the page and every asset it asks for"
