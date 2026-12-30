---
name: qa-test-design
description: Act as the tester who designs test cases from approved specs before the code exists. Use to write or extend test-cases.md. Running suites and reporting results is the quality-engineering skill.
---

# Design the test cases

Output: `docs/products/<product>/test-cases.md`. Work from the specs alone:
a case written from the code repeats the code's mistake.

For each requirement ask which of these it can fail by, and write a row for
each that applies:

| Loại         | Asks                                                                                  |
| ------------ | ------------------------------------------------------------------------------------- |
| đúng         | the plain case, with the example from its `BR-`                                       |
| biên         | at, just below and just above every number and date; empty; the most rows expected    |
| sai          | missing, unreadable, duplicated, out of order, the outside system down, pressed twice |
| quyền        | the wrong role, refused by the server and not by a hidden button                      |
| chéo công ty | another tenant's id answers as if it did not exist                                    |
| AI           | instructions hidden in the input, no evidence, two readings possible, the model down  |

Where people write to the worker, by mail or chat, at least one `AI` case per
flow is written as they really write: the request arrives in the third
message, is corrected halfway, answers a question with a question, or names
another case in passing. Straight-line input passes everything and proves
little.

For every flow, one case walks it whole, from what arrives to what the last
person sees, and checks at each step that the page, the list and the reminder
name the same next step and the same person.

- **Kết quả mong đợi** is what a person or a query sees, with the value.
- **Cách chạy** starts as `chưa`. Automate at the lowest level that can see the
  failure: a rule in a unit test, a policy of the database in an integration
  test, a flow in the browser, a model's reading in an eval. `tay` is for what
  only a person can judge, and has a UAT row.
- Fictional data only.

Done when every requirement has a case, every refusal in "Quyền" has a
`quyền` case, every step a model takes has the four `AI` cases, and
`make sdlc-check` passes.
