---
name: security-owasp
description: Check a feature against the OWASP Top 10 for web applications (2025), for LLM applications (2025) and for agentic applications (2026), with what already covers each item in this repository. Use before a release, for a security report, or when asked for an OWASP scan.
---

# OWASP check

The boundaries and their negative tests are `reviewing-feature-security` and
`reviewing-deployment-security`; the scanners are `make qa-security`
(`quality-engineering`, `references/security.md`). This skill maps them to the
public lists, so a report can say what was covered and what was not.

A scanner finds known-bad dependencies, secrets and code patterns. It does not
find a missing permission check or an agent talked into a wrong action, and
those lead all three lists. Both halves are needed.

## Steps

1. Run `make qa-security` (secrets in the branch's history, code patterns,
   dependencies) and `make qa-db` (tenant isolation, grants). Read the image
   scan in CI's container job: the lane has none. A suite that did not run is
   reported as not run.
2. Fill one row per item: applies or why not; the control and its file; the
   negative test that goes red without it; the result. Items that do not apply
   for one same reason share a row.
3. Probe the local test stack, or the app in process when none runs; never a
   deployed or a customer's. `make qa-api` only reads:
   it finds crashes and wrong shapes, not a missing permission, so each `quyền`
   and `chéo công ty` case needs its own test. `make qa-ai` runs the eval
   datasets: an `AI` case of `test-cases.md` counts once it is in one.
4. Each gap is a ticket with its severity: `critical`, `major` or `minor`, the
   scale of `security-reviewer`. A risk somebody accepts is their row, with a name
   and a date, under "Rủi ro chấp nhận" of the review.

Done when all thirty items are in a row and each control named was opened.

## Web applications, 2025

| Item                                       | Look here first                                                            |
| ------------------------------------------ | -------------------------------------------------------------------------- |
| A01 Broken Access Control (SSRF included)  | RLS and scopes; another tenant's id answers as missing; outbound addresses |
| A02 Security Misconfiguration              | `reviewing-deployment-security`: profile, CORS, API docs, defaults         |
| A03 Software Supply Chain Failures         | pinned versions, lockfiles, dependency audits, image scan, CI actions      |
| A04 Cryptographic Failures                 | TLS at the edge, secrets outside git and logs, hashing                     |
| A05 Injection                              | bound SQL parameters, rendered model text, shell and file names            |
| A06 Insecure Design                        | the plan's failure cases; limits; approval where it matters                |
| A07 Authentication Failures                | token audience and issuer, session end, dev login off when deployed        |
| A08 Software or Data Integrity Failures    | signed or hashed artifacts, webhook signatures, release manifest           |
| A09 Security Logging and Alerting Failures | the audit row in the same transaction; no secret in a log; someone is told |
| A10 Mishandling of Exceptional Conditions  | fails closed; no stack trace to a caller; no half-done effect              |

## LLM applications, 2025

| Item                                   | Look here first                                                     |
| -------------------------------------- | ------------------------------------------------------------------- |
| LLM01 Prompt Injection                 | inputs wrapped as untrusted; the injection cases                    |
| LLM02 Sensitive Information Disclosure | what enters a prompt, a trace, a provider                           |
| LLM03 Supply Chain                     | where the model and its files come from, pinned version             |
| LLM04 Data and Model Poisoning         | who may write knowledge and memory; provenance                      |
| LLM05 Improper Output Handling         | output validated into a schema; never run or rendered raw           |
| LLM06 Excessive Agency                 | the tool list and scopes of each worker; approval by effect         |
| LLM07 System Prompt Leakage            | nothing secret in a prompt                                          |
| LLM08 Vector and Embedding Weaknesses  | tenant and access filters injected by the backend                   |
| LLM09 Misinformation                   | evidence shown, "không rõ" allowed, checked before a person sees it |
| LLM10 Unbounded Consumption            | budget per run, quota per tenant, step limit                        |

## Agentic applications, 2026

| Item                                       | Look here first                                                      |
| ------------------------------------------ | -------------------------------------------------------------------- |
| ASI01 Agent Goal Hijack                    | instructions inside mail, files and web pages do not change the task |
| ASI02 Tool Misuse and Exploitation         | arguments validated; the executor authorises, not the prompt         |
| ASI03 Identity and Privilege Abuse         | acts with the verified user's rights, or as a named system actor     |
| ASI04 Agentic Supply Chain Vulnerabilities | MCP servers, plugins and skills pinned and read before use           |
| ASI05 Unexpected Code Execution (RCE)      | generated code and customer files only in the sandbox                |
| ASI06 Memory and Context Poisoning         | memory writes reviewed or evidenced; can be traced and deleted       |
| ASI07 Insecure Inter-Agent Communication   | one agent's output is untrusted input to the next                    |
| ASI08 Cascading Failures                   | step, time and money limits; a stop button; idempotent retries       |
| ASI09 Human-Agent Trust Exploitation       | the approver sees the evidence and the effect, not only a summary    |
| ASI10 Rogue Agents                         | audit of every effect; a switch that stops a worker at once          |

The agents that BUILD the product are in scope too: they read untrusted files
and hold a shell. Keep customer secrets out of their reach, and leave pushes,
deploys and gates to people.

Lists: owasp.org/Top10/2025, genai.owasp.org. Names checked 2026-12-28; look
again before a report that quotes them.
