# AI-SDLC: one person, a team of agents

**State (2026-12-28):** the process, its skills, judges, templates, check and
worked example exist (ADR 0038, Proposed). Tested: the check
(`apps/api/tests/unit/test_sdlc.py`; 17 guards broken one by one, each turned a
test red). Tried once each, on a copy of the example with six planted faults:
`po-reviewer` (4 of 4 found) and `tech-lead` (2 of 2), a small-model run; they
also found real gaps in the example, since fixed. Not tried: the maker skills,
`spec-verifier`, `security-reviewer`, anything on a real product.

## Next

1. The first product runs steps 1 to 3 for real, and `sdlc-retro` corrects the
   skills from what happened.
2. Measure per product: days per step, findings per judge that were right,
   defects that reached the customer. Without these nobody can say the process
   is faster.

## Decisions owed

- ADR 0038: accept, or say what to change.
- Whether a product's `docs/products/<name>/` may live in this public
  repository. Until answered, a customer's record lives in that product's own
  private repository.

## Slice log

- 2026-12-28: rule, 12 skills, 4 judges, templates, `scripts/sdlc.py`, guides.
