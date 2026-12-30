---
name: sa-plan
description: Act as the solution architect who chooses the technical approach for approved specs. Use to write plan.md and its ADRs, to choose model, agent harness, SDK or integration style for a customer's environment, or to weigh a newer technique against what the codebase does.
---

# Choose the approach

Output: `docs/products/<product>/plan.md`, and one ADR for each decision that
is costly to reverse: in `docs/adr/`, or in the context's own `docs/adr/` once
its package exists.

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
6. **Fit it to the codebase**: which bounded context (`make new-context`;
   its name in snake_case, so product `leave-requests` is `leave_requests`),
   ports, tables, screens, model steps. A replaceable technology sits behind a
   port. Tenant isolation, authorisation, approval, audit and evidence checks
   are not replaceable (`CLAUDE.md`). Every new
   setting has a default the flow runs on, and the plan says how it reaches a
   tenant that already keeps its own version of those settings.
7. **Give each business question one owner** (the first rule,
   `00-one-answer-per-question.md`): list the questions the specs ask more than
   once ("whom does it wait for", "is this the same request", "may this be
   sent"), the module that answers each, and the facts it reads. Draw the state
   as facts with their time, per line where lines differ, before any status
   name. Split the context by topic in the same table.
8. **Name the test points**, as few and as high as possible.
9. **State the security and performance consequences** of the choice, in
   numbers where there are any.

Done when every approved requirement has a place in the plan, every row of
"Các lựa chọn" has evidence with a date or a run, and each ADR says what would
make us reopen it.
