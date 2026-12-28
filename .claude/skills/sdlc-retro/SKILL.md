---
name: sdlc-retro
description: Turn what went wrong or right in a delivery into a change to the shared practice. Use after an acceptance, after a defect reached a person, or when the same correction was made twice.
---

# Keep the lesson

Output: rows in `docs/products/<product>/lessons.md`, and the change each one
earned.

1. **Collect** from failing verdicts in `reviews/`, "không đạt" rows,
   reopened tickets, corrections the person made, and git reverts.
2. **Ask of each**: which step could have caught it, and why did it not?
3. **Put it at the strongest place that fits**, first match wins:
   a check that fails by itself (test, `scripts/`, CI); a template with a slot
   for it; a skill step; a rule; `failure-modes.md` with its count.
4. **Make it neutral**: the shape of the mistake, without the customer, its
   people or its numbers. What is only true for this customer stays in its own
   repository.
5. **Record technology choices** with their measured numbers and date in
   `.claude/skills/sa-plan/references/technology-fit.md`, when the numbers
   would change someone's next choice.
6. **Keep what the business taught**: a step, exception or question that the
   next worker of the same kind would need goes to
   `.claude/skills/ba-discovery/references/workflow-patterns.md`, neutral.
7. **Remove one rule** that nobody needed this time. Rules that only grow stop
   being read.
8. **Write the real days** beside the estimate in "Số ngày thật", per step,
   variant and connection. The next `presale-survey` quotes from this table; in
   a private repository, bring the neutral row back to the codebase.

Done when no row's "Đưa vào đâu" is empty.
