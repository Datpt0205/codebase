# Technology follows the customer

The practice is the process, the gates and the trust boundaries. Models,
harnesses, SDKs and integration styles are parts, chosen per customer. A
choice made for one customer is evidence for the next one, not its answer.

## Ask first

| Question                                                                                                   | Why it decides                                  |
| ---------------------------------------------------------------------------------------------------------- | ----------------------------------------------- |
| Where may data go: on-premises, a named cloud, anywhere?                                                   | rules models and hosts out before anything else |
| Which models does the customer already run or pay for? Name, version, context length, tool calling, vision | the harness is chosen to fit the model          |
| Does each system of record have an API, and will its owner open it?                                        | integration style, below                        |
| Who approves a new connection, and how long does it take?                                                  | often the longest item in the plan              |
| Hardware, or budget per month? Requests at the busiest hour?                                               | model size and queueing                         |
| Who runs it after handover, and what do they already know?                                                 | stack and operations                            |
| What is forbidden by policy (automation of a user session, screenshots, outbound mail)?                    | rules styles out                                |

## Integration style, in order of preference

| Style                                                 | Choose when                                                    | Price                                                                                                                                                                                    |
| ----------------------------------------------------- | -------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| The system's own API                                  | it exists and its owner opens it                               | access approval; versions to follow                                                                                                                                                      |
| Database, read-only view or a gateway over procedures | on-premises, no API, the owner agrees                          | coupled to their schema; read their triggers and jobs before trusting a write                                                                                                            |
| File or mail exchange                                 | the parties already work that way                              | delay; formats drift; duplicates                                                                                                                                                         |
| Computer use, on a real screen                        | no API and no way to get one, or the owner refuses to open one | slowest; breaks when a screen changes; needs its own least-privilege account, a step limit, a screenshot per step, read-back after each write, and a person before anything irreversible |

Mix them: read through one, write through another. Whatever the style, it is
an adapter behind the same port, so a customer who later opens an API changes
one file.

## Model and harness

1. List the candidates the environment allows.
2. Take ten to thirty real-shaped cases from the specs, fictional data, with
   the injection and missing-evidence cases.
3. Run each model in the harness built or tuned for it, and in the platform's
   default runtime. Compare: right answers, refusals that should happen, time
   per case, cost per case, failures in tool calls.
4. Take the cheapest that passes. Write the numbers and date in the plan.

| Situation                                         | Start from                                                                              |
| ------------------------------------------------- | --------------------------------------------------------------------------------------- |
| Known steps, some read by a model                 | the platform's graph runtime: checkpoints, approval and audit are built in              |
| Open-ended work over files or a screen            | an agent harness fitted to the model, inside the sandbox, called as one step of a graph |
| The customer standardised on a vendor's agent SDK | that SDK behind the platform's port                                                     |
| One reading or one classification                 | a single model call with a schema                                                       |

Effects always go back through the platform's tool executor: a harness never
holds the credential that writes to a system of record.

## Fast or stable

Prefer fast where a mistake is cheap and visible: drafts, internal screens,
reading with a person checking. Prefer stable where it is not: money, a
contract, mail to outsiders, a system of record, tenant isolation.
