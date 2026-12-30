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

**One customer, one private repository**, holding every Digital Worker that
customer asked for, each a product under `docs/products/` and a bounded
context. Another customer starts again from the codebase
(`docs/sdlc/README.md`, "Khách mới"). Only neutral lessons and code come back,
because the codebase is public.

## Who makes, who judges

A **maker** is a skill in the main session, because it has to talk with the
person. A **judge** is an agent with a fresh context and no edit tools, given
the files and never the maker's reasoning. The session that made a thing does
not write its verdict: it saves the judge's report, word for word, under
`reviews/`.

| Step                     | Maker (skill)                               | Judge (agent)                                       |
| ------------------------ | ------------------------------------------- | --------------------------------------------------- |
| 0 Before the contract    | `presale-survey`                            | the person, who signs or not                        |
| 1 Discovery              | `ba-discovery`                              | the person                                          |
| 2-3 Requirements         | `ba-spec`                                   | `po-reviewer`, then **gate A: the person**          |
| 4 Screens                | `ux-brief`                                  | `tech-lead`, with the plan                          |
| 5-6 Plan, tickets, cases | `sa-plan`, `plan-tickets`, `qa-test-design` | `tech-lead`, then **gate B: the person**            |
| 7 Build                  | `dev-ticket`                                | the plugin's `code-review`                          |
| 8 Verify                 | none: a finding is a ticket                 | `spec-verifier`, `qa-reviewer`, `security-reviewer` |
| 9 Acceptance             | `ops-release`, then `uat-handover`          | **gate C: the customer**                            |
| 10 Lessons               | `sdlc-retro`                                | the person                                          |

## What stops a pass

"Phải sửa trước khi qua" is for what would make the wrong thing get built or
do harm: a row that contradicts its source or has none (a source that does not
say it counts as none where money, authority or scope is at stake), a step of
the process left out or cut with no decision, a result two people could not
agree happened, a blocking question left open, one business question given two
owners, money, data or authority left unguarded. Everything else is "Nên sửa", and the verdict can be
`pass` above it. A second look reads the answers to the first and what
changed since; a new point on unchanged text is "Nên sửa" unless it is about
money, data or authority. Without this bar a judge always finds one more
thing, and no spec ever passes (seen in the first rehearsal).

## The three gates belong to people

`approved_by`, `approved_on` and a UAT result are written only after a person
said so in this conversation, with that person's name. Between gates, keep
going. A default you choose for an open question that does not block is a `QD-`
row whose "Ai" reads "mặc định, chờ duyệt"; gate A shows these rows first, and
the person who adopts one puts their name there. Confirming `discovery.md` in
step 1 is a quick "yes, that is how we work", not a gate.

## Statuses

`draft`, `reviewed`, `approved`, `verified`, `accepted`. A status is earned by
the evidence `scripts/sdlc.py` asks for. When it refuses one, produce the
evidence or lower the status.

## Changing what exists

- **Behaviour changes start in the spec**: `grep -rl "<file or page>"
docs/products`, edit the requirement, then the code, then its test case. A
  changed requirement puts its spec back to `draft` and clears `approved_by`.
  The plan keeps its `approved_on`: work finished before the change stays done.
- **A request that contradicts a `QD-` decision**: show the person the line and
  its date before writing code. The new decision says which one it replaces.
- **A rule with no source is a question** (`CH-`), never a requirement.
- **A small fix** with no change of behaviour needs a ticket and a test, not
  this whole path. A change to the platform alone keeps its spec beside its
  tickets.
