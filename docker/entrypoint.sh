#!/usr/bin/env bash
# Entry point. Nothing here decides what the day's job is; it only dispatches.
#
#   (no argument)   MODE=schedule runs the scheduler and the health endpoint (the server default)
#                   MODE=once runs one day's job and exits (what CI and a manual run use)
#   serve           always the scheduler
#   run [label]     always one day's job
#   health          print the health verdict and exit 0 or 1
set -euo pipefail

# Works in the image (/app/docker) and from a checkout, so the same script can be tested off Docker.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

case "${1:-}" in
  serve)  shift; exec python3 "$HERE/serve.py" "$@" ;;
  run)    shift; exec "$HERE/job.sh" "${1:-daily}" ;;
  health) shift; exec python3 "$HERE/health.py" "$@" ;;
  "")     ;;
  # In once mode the first argument is the label of the run (daily, morning, evening), so a bare
  # `docker run image morning` does what it looks like it does.
  *)      if [ "${MODE:-schedule}" = "once" ]; then exec "$HERE/job.sh" "$1"; fi
          echo "entrypoint: unknown argument '$1' (use run, serve or health)" >&2; exit 2 ;;
esac

case "${MODE:-schedule}" in
  once)     exec "$HERE/job.sh" "${RUN_LABEL:-daily}" ;;
  schedule) exec python3 "$HERE/serve.py" ;;
  *)        echo "entrypoint: MODE must be once or schedule, not '$MODE'" >&2; exit 2 ;;
esac
