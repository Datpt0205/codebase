#!/usr/bin/env bash
# In-place deploy on a host that already holds the repo, the .env and the volumes.
#
#   scripts/deploy.sh <branch, tag or commit> [<environment>]
#   scripts/deploy.sh setup-code <environment>
#
# The second form prints the one-time code that makes the first administrator,
# and nothing once one exists. It is its own command, never part of a deploy:
# a deploy run from CI would leave the code in the job's log.
#
# A commit is how you deploy exactly what was accepted, and how you go back.
# Going back does not undo a migration: when the version you leave changed data,
# restore the backup taken before it (scripts/restore_postgres.sh).
#
# uat and production also need the hosting overlay (ADR 0009): it carries the
# CORS origin the API refuses to start without, and Caddy.
#
# environment is one of: dev | uat | production. It selects the compose overlay,
# and the overlay is what pins DW_API_PROFILE — so the environment a host runs
# as is decided by the argument to this script, never by whether somebody set a
# variable in .env correctly.
#
# The same script runs from GitHub Actions and by hand. It lived
# as four near-identical copies of this shell before; four copies drift, and the
# one that drifts is discovered during an incident.
set -euo pipefail

REF="${1:?usage: deploy.sh <branch, tag or commit> [dev|uat|production]}"
ENVIRONMENT="${2:-dev}"
DEPLOY_DIR="${DEPLOY_DIR:-/home/ubuntu/base_agent}"
COMPOSE_BASE="infra/compose/docker-compose.yml"

case "$ENVIRONMENT" in
  dev) OVERLAY="" ;;
  uat) OVERLAY="-f infra/compose/docker-compose.uat.yml -f infra/compose/docker-compose.host.yml" ;;
  production) OVERLAY="-f infra/compose/docker-compose.prod.yml -f infra/compose/docker-compose.host.yml" ;;
  *) echo "unknown environment: $ENVIRONMENT (expected dev, uat or production)" >&2; exit 2 ;;
esac

cd "$DEPLOY_DIR"

# shellcheck disable=SC2086  # OVERLAY is a deliberate word-split of compose flags
COMPOSE=(docker compose --env-file .env -f "$COMPOSE_BASE" $OVERLAY)

if [ "$REF" = setup-code ]; then
  # The migrate service is the api image as dw_migrator on the stack's own
  # network: the one role that may write the code.
  exec "${COMPOSE[@]}" run --rm --no-deps -T -v "$PWD/scripts:/scripts:ro" \
    --entrypoint python migrate /scripts/setup_code.py
fi

echo ">> environment : $ENVIRONMENT"
echo ">> asked for   : $REF"
git fetch origin --tags --quiet
# A branch means what the remote holds, never this host's old copy of it.
TARGET=$(git rev-parse --verify --quiet "origin/$REF^{commit}" \
  || git rev-parse --verify --quiet "$REF^{commit}") \
  || { echo "no such branch, tag or commit: $REF" >&2; exit 2; }
echo ">> was         : $(git rev-parse --short HEAD)"
git checkout --quiet --force --detach "$TARGET"
echo ">> HEAD        : $(git rev-parse --short HEAD) $(git log -1 --format=%s)"

"${COMPOSE[@]}" --profile full up --build -d

# Migrations run as the one-shot `migrate` service inside `up`. It exits 0 and
# is not part of the health gate below, which watches only the long-lived apps.
echo ">> waiting for the apps to report healthy..."
DEADLINE=$((SECONDS + ${DEPLOY_WAIT_SECONDS:-300}))
while [ "$SECONDS" -lt "$DEADLINE" ]; do
  # Each app must be there AND say "(healthy)": "(unhealthy)" holds the word
  # healthy too, and an app missing from the list is not a healthy one.
  status=$("${COMPOSE[@]}" ps --format '{{.Service}} {{.Status}}' || true)
  unhealthy=""
  for app in api worker web; do
    grep -qE "^$app .*\(healthy\)" <<<"$status" || unhealthy="$unhealthy $app"
  done
  if [ -z "$unhealthy" ]; then
    echo ">> all healthy:"
    grep -E '^(api|worker|web) ' <<<"$status"
    exit 0
  fi
  sleep 5
done

echo ">> TIMED OUT. Still unhealthy:" >&2
echo "$unhealthy" >&2
"${COMPOSE[@]}" logs --no-color --tail 120 api worker web migrate >&2 || true
exit 1
