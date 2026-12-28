---
name: llm-transformation
description: Move a step that code decides by rules (a regex parser, a keyword list, a number cut from a string and compared) to a model that reads and judges, and remove the rule. Use when a rule misreads real input, or when asked to let the model read instead of code. Not for anything that authorises, approves, spends, writes to a system of record or scopes a tenant.
---

# A rule that reads becomes a model that reads

Where code reads what a person wrote and judges it, the model does that and
the rule goes. "Model first, rule behind it" is two answers to one question
(`failure-modes.md` #2), and the rule is the one that fails on input nobody
formatted for it.

| Code that                    | Example                                                                         | Afterwards                          |
| ---------------------------- | ------------------------------------------------------------------------------- | ----------------------------------- |
| **reads or judges** words    | cell splitting, "4 tấn" compared with "500 kg" as 4 < 500, a keyword list       | removed, with its helpers and tests |
| **keeps** the model's answer | the schema; an id must be one the case knows; a quoted span must be in the text | stays, and is written first         |
| **decides an effect**        | authorisation, approval, budget, a write, tenant scope                          | never moves: stop and say so        |

A number that goes on a document is read by code from the span the model
copied, never taken as the model's own number.

## Answer first, in your reply

1. What does the rule decide, and who reads its result? Search every caller.
2. Is it a reading or an effect?
3. With no model answer, who does the step by hand? There is no rule to fall
   back to.
4. Does the same rule live elsewhere? Move both or say which stays and why.

Say the cost too: seconds instead of microseconds, so judge once when the text
arrives and store it; and the step waits for a person when the model is down.

## Steps

1. The answer's schema: closed choices, bounded lists, and a field for "cannot
   tell".
2. A new prompt version, input wrapped as untrusted, asking for the words it
   judged from.
3. The keeper: refuses an answer that contradicts itself, a quote the text
   does not hold, an unknown id. Unit-test it with a stand-in model.
4. Remove the rule, its helpers and its tests; search for the names.
5. The screen says the model read it and a person checks; when unread, what the
   person does.
6. The eval set: the input that broke the rule, an injection, missing evidence.
7. `make release-manifest`.

Done when the removed names are gone, the path with no model was exercised, a
live call was made or reported as not made, and the injection case passes.
