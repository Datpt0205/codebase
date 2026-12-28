---
name: sdlc
description: Conduct the delivery of a product from survey to acceptance with a team of agents. Use to start a new product or Digital Worker, or to ask where one stands and take its next step.
---

# Conduct the delivery

The steps, their makers and their judges are `.claude/rules/sdlc.md`. This
skill only walks them.

1. **Locate.** Run `make sdlc-status`. For a product that does not exist, run
   `make sdlc-new NAME=<product>`, add its area file `.claude/plans/<product>.md`
   and that file's row in `.claude/PLAN.md`. Done when the command prints a
   next step for this product.
2. **Take that one step** by invoking the skill it names. For a judge, start
   the agent with the paths to read and nothing about how the work was made;
   save its report to `reviews/` from `docs/products/_template/reviews/`.
   Done when the step's own completion line holds.
3. **Answer a failing verdict** by returning to the maker, then ask the judge
   again with a fresh context. After the third failure on the same point, put
   it to the person: the requirement is probably unclear, not the work.
4. **Stop at a gate.** Tell the person, in at most ten lines: what was
   produced, what they are deciding, your recommendation, what stays open. Give
   the paths. Done when they answered and the answer is recorded with their
   name and date.
5. Run `make sdlc-check` and go back to 1, until a gate or the end.

## Running agents at once

Judges of one step run together: they only read. Developers run together only
on tickets that do not block each other and touch different files, each in its
own git worktree, two or three at a time; one merges and is tested before the
next. A migration, `wiring.py` and the root `pyproject.toml` are touched by
one ticket at a time.
