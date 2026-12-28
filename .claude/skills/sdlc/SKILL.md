---
name: sdlc
description: Conduct the delivery of a product from survey to acceptance with a team of agents. Use to start a new product or Digital Worker, or to ask where one stands and take its next step.
---

# Conduct the delivery

The steps, their makers and their judges are `.claude/rules/sdlc.md`. This
skill only walks them.

1. **Locate.** A new customer starts in a new private repository
   (`docs/sdlc/README.md`, "Khách mới"); a second worker for the same customer
   is a new product in theirs. With no contract yet, the step is
   `presale-survey`. Once per checkout, `claude plugin list` shows
   `mattpocock-skills` enabled: the steps use its `grilling`, `domain-modeling`,
   `prototype`, `research`, `tdd` and `code-review`. Run `make sdlc-status`. For a product that does not exist, run
   `make sdlc-new NAME=<product>`, add its area file `.claude/plans/<product>.md`
   and that file's row in `.claude/PLAN.md`. Done when the command prints a
   next step for this product.
2. **Take that one step** by invoking the skill it names. For a judge, start
   the agent with the paths to read, the customer's own material outside git
   among them, and nothing about how the work was made;
   save its report, word for word, as `reviews/<ID>-po.md`,
   `plan-tech-lead.md`, `<ID>-verify.md` or `<ID>-security.md`.
   Done when the step's own completion line holds.
3. **Answer a failing verdict** by returning to the maker, then ask the judge
   again with a fresh context. After the second failing verdict, whatever its
   points, put what is open to the person with your recommendation: they
   settle it, or it becomes a "mặc định, chờ duyệt" row.
4. **Stop at a gate.** Tell the person, in at most ten lines: what was
   produced, what they are deciding, your recommendation, what stays open. Give
   the paths. Done when they answered and the answer is recorded with their
   name and date.
5. **When something must be shown soon**, narrow the scope, not the steps: write
   one spec, the thinnest that a user would recognise, and take it alone to
   the rehearsal of step 9. The other specs are written after.
6. Run `make sdlc-check` and go back to 1, until a gate or the end.

## Running agents at once

Judges of one step run together: they only read. Developers run together only
on tickets that do not block each other and touch different files, each in its
own git worktree, two or three at a time; one merges and is tested before the
next. Each commits its own paths by name (`git commit --only <paths>`), never
whatever is staged. A migration, `wiring.py` and the root `pyproject.toml` are touched by
one ticket at a time.
