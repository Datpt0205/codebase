---
name: ux-brief
description: Act as the UX/UI designer who turns approved specs into screens before any code. Use to map screens, states and wording into ux.md, prototype a hard screen, or propose a design-token change.
---

# Brief the screens

Output: `docs/products/<product>/ux.md`. Building the screens later follows
`product-design-engineering`; this skill decides what they are.

1. **Read** `DESIGN.md`, `.claude/rules/ui-quality.md` and the approved specs.
2. **Map** every spec to a screen or to "no screen". One main job per screen,
   one main button. A role opens the product on the work waiting for it.
3. **Write each screen's states**: loading, empty, error, no permission,
   waiting (on whom, where), done. Empty is a normal day, so say what comes
   next.
   Show what the person acts on; the explanation and the detail open on a
   click. A wait names who has it and on which screen. Ids and codes stay in
   the log.
4. **Show the worker's reading as a proposal**: the value, where it was read
   from, and how sure. A person tells it from a checked fact at a glance.
5. **Reuse first**: `@dw/ui`, then `antd`. All products share one theme, one
   shell and one set of words for the same thing, so two workers on one
   customer look like one product. A colour, size or radius is a token in the
   theme; a new token is a decision in `DESIGN.md`.
6. **Prototype** the one screen most likely to be wrong with the `prototype`
   skill, and put it before the person who will use it.

Done when every requirement a user can see has a screen and a state in
`ux.md`, and the person has looked at the prototype.
