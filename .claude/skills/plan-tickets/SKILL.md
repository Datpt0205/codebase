---
name: plan-tickets
description: Act as the tech lead who cuts an approved approach into tickets agents can build. Use after plan.md is written, or when a changed requirement needs new tickets.
---

# Cut the tickets

One file per ticket, `.claude/plans/<product>/<feature>/issues/<NN>-<slug>.md`:

    # <NN>: <title>

    Status: ready-for-agent
    Blocked by: 01, 03
    Covers: XX-01.01, XX-01.02
    Answers: <the business question, and its owner in docs/questions.yaml or "new">

    ## What to build
    ## Acceptance criteria
    ## Out of scope

1. **Cut vertically**: each ticket goes from screen to database for a narrow
   piece of behaviour and can be shown on its own. The first one is the
   thinnest path through the whole system.
   **An action and its guard are one ticket**: a button that arrives before its
   permission check is open to everyone until the next ticket lands.
2. **Size it** for one fresh context. A ticket that needs the author's memory
   is not finished: name the specs, ADRs and prior art to read.
3. **Order it**: refactoring that makes the change easy comes first. Shared
   files (a migration, `wiring.py`, the root `pyproject.toml`) belong to one
   ticket at a time.
   Cut by topic, never by list of defects: two parallel tickets never answer
   the same business question, and a context's core has one writer at a time.
4. **Leave out** file paths and code, which go stale, except a schema or state
   table a prototype settled.
5. Use `ready-for-human` for what only a person can do: access, a contract, a
   decision. Give it an owner and the date it starts to block others.

Done when every live requirement of the plan's specs is in some `Covers:`,
each ticket has criteria that can fail, and `make sdlc-check` passes.
