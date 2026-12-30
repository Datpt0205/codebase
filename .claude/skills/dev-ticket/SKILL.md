---
name: dev-ticket
description: Act as the developer who builds one ready ticket, from its specs to a commit. Use when a ticket is ready-for-agent and its blockers are resolved.
---

# Build one ticket

1. **Read** the ticket, the specs behind `Covers:`, their test cases, the plan
   and its ADRs. Set the ticket to `Status: claimed`. If a requirement is
   unclear or two disagree, stop and ask; a guess here is what the reviews
   find last.
2. **Find the owner first** (the first rule,
   `00-one-answer-per-question.md`): say the business question this ticket
   answers, look it up in `docs/questions.yaml`, then grep the code, the SQL and
   the web for it under other names. Several places answer it: merging them is
   the first commit. Teach the owner the new case; never add a second answer.
3. **Build test-first** with the `tdd` skill, at the plan's test points. For
   each guard, remove it once and watch its test go red.
4. **Stay inside** the ticket. Something else wrong nearby is a new ticket.
5. **Run the gates that apply**: lint, types and the touched tests as you go;
   `reviewing-feature-security`; `reviewing-deployment-security` for a route,
   container, setting or outbound address; `checking-reachability`; for a
   screen, look at the rendered page as the role it is for.
6. **Record**: put the test names in `test-cases.md`, then the plugin's
   `code-review` on the diff. Fix what it finds.
7. **Commit**, set `Status: resolved`, and write what the next ticket needs to
   know under `## Comments`, with how many places answered the question before
   and after.

**Several defects at once** are sorted by cause before the first fix. Each
group gets one fix, at the one place that decides, and one test that sweeps
the whole class. A prompt is fixed by replacing a sentence, or by moving the
rule into the schema or code, so it stays the length it was.

Done when no question is answered in more places than before, each acceptance criterion has a named test or a screenshot that
shows it, and `make sdlc-check` passes. A criterion that could not be checked
is reported as not checked.
