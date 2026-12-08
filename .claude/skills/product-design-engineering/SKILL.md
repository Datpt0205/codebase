---
name: product-design-engineering
description: The workflow for any UI work in this repository - a new screen, a redesign, a re-theme or design-token change, a UX or visual review, a component refactor in apps/web or @dw/ui, or a frontend performance fix. Routes to DESIGN.md, ui-quality.md and the right upstream design skill, and ends in measured checks and a look at the rendered page. Not for backend-only work.
---

# Product design engineering (DW)

DW is an operational back office in Vietnamese: people open it to finish a
task against a deadline. A screen is judged by whether the right person
finishes the work with no wrong value getting through, then by how it reads.
Business behaviour, approvals and audit are never traded for a look.

## Read first, only what the task needs

- `DESIGN.md` (repo root): people, direction, tokens and their owners, what is
  decided vs proposed vs owed. Always, for any UI task.
- `.claude/rules/ui-quality.md`: how a screen behaves, state by state. It
  loads by itself on `apps/web/**` and `packages/typescript/ui/**`.
- One reference below, by task:
    - visual direction, hierarchy, UX of a workflow: [references/visual-and-ux.md](references/visual-and-ux.md)
    - tokens, theme, components: [references/tokens-and-components.md](references/tokens-and-components.md)
    - performance, accessibility: [references/performance-and-accessibility.md](references/performance-and-accessibility.md)
    - the checks and how to run them: [references/verification.md](references/verification.md)
    - which upstream skill to call for what: [references/skill-registry.md](references/skill-registry.md)

## Route by scope

- **Small fix** (a state, a label, a spacing): find the component and the
  token it should read → change it → targeted tests → look at the page if
  anything visual moved.
- **New screen or redesign:** the task and the role (DESIGN.md §1) → the
  sibling screens it must look like → states it needs (ui-quality.md §3–§4)
  → map every value to a theme token or `@dw/ui` piece → build → screenshots
  at 1440, 992 and 390 → checks → critique against DESIGN.md §2 → fix →
  re-check.
- **Re-theme / token change:** only in `packages/typescript/ui/src/theme.ts`;
  `theme-contrast.test.ts` measures the contrast pairs; walk every menu page
  in a browser after, because a token changes screens nobody named.
- **Performance:** measure first (route size, a lab run, an interaction
  timing), change one thing, measure again; report lab numbers as lab.

## Non-negotiables

- One owner per visual fact: the antd theme. No colour, type size, weight,
  radius or easing literal in a screen; `design-literals.test.ts` fails it.
- antd and `@dw/ui` only (plus the two recorded exceptions); a new UI
  library is a CLAUDE.md decision first.
- Every control and region has all its states; success only after the
  server's 2xx; a disabled action says why.
- A machine's value never looks checked; colour is never the only carrier.
- Real-looking data in every mock and screenshot, and **fictional** names
  only: a customer's real data never enters the repository.
- A score is not evidence. Report what ran, its result, and what was not
  verified.

## Done means

The checks in [references/verification.md](references/verification.md) that
apply have run and passed (or the failure is reported as found), the rendered
page was looked at by its role at the relevant widths, `DESIGN.md` says any
new decision or exception, and `checking-reachability` agrees the role can
reach it.
