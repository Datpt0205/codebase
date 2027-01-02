---
name: deslop
description: Check what a change adds to the sloppy structure of the code - one more copy of a calculation that already has a name, modules that use each other in a circle, a class's fields read from outside it, a test that waits on the clock. Use before finishing a change to Python or TypeScript code, and when asked to clean up or "deslop".
---

# deslop: what this change made worse

[deslop-please](https://github.com/deterministic-machines/deslop-please) (MIT,
pinned at 0.4.0 by checksum) follows "deep modules, narrow interfaces".
`scripts/check_slop.py` runs it on the base and on the working tree and prints
only what the change added, so old debt never hides a new copy.

    make slop                     # against origin/main; BASE=<ref> for another

Exit 0: nothing added. 1: something added. 2: it did not run, never a pass.

On Windows there is no released binary: with Docker running the script uses
the Linux one in a container without network; without Docker it exits 2.

## Reading a finding

Fix the cause, never the line: do not rename, reorder or split an expression
to make it stop matching.

| Finding          | Ask                                                                                                                                 |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| `repeated-logic` | Which business question is this, and who owns it (`.claude/rules/00-one-answer-per-question.md`)? Call the owner; do not add a copy |
| `module-cycle`   | Which of the two is the lower layer? Move what both need there                                                                      |
| `tangle`         | The same, between a module and its child                                                                                            |
| `field-leak`     | What does the caller want done with the field? Put that on the class                                                                |
| `shallow-module` | What can stop being public?                                                                                                         |
| `time-in-test`   | What is the test waiting for? Wait for that, or pass the clock in                                                                   |

A finding can be right about the code and wrong for this repository: a fixed
`datetime.now` in a test's data, a plain session block every repository repeats,
two contexts or the API and the worker kept apart on purpose. Say so in the pull
request and leave it. CLAUDE.md's boundaries win: never join two contexts to
remove a copy; move it to common code or keep both.

It is not a CI gate. File length and directory width are left to
`scripts/check_structure.py`, which is.
