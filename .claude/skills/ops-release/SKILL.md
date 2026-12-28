---
name: ops-release
description: Act as the DevOps engineer who puts a verified version on a server and keeps it running. Use before customer acceptance, for a release to uat or production, to set up a new host, or to write the operations guide of a handover.
---

# Put it on a server

Output: `docs/products/<product>/ops.md`. `README.md` "Environments" owns what
each profile refuses. A person starts every deploy to `uat` or `production`:
you prepare it, give the exact command and read the result.

## A release

1. **Know the host** from "Máy chủ" in `plan.md`; an empty cell is a question
   for the person. Secrets live in the host's `.env`, never in git, a ticket
   or this conversation.
2. **Say what changes**: the commit, its migrations, new settings (each has a
   line in `.env.example`), new containers and outbound addresses.
3. **Say how to go back before going forward.** The command is the same with
   the older commit. It does not undo a migration: when one drops or rewrites
   data, take and name a backup first (`scripts/backup_postgres.sh`), and going
   back means restoring it.
4. **Deploy a commit that CI passed**: read its checks with
   `gh run list --commit <sha>`, because the script does not. Then
   `scripts/deploy.sh <commit> <environment>`. Production gets the commit the
   customer accepted, not whatever `main` holds that day. Files edited by hand
   on the host are discarded: look with `git status` first.
5. **Look at the running system**, not at the exit code: the commit it serves,
   the switches in force for the tenant, one real path through the screen as
   the role it is for, the worker's lanes, the log.
6. **Record** all of it in `ops.md`.

## Once per host

- **New host**: clone the repository, point `DEPLOY_DIR` at it, copy
  `.env.example` to `.env` and replace every `change-me`, set the three
  hostnames (ADR 0009), then a release as above. Then
  `scripts/deploy.sh setup-code <environment>` prints a one-time link: the
  customer's administrator opens it and makes the first account. `deploy.yml`
  needs a runner with the environment's label.
- **Backup**: `scripts/backup_postgres.sh` from cron, with `MINIO_ENDPOINT` on
  ANOTHER machine. Its header lists what it does not hold: Keycloak's database,
  stored files, Qdrant. Prove it: restore once on a host not in use
  (`scripts/restore_postgres.sh`) and write how long it took.
- **Alerts**: set `ALERTMANAGER_WEBHOOK_URL` (empty means nobody is told) and
  start them with the deploy's own `-f` files and
  `--profile full --profile observability up -d`. Stop the worker on `uat` until the alert arrives at
  the person who will answer it.

Done when the version, the switches, a restored backup and a received alert
each have a row with a date in `ops.md`, or a row that says "chưa".
