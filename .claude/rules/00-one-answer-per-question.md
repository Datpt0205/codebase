# First rule: one business question, one place that answers it

**Scope: every session, before every other rule here** (no `paths:`, on
purpose). It is the biggest bottleneck a product built on this codebase has
had: fixes kept being wrong, and the fix of a fix too, until someone measured
why (2026-12-30).

What was found: the layers were right and the code had classes and tests, but
one question ("whom does this case wait for?") was answered by twelve places,
each with its own conditions. A fix corrected one of them. About half of 157
defects of a dry run, and 20 of the 28 serious ones, were of this kind (sorted
by their titles). It took three months and one core file per case of 14,000
lines to get there, so the rule holds from a product's first commit.

`failure-modes.md` #2 already said "one fact, two copies". It was read and not
kept, because nothing measured it. So this rule has a check and a register.

## Before writing a condition, a comparison or a rounding

1. **Say the business question in one sentence**, in the words of the person
   who uses the screen. No sentence: you are not ready to write code.
2. **Look for its owner**: the context's `docs/questions.yaml`, then grep the
   code, the SQL and the web for the same question under another name.
3. **Owner exists: call it.** It does not know your case: teach it there.
4. **No owner, several answers: merge them first, then fix.** If merging is
   more than this task may do, say so and stop; do not add one more answer.
5. **No owner, no answer:** write it once, in `domain` or `application`, and
   register it. `make new-context` gives every context an empty register.

The page, the list, the reminder, the bulletin, the job and the mail read the
same function. The server decides; the web shows. SQL selects candidates and
never restates a rule.

## A defect report names a question, not a line

- Which question was answered wrongly? Which places answer it? Fix where it is
  answered, not where it was seen.
- Write the test at the owner, and one whole flow that passes through it.
- In the commit or PR: the question, its owner, and how many places answered
  it before and after. The second number is never higher.

## Shape of the code

- State is facts with their own time (asked, answered, sent, written to
  an ERP), at the level they belong to (the line, not the order). A status is
  read out of them for display; it is not where the next condition goes.
- One small type per business value, holding its own unit, rounding and
  comparison: price, quantity, delivery day, line number, company name.
- A file, class or function past its ceiling is split by topic, not trimmed.
- One writer at a time in a context's core. Agents are given a topic, never a
  list of defects.

## What holds it

    uv run python scripts/check_structure.py

Ceilings and scope are in `quality/structure.yaml`. What is over today is in
`quality/structure-baseline.json` and only goes down; a rise needs
`--write --reason "..."`, which the reviewer reads. The commit gate runs it on
staged files and CI on the whole tree. It counts size and scattered status
checks; it cannot see a rule restated in SQL or under a new name. That part is
yours, and the reviewer's.

For people, and for other projects: `docs/practices/to-chuc-code.md`.
