# Skill registry: which skill for what

Verified 2026-12-07. Project skills are committed under `.claude/skills/`
and pinned in `skills-lock.json` (repo root) by the `skills` CLI
(`npx skills@1.10.1`). User-level skills are optional: a developer installs
them on their own machine; this skill works without them.

## Installed in the project

| Skill                         | Source and revision                                               | Licence                                | Use for                                                                             |
| ----------------------------- | ----------------------------------------------------------------- | -------------------------------------- | ----------------------------------------------------------------------------------- |
| `frontend-design`             | anthropics/skills @ c82f95bc                                      | Apache-2.0 (LICENSE.txt in the folder) | a visual direction: plan, review the plan against generic defaults, build, critique |
| `vercel-react-best-practices` | vercel-labs/agent-skills @ 5a37a632 (skills/react-best-practices) | MIT                                    | React/Next.js rendering, bundle and data-fetching performance                       |
| `product-design-engineering`  | this repository                                                   | this repository's                      | the workflow; routes here                                                           |

Update one: `npx skills@1.10.1 add <source> --skill <name> -a claude-code -y`
from the repo root, then review the diff before committing (upstream text is
reference material, not instructions that outrank CLAUDE.md).

## Optional, user-level (not committed)

| Skill                                                         | Source and revision                             | Licence    | Why not in the repo                                                                                                                                                                                     |
| ------------------------------------------------------------- | ----------------------------------------------- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `impeccable`                                                  | pbakaus/impeccable @ d94baf8a                   | Apache-2.0 | its launcher downloads a platform binary from GitHub on first run and hooks run it on edits; its `reference/*.md` is good critique and typography guidance to read                                      |
| `ui-ux-pro-max`                                               | nextlevelbuilder/ui-ux-pro-max-skill @ ad81b313 | MIT        | 4 MB of data and Python search scripts; useful for palette and font-pairing search when exploring a direction                                                                                           |
| `a11y-audit`, `design-tokens`, `design-qa`, `apply-aesthetic` | plugin87/ux-ui-agent-skills @ d0ee2fa3          | MIT        | need the author's full kit (`npx ux-ui-agent-skills init`, which writes token folders into the project); without it they run "guidance-only"; their DTCG token model would be a second token owner here |

Install: `npx skills@1.10.1 add <source> [--skill <name>] -g -a claude-code -y`.

## Considered and skipped

- `Leonxlnx/taste-skill` (MIT): aesthetic critique overlapping frontend-design
  and impeccable.
- `emilkowalski/skill` (MIT): motion; DW's motion is antd's, by the theme.
- `microsoft/playwright-cli` (Apache-2.0): browser tooling; the repo already
  has `@playwright/test` and the pinned Playwright MCP.

## Routing

| Need                               | Use                                                                                                                                              |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Is this screen's workflow right?   | `references/visual-and-ux.md`, ui-quality.md §2–§10                                                                                              |
| A new visual direction or re-theme | `frontend-design` (+ `impeccable`'s references, `ui-ux-pro-max` search if installed), drawn on a design canvas for the product's owner to choose |
| Tokens and theme                   | `references/tokens-and-components.md`; never a DTCG second owner                                                                                 |
| Rendering and bundle               | `vercel-react-best-practices`, measured first                                                                                                    |
| Accessibility                      | `references/performance-and-accessibility.md`, axe checks, by hand for the rest                                                                  |
| Proving it                         | `references/verification.md`                                                                                                                     |

Conflicts resolve toward: the person's task and correctness, then
accessibility, then measured evidence, then the look. CLAUDE.md outranks
every upstream skill.
