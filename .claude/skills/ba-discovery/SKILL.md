---
name: ba-discovery
description: Act as the business analyst who surveys a customer's process. Use with interview notes, transcripts, recordings, forms or procedure documents, or to prepare the questions for a customer meeting; writes discovery.md with the workflow, sourced rules and open questions.
---

# Survey the process

Output: `docs/products/<product>/discovery.md`. Its reader is a person at the
customer who has never seen this repository.

1. **Read everything given**, whole. List each document with its date. Where
   two disagree, both sides go to a `CH-` question; the newer one is not
   automatically right. Start from `presale.md` when there is one: its
   variants and unknowns are your first questions. Real customer files stay
   outside git, and nothing of a customer is ever written in the public
   codebase (`scripts/check_public_repo.py`), only in their private repository.
2. **Look before you ask.** Where you may read the system of record or an
   export of it, measure how people really fill it in: counts, the usual
   shapes, the odd ones. A question the documents or the data answer is not
   asked; one they leave open is asked with the count beside it. An empty
   screen means no data on that date: keep its step and note the date.
3. **Lay it on a known shape**:
   [references/workflow-patterns.md](references/workflow-patterns.md) lists
   the steps such work usually has and what was forgotten before. Each step
   the customer did not mention is a question, never an assumption.
4. **Draw how it works today** as Mermaid, then walk one real case through it,
   start to end. Done when every step names who does it, on which system, what
   comes in and what goes out, and every branch ends somewhere.
5. **Hunt the exceptions.** For each step ask: what if it is missing, late,
   duplicated, wrong, changed after approval, or cancelled? What happens when
   the person is away? Exceptions are where the work is.
6. **Write the rules** as `BR-` rows: one rule, an example with numbers, a
   source a stranger can open (document and page, or person and date). What
   nobody said is a `CH-` question with who can answer it.
7. **Draw how it should work**, each step marked: the worker does it, the
   worker prepares and a person decides, or a person does it. A step that
   sends, pays, signs or writes to a system of record starts as "a person
   decides". Settle these marks early, with the people who do the job, as
   `QD-` rows: they change more often than the process, so each is built as a
   switch.
8. **Interview the person** with the `grilling` skill on what is still open,
   one question at a time, each with your recommended answer. For questions
   only the customer can answer, write a questionnaire: at most ten, in their
   words, the blocking ones first. A request to the customer's side (access,
   files, an API) says what is needed, one line each; how is theirs.
9. **Name the terms.** Call `domain-modeling` for the glossary. A word two
   departments use differently is two terms.

Done when every step of both diagrams traces to a source or a `CH-`, every
`CH-` says whether it blocks, and the person confirmed the file.

What people describe is the procedure; what they do is the process. Ask for
the last three real cases and compare.
