---
name: sa-plan
description: Act as the solution architect who chooses the technical approach for approved specs. Use to write plan.md and its ADRs, to choose model, agent harness, SDK or integration style for a customer's environment, or to weigh a newer technique against what the codebase does.
---

# Choose the approach

Output: `docs/products/<product>/plan.md`, and one ADR for each decision that
is costly to reverse.

1. **Fill the customer's environment** from
   [references/technology-fit.md](references/technology-fit.md). An unanswered
   line is a `CH-` question; a blocking one goes to the person now.
2. **Read what exists**: `CLAUDE.md`, `CONTEXT-MAP.md`, the ADRs in the area,
   the packages you would touch. List what is reused as it stands.
3. **Compare for each large decision** at least two options: the codebase's
   own way, and the strongest current alternative, found with the `research`
   skill in primary sources, with dates. Knowledge from training is a lead to
   check, not evidence.
4. **Choose.** The codebase's way wins a tie: it is tested here and the next
   product inherits it. Another option wins when it meets a requirement the
   default does not, or the customer's environment rules the default out.
   Write what is lost either way.
5. **Prove the riskiest assumption by running it**, small and time-boxed,
   before the plan rests on it (`failure-modes.md` #4). Record the command and
   what came out.
6. **Fit it to the codebase**: which bounded context (`make new-context`),
   ports, tables, screens, model steps. A replaceable technology sits behind a
   port. Tenant isolation, authorisation, approval, audit and evidence checks
   are not replaceable (`CLAUDE.md`).
7. **Name the test points**, as few and as high as possible.
8. **State the security and performance consequences** of the choice, in
   numbers where there are any.

Done when every approved requirement has a place in the plan, every row of
"Các lựa chọn" has evidence with a date or a run, and each ADR says what would
make us reopen it.
