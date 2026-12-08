---
name: checking-reachability
description: Run this before calling any feature finished in this repository — a route, a port, a setting, a scope, a page, a lane, a client method, anything declared for someone to use. It asks who calls the new thing, where the person it is for sees it, and what it reads in the deployed profile, and it runs the reachability tests that compare each declaration with its caller. Use it without being asked; a feature that passes its own tests and that no role can reach on its screen is not finished.
---

# Checking reachability before calling a feature done

failure-modes.md #1 ("Declared, and nobody reads it") was found ten times,
and then more were found by hand on a customer's deployment: features
declared but not served, wired in a test and not in the deployed profile,
built behind a route no screen calls. Every one of them had green tests. A
feature's own tests prove the code does what its author meant; they cannot
prove anyone gets to it.

**Done means: the role the feature is for can use it, on its screen, against
the deployed profile's real sources — and the reachability tests pass.**

## For each new thing, answer four questions in writing

Name a file and line for each answer. "It's wired" is not an answer.

1. **Who calls it?** The route the web calls (`@dw/api-client` method, and
   the page that calls that method), the lane that ticks it, the port's
   composition root (`apps/api/src/dw_api/bootstrap/wiring.py`, a context's
   own assembly module, `apps/worker/src/dw_worker/main.py`).
2. **Where does the person see it?** The page, and the role that opens it
   (`apps/web/lib/nav/registry.ts` and the context's `_meta/nav`). A route
   with no screen is not a feature for an end user; say who else it is for
   (the worker, the gateway, an operator's script) or it is an orphan.
3. **What does it read in the deployed profile?** The real source, not the
   mock, the fixture or the fake a test hands in. Check the setting that
   switches it on is forwarded by the production compose
   (`COMPOSE_FILES` in `tests/support/reachability.py` lists the files) and that the composition
   does not leave the port `None` when deployed (`settings.is_deployed`).
4. **Did you open it as that role?** Start the stack, sign in as the persona
   the feature is for, and open the page with the Playwright MCP
   (`.mcp.json`): a snapshot, a click through the flow. No diff review
   replaces looking at the rendered page (`.claude/rules/ui-quality.md`).
   Where the stack cannot run here, say so; do not report it as seen.

## Run the reachability tests

```
uv run pytest -m unit -k reachability
uv run pytest -m integration apps/api/tests/integration/test_reachability_scopes.py
```

Each compares two facts the repository already owns and names the orphan and
both facts when they disagree:

| Test                                                  | Compares                                                                 |
| ----------------------------------------------------- | ------------------------------------------------------------------------ |
| `apps/api/tests/unit/test_reachability_routes`        | the OpenAPI snapshot with the web's calls (two hops through the client)  |
| `apps/api/tests/unit/test_reachability_settings`      | settings fields, and compose's variables, with their readers             |
| `apps/api/tests/unit/test_reachability_pages`         | `page.tsx` files with the links to them                                  |
| `apps/api/tests/integration/test_reachability_scopes` | scopes code asks for with the scopes the migrated catalogue's roles hold |

Each module's docstring says what it cannot see. Read it: a passing test is
evidence only about what it looks at. Two questions have no test here yet and
are answered by hand: which ports the API holds as `None` when built with the
deployed profile, and which lanes the worker skips in that profile.

## The allowlist

`tests/reachability-allowlist.yaml` is today's list of orphans and why each
is allowed. A new entry needs:

- `kind`: `gap` (owed: say what would wire it) or `by_design` (say the
  decision);
- `why`: one line, the reason, not a restatement of the orphan;
- `decided_by`: the product owner, a ticket or an ADR. "Me, now" is not a
  decider: if nobody decided it, it is a `gap` with "owner to decide";
- `until`, when a ticket or a date ends it.

Wiring or removing an orphan makes its entry fail as stale: delete the entry
in the same change. Adding an entry to make a red test green, with no decider,
is the failure this skill exists to stop.

## The mutation check

A reachability test that cannot fail is decoration. When you add a check or
change one: add a fake orphan (a route the web does not call, a setting
nothing reads) and watch it go red; remove one allowlist entry and watch it
go red; put both back.
