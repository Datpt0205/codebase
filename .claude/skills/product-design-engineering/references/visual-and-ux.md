# Visual direction and UX of a workflow

## Start from the task, not the layout

Before drawing, write three lines: who (DESIGN.md §1 role), the one question
the first screenful answers (ui-quality.md §2), and the next action. For an
operational screen that is usually: which item is mine, can it move on, what
blocks it. Count the steps of the main path today and after; fewer clicks is
not the goal, fewer decisions the person has to hold in their head is.

## Hierarchy in a dense tool

- One thing leads per screen: the work list, or the decision. Everything
  else is quieter by type weight and colour step, not by size jumps.
- Hierarchy by position and weight first, colour last. Colour is reserved
  for state (status, a machine read, an error) so it keeps its meaning.
- Group by the work, not by the data model: what one person does together sits
  together, even when it comes from three tables.
- Prefer one structured surface (a table with a sticky header, a panel with a
  tinted head) over many cards. Identical cards for unlike things is the
  first sign of a generated layout.
- Numbers right-aligned in tabular figures; identifiers never truncated;
  long Vietnamese names truncated in lists with the full text on hover/tap.

## What reads as generated (avoid unless the brief asks)

Identical rounded cards with one soft shadow; gradient washes; ALL-CAPS
eyebrow labels; "A · B · C" meta strings; an icon in every heading; big-number
KPI tiles; one hue on every surface; a hero on an internal tool; motion on
load; copy that explains the page instead of doing the job.

## Operational and AI states

A DW screen draws: queued, running, waiting for a person, succeeded, failed,
partly done, and stale. It shows where a value came from (the source opens),
how sure the machine is (secondary text, never a check mark), and who acted.
Nothing reads as done before the server confirms. Approval and audit steps
stay even when they add a click.

## Words

Vietnamese, "bạn", outcome-named buttons ("Gửi duyệt", not "OK"), old tone
marks, terms exactly as `CONTEXT.md` spells them, no machine codes, scope
names, ticket numbers or English refusals on screen. An error says what
happened and what to do, in the interface's voice.

## Evidence

Judge with screenshots of the real page at the widths it ships (1440 desk,
992/991 around the drawer switch, 390 phone), with the longest real-shaped
record in it. A visual choice that changes the brand (palette, font) is
proposed on a design canvas and decided by the product's owner, then
recorded in DESIGN.md.
Do not claim user research: a Playwright walk is a simulation.
