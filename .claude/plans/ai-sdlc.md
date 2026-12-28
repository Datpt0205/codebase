# AI-SDLC: one person, a team of agents

**State (2026-12-28):** the process, its skills, judges, templates, check and
worked example exist (ADR 0038, Accepted). One agent rehearsed steps 1 to 7 on
an invented product, from a fictional survey to a first built ticket. It did
not pass gate A or B, and that is what it was for: a PO judge with no bar
failed the specs three times with new points each time, adopted defaults had no
legal source, access tickets could not exist, and nothing refused building
ahead of the gates. Each is fixed; the PO judge then ran again on the same specs
with the bar in place. Not tried: `ops-release`, `uat-handover`, the prototype
and research steps, a real product, a real customer.

## Next

1. The first product runs steps 1 to 3 for real, and `sdlc-retro` corrects the
   skills from what happened.
2. Measure per product: days per step, findings per judge that were right,
   defects that reached the customer. Without these nobody can say the process
   is faster.

3. Bring over what the 2026-12-28 update left behind, each when a first product
   needs it: the sandboxed file reader service, the on-premises stack (one
   script per machine, dashboards, log shipping, the mail bridge), the PDF
   source viewer, the process-map drawing, the browser walks of a full case.
4. Run `make seed-dev` and one real deploy with `scripts/deploy.sh`: both are
   tested on their logic only.

## Decided

- 2026-12-28: ADR 0038 accepted.
- 2026-12-28: one customer, one private repository, holding every worker that
  customer asks for; another customer starts again from this codebase.
- 2026-12-28: the platform code is brought up to date here (slice log), and what
  was left behind waits for a product that needs it (3 above).

## Slice log

- 2026-12-28: rule, 12 skills, 4 judges, templates, `scripts/sdlc.py`, guides.
- 2026-12-28: one guide (`docs/sdlc/huong-dan.md`) in place of five; ten lessons
  from real work put into the role skills and `failure-modes.md` #1.
- 2026-12-28: `ops-release` (the DevOps role), workflow patterns for discovery,
  the bar for "Phải sửa", gates checked by `scripts/sdlc.py`. `deploy.sh` takes a
  commit and waits for health; backups run under cron (`scripts/test_deploy.sh`).
- 2026-12-28: a generated context's route takes the verified caller, and
  `test_routes_need_identity.py` fails any route that answers without a token.
- 2026-12-28: `presale-survey` and `_template/presale.md`: how standard the
  process is, whether each connection was really tried, the detour priced on its
  own line, unknowns turned into conditions of the contract.
- 2026-12-28: the shared code caught up with the first product: runtime,
  platform, knowledge, memory, API, worker, the web shell and `@dw/ui`, one
  migration (`9e00ce76c127`, applied, rolled back and applied again on an empty
  PostgreSQL and compared with the product's schema: no difference). Customer
  words, screens and tests were cut. Not run on this tree when it was merged:
  the integration suites, the container builds and the browser walks.
