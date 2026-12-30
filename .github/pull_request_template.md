## Summary

<!-- What does this PR change and why? Link the phase/issue. -->

## One question, one owner

<!-- The first rule: .claude/rules/00-one-answer-per-question.md. No change of behaviour: write "none". -->

- Business question this answers:
- Its owner (`path::name`):
- Places that answered it, before and after:

## Checklist

- [ ] Conventional Commit title (squash merge)
- [ ] `make ci` passes locally
- [ ] Architecture boundaries respected (`make test-architecture`)
- [ ] New external dependency goes through a port/adapter
- [ ] Versioned artifacts (prompt/tool/graph/policy) bumped when changed
- [ ] Docs updated for architecture-impacting changes, and any deviation recorded in `docs/PLAN.md`
- [ ] Security boundaries have tests (tenant isolation, permissions)
