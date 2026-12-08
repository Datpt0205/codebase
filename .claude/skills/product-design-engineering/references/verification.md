# Verification: what runs, how, and what it cannot see

Machines check what is measurable; a person looks at the page; the
product's owner decides brand and scope. Never report a check you did not run, and never a score in
place of evidence.

## Deterministic checks (run in the web unit step, `pnpm --filter @dw/web test`, which CI runs)

| Check                | File                                                 | Fails on                                                                                            |
| -------------------- | ---------------------------------------------------- | --------------------------------------------------------------------------------------------------- |
| One component system | `apps/web/lib/__tests__/antd-only.test.ts`           | a forbidden UI library, an unlisted runtime dependency                                              |
| Design literals      | `apps/web/lib/__tests__/design-literals.test.ts`     | a colour, type, radius or easing literal outside the theme; a baseline entry above its file's count |
| Theme contrast       | `apps/web/lib/__tests__/theme-contrast.test.ts`      | a named pair under its ratio                                                                        |
| Shared pieces, axe   | `apps/web/components/__tests__/a11y-shared.test.tsx` | axe WCAG 2.2 A/AA violations (no layout: contrast excluded)                                         |
| Tone marks           | `apps/web/lib/__tests__/tone-marks.test.ts`          | "huỷ"-style tone marks                                                                              |
| Types and lint       | `pnpm run typecheck`, `pnpm run lint`                |                                                                                                     |

One file: `cd apps/web && npx vitest run <path>`.

## Browser checks (need the stack: `make test-web`; not in CI)

| Check                  | How                                                                              | Gives                                                                     |
| ---------------------- | -------------------------------------------------------------------------------- | ------------------------------------------------------------------------- |
| axe on every menu page | `pnpm --filter @dw/web exec playwright test e2e/a11y.spec.ts --project chromium` | fails on serious/critical; moderate/minor attached as `axe-advisory.json` |
| Flows                  | the other specs in `apps/web/e2e`                                                | behaviour of the platform pages                                           |
| Ad-hoc look            | Playwright MCP (local origins only)                                              | a snapshot or screenshot while working                                    |

Local stack for these: Docker up, `docker compose --env-file .env -f
infra/compose/docker-compose.yml --profile infra up -d --wait postgres valkey
qdrant s3`, `make db-migrate`, then each context's own seed of fictional
personas (env from `.env`); Playwright starts the dev-auth API and web
itself. Shut Docker down after.

## Visual regression

Not automated: a person compares screenshots taken with the Playwright MCP
or a spec. A pixel
baseline needs fixed data and one rendering OS; until both exist, a
`toHaveScreenshot` gate would be flaky or blind. Never update a baseline to
make a run pass.

## What no check here sees

Whether the page reads well, whether a flow makes sense under a deadline,
keyboard-only completion, a screen reader's reading, reflow at 320 px by eye.
Report them as "not verified" unless done by hand.

## Review rubric (guidance, not a score)

Weigh, for an operational tool: task and UX 30, visual design 15, tokens 15,
accessibility 15, performance 10, component architecture 10, interaction 5
(accessibility above the generic 10 because an operator uses it all day, visual
below because consistency with siblings matters more than novelty). A
business regression, an accessibility blocker or a failed required check is
not offset by anything else. Mark untested dimensions untested.
