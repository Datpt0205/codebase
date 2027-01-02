---
name: graphify
description: Find your way in code you do not know with a local graph of it - where a name is defined, which files import a module, what calls a function, what sits around a class. Use at the start of work in an unfamiliar package, or to list what a change may reach before reading. Not proof that nothing else calls something.
---

# graphify: a map of the code

[Graphify](https://github.com/Graphify-Labs/graphify) (Apache-2.0, pinned at
0.9.140) parses the code with tree-sitter into `graphify-out/graph.json`. It
runs on this machine, with no model and no key. Nothing to install but `uv`.

    make graph                                         # first build about a minute, again after edits
    alias g='uvx --from graphifyy==0.9.140 graphify'

    g def effective_scopes                             # where it is defined
    g callers effective_scopes                         # call sites; Class.method when the name is shared
    g importers packages/python/dw_kernel/src/dw_kernel/errors.py
    g outline <file>                                   # its symbols, by line
    g affected effective_scopes                        # callers and importers, two steps out

No `graphify-out/`: for one lookup, grep is faster than building it.

## What it cannot see

Measured on this platform (2027-01-02), so read its answer as where to look
first, never as the whole list:

- **A call through a port or the container is missing.** Asked who calls
  `NotificationService.mark_all_read`, it listed a test and not the route that
  does. Dependency injection is how this code is wired, so before you change or
  delete something, grep the method name too.
- **`tests NAME` said "no tests found"** for a class two test files use. Grep.
- **`cycles` said none** where deslop-please finds four. Use skill `deslop`.
- **`query "<question>"`** matches words, not meaning. Start from a name.
- It is as old as the last `make graph`.

## Kept out on purpose

- Upstream's own skill (`graphify install`): it installs the newest version
  unpinned, and sends documents to Gemini when `GEMINI_API_KEY` is set.
- Its hooks, which steer every search to the graph: see the list above.
- `graphify extract`, `label`, `add` and the hosted MCP server, which send
  content to a model or a service. `.graphifyignore` keeps documents out.
