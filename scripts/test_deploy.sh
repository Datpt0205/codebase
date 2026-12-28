#!/usr/bin/env bash
# scripts/deploy.sh and backup_postgres.sh against a throwaway repository and a
# stand-in `docker`: which files, which commit, and when it calls itself done.
# No container starts. Run by `make test-hooks` and CI.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
FAILED=0
check() { # name, wanted exit, wanted text ("" for none), output, exit
  if [ "$5" = "$2" ] && { [ -z "$3" ] || grep -qF -- "$3" <<<"$4"; }; then echo "ok   $1"
  else echo "FAIL $1 (exit $5, wanted $2 and: $3)"; echo "$4" | tail -6; FAILED=1; fi
}
mkdir -p "$WORK/bin"
cat >"$WORK/bin/docker" <<'D'
#!/usr/bin/env bash
echo "docker $*" >>"$CALLS"
case " $* " in *" ps "*) printf '%b' "$PS" ;; *" pg_dump "*) echo dump ;; esac
D
printf '#!/usr/bin/env bash\nshift_opts() { while [[ "$1" == -* ]]; do shift; done; "$@"; }; shift_opts "$@"\n' >"$WORK/bin/sudo"
chmod +x "$WORK/bin/"*
export PATH="$WORK/bin:$PATH" CALLS="$WORK/calls" DEPLOY_WAIT_SECONDS=1
git init -q -b main "$WORK/origin"
g() { git -C "$1" -c user.name=t -c user.email=t@example.invalid "${@:2}"; }
g "$WORK/origin" commit -q --allow-empty -m one; FIRST=$(g "$WORK/origin" rev-parse HEAD)
g "$WORK/origin" commit -q --allow-empty -m two; SECOND=$(g "$WORK/origin" rev-parse HEAD)
git clone -q "$WORK/origin" "$WORK/host"; export DEPLOY_DIR="$WORK/host"
UP='api Up 2 minutes (healthy)\nworker Up (healthy)\nweb Up (healthy)\n'
deploy() { : >"$CALLS"; OUT=$(PS="$1" bash "$HERE/deploy.sh" "${@:2}" 2>&1); RC=$?; }

deploy "$UP" main uat
check "three healthy apps are a deploy" 0 "all healthy" "$OUT" "$RC"
check "uat carries the hosting overlay" 0 "docker-compose.uat.yml -f infra/compose/docker-compose.host.yml" "$(cat "$CALLS")" 0
deploy "$UP" setup-code production
check "the setup code runs as the migrator on the hosted stack" 0 "docker-compose.host.yml run --rm --no-deps -T" "$(cat "$CALLS")" "$RC"
check "the setup code deploys nothing" 1 "" "$(grep ' up ' "$CALLS")" "$(grep -q ' up ' "$CALLS"; echo $?)"
deploy "$UP" main production
check "production carries the hosting overlay" 0 "docker-compose.prod.yml -f infra/compose/docker-compose.host.yml" "$(cat "$CALLS")" 0
check "a branch is the remote's head" 0 "$SECOND" "$(git -C "$WORK/host" rev-parse HEAD)" 0
deploy "${UP/worker Up (healthy)/worker Up (unhealthy)}" main uat
check "an unhealthy app is not healthy" 1 "Still unhealthy" "$OUT" "$RC"
deploy 'api Up (healthy)\nworker Up (healthy)\n' main uat
check "an app that is missing is not healthy" 1 "web" "$OUT" "$RC"
deploy "$UP" "$FIRST" production
check "a commit can be deployed, to go back" 0 "$FIRST" "$(git -C "$WORK/host" rev-parse HEAD)" "$RC"
deploy "$UP" nowhere uat
check "an unknown name changes nothing" 2 "no such branch" "$OUT" "$RC"

export BACKUP_DIR="$WORK/backups"
printf 'MINIO_ROOT_USER=u\nMINIO_ROOT_PASSWORD=p\r\nMINIO_ENDPOINT=http://127.0.0.1:9000\n' >"$WORK/.env"
OUT=$(env -u MINIO_ROOT_USER -u MINIO_ROOT_PASSWORD PS= ENV_FILE="$WORK/.env" bash "$HERE/backup_postgres.sh" 2>&1); RC=$?
check "backup under cron reads .env" 0 "off-box copy ok" "$OUT" "$RC"
check "a copy on the same machine is said" 0 "losing it loses the copy too" "$OUT" 0
OUT=$(env -u MINIO_ROOT_USER -u MINIO_ROOT_PASSWORD PS= ENV_FILE=/nowhere bash "$HERE/backup_postgres.sh" 2>&1); RC=$?
check "no credentials is a failed backup" 1 "refusing" "$OUT" "$RC"
exit $FAILED
