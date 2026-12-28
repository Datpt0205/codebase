# How a product is delivered here

**Scope: every session, on purpose** (no `paths:`). One person directs a team
of agents through the steps a product team walks. `/sdlc` says where a product
stands; `docs/sdlc/README.md` explains it to people, in Vietnamese.

## The chain

Every link is an id, and `make sdlc-check` fails on a broken one:

    BR-/QD- (discovery.md) -> requirement XX-01.01 (specs/) -> ticket Covers:
      -> TC- (test-cases.md) -> UAT- (uat.md)

One fact, one file. The customer's SRS is generated (`make sdlc-srs`), never
retyped. `docs/products/<product>/` holds what lasts; tickets are work in
progress and live in the tracker (`docs/agents/issue-tracker.md`).

## Who makes, who judges

A **maker** is a skill in the main session, because it has to talk with the
person. A **judge** is an agent with a fresh context and no edit tools, given
the files and never the maker's reasoning. The session that made a thing does
not write its verdict: it saves the judge's report, word for word, under
`reviews/`.

| Step                     | Maker (skill)                               | Judge (agent)                                       |
| ------------------------ | ------------------------------------------- | --------------------------------------------------- |
| 1 Discovery              | `ba-discovery`                              | the person                                          |
| 2-3 Requirements         | `ba-spec`                                   | `po-reviewer`, then **gate A: the person**          |
| 4 Screens                | `ux-brief`                                  | `tech-lead`, with the plan                          |
| 5-6 Plan, tickets, cases | `sa-plan`, `plan-tickets`, `qa-test-design` | `tech-lead`, then **gate B: the person**            |
| 7 Build                  | `dev-ticket`                                | the plugin's `code-review`                          |
| 8 Verify                 | none: a finding is a ticket                 | `spec-verifier`, `qa-reviewer`, `security-reviewer` |
| 9 Acceptance             | `uat-handover`                              | **gate C: the customer**                            |
| 10 Lessons               | `sdlc-retro`                                | the person                                          |

## The three gates belong to people

`approved_by`, `approved_on` and a UAT result are written only after a person
said so in this conversation, with that person's name. Between gates, keep
going: decide what a sensible default decides, and record it.

## Statuses

`draft`, `reviewed`, `approved`, `verified`, `accepted`. A status is earned by
the evidence `scripts/sdlc.py` asks for. When it refuses one, produce the
evidence or lower the status.

## Changing what exists

- **Behaviour changes start in the spec**: `grep -rl "<file or page>"
docs/products`, edit the requirement, then the code, then its test case. A
  changed requirement puts its spec back to `draft` and clears `approved_by`.
- **A request that contradicts a `QD-` decision**: show the person the line and
  its date before writing code. The new decision says which one it replaces.
- **A rule with no source is a question** (`CH-`), never a requirement.
- **A small fix** with no change of behaviour needs a ticket and a test, not
  this whole path. A change to the platform alone keeps its spec beside its
  tickets.
