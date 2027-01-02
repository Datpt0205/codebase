# For any coding agent

Codex, Cursor, Copilot, Gemini CLI and others: this repository's instructions
live in Claude Code's folders, as plain Markdown. Nothing needs installing to
follow them. This page only says where they are.

1. Read `CLAUDE.md`, the architecture of record. It outranks everything below.
2. Read `.claude/rules/*.md`. A rule with `paths:` at its top applies to those
   files only; the others apply to every change.
3. Before you write, change or review code, follow
   `.claude/skills/karpathy-guidelines/SKILL.md`: say what you assume, write the
   least code that solves it, touch only what you must, prove it works. Where it
   disagrees with `CLAUDE.md` or a rule, they win: "no abstractions" never
   removes a port or a layer.
4. For a task a skill covers, open `.claude/skills/<name>/SKILL.md` and follow
   it. The `description` at its top says when. Two are commands anyone can run:
    - `make graph`: a local map of the code (`graphify`).
    - `make slop`: what your change adds to sloppy structure (`deslop`). Run it
      before you finish a change to code.

`.claude/hooks/` run only in Claude Code. In another tool, run `make lint
typecheck test-unit test-architecture` yourself before a commit.
