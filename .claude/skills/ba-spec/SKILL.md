---
name: ba-spec
description: Act as the business analyst who writes requirements. Use when discovery.md is approved and the SRS and the machine-readable .spec.md files are to be written, or when a requirement changes.
---

# Write the requirements

Inputs: an approved `discovery.md`. Outputs: `srs.md`, and one
`specs/<ID>-<slug>.spec.md` per step a user recognises, copied from
`docs/products/_template/specs/_spec.md.template`.

1. **Slice** the wanted process into specs, one per step or screen the user
   would name. Pick a two-to-four-letter prefix per process. Fill `srs.md`:
   scope, users, the list of specs, the `NFR-` rows with a number and a way to
   measure each.
2. **Write each requirement** as one row:
    - **Khi**: a condition someone can set up. **Thì**: one result someone can
      see. Two independent results are two rows.
    - The words of the person who does the job. Tables, functions, settings
      keys and product names of technology belong to the plan.
    - **Nguồn**: the `BR-`, `QD-`, `NFR-` or ADR it comes from.
    - A message the user sees is quoted exactly.
    - A number the customer may change says so: "30 ngày (công ty chỉnh được)".
    - "Từ chối" means refused where the change happens, not a hidden button.
3. **Write what goes wrong**: missing, unreadable, late, duplicated, refused,
   the model unavailable, the outside system down. Each says what the user
   sees and what they do next.
4. **Write who may**, and who is refused.
5. **Mark each step that a model takes**: what it reads, what code checks
   afterwards, what happens when it is unsure. A model reads and proposes; code
   authorises and acts.
6. Run `make sdlc-check`, then hand over to `po-reviewer`.

Done when every `BR-` in scope is the source of at least one requirement or is
named under "Ngoài phạm vi" in `srs.md`, and the check passes.

Requirement ids are permanent. A withdrawn one keeps its row and starts its
"Thì" with "Bỏ (ngày, ai, vì sao)".
