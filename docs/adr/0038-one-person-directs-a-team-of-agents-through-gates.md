---
status: Accepted
date: 2026-12-28
source:
    - ../../.claude/rules/sdlc.md
    - ../../scripts/sdlc.py
---

# 0038. One person directs a team of agents, and the process is held by files and a check

## Context

This repository could build a feature well (tests, security reviews,
reachability, design rules) and had nothing before the ticket: how a survey
becomes requirements, who challenges them, how a requirement is followed to
its test and to the customer's signature. The first product wrote that by
hand, late, and features that were right were broken by sessions that guessed.

Three toolkits cover parts of it, read on 2026-12-28:

| Toolkit              | Version                       | Gives                                                                                          | Costs here                                                                                |
| -------------------- | ----------------------------- | ---------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| Matt Pocock's skills | plugin 1.3.1 (upstream 1.3.2) | interview, glossary, prototype, research, TDD, review; small and composable; installed already | no BA, PO or acceptance step                                                              |
| Spec Kit             | 1.5.1                         | constitution, spec, plan, tasks, a pass that checks code against intent                        | its own `specs/`, plan and constitution beside `CLAUDE.md`, `.claude/plans/` and the ADRs |
| BMAD Method          | 7.3.0                         | named roles from analyst to developer, a ticket store                                          | its own runtime (`_bmad/`), ticket store and project context                              |

## Decision

- **Matt Pocock's skills stay the craft layer.** Our own skills are the roles
  around them, in this repository's words and gates.
- **Borrow ideas, not installs**: from Spec Kit the order spec, plan, tasks and
  the closing comparison with the spec; from BMAD the split by role. A second
  toolkit would be a second home for specs and tickets (`failure-modes.md` #2).
- **A maker is a skill; a judge is an agent** with a fresh context and no edit
  tools.
- **Three gates belong to people**: the requirements, the plan, the acceptance.
- **Ids carry the chain** from a business rule to a signed result, and
  `scripts/sdlc.py` refuses a broken link or an unearned status. The unit suite
  runs it over every product, so CI does.
- **Technology is chosen per customer** from
  `.claude/skills/sa-plan/references/technology-fit.md`. The codebase's way is
  the default, not the rule; the trust boundaries in `CLAUDE.md` are the rule.

## Consequences

- A small product writes about eight files before code. A fix with no change
  of behaviour skips them.
- The check reads links, not meaning, and cannot tell who typed a name into
  `approved_by`.
- Not yet run end to end on a real product: the first one that uses it will
  change it (`sdlc-retro`).

**Reopen when** one toolkit covers roles, gates and traceability on top of
existing project files, or when the first two products both skip the same step.
