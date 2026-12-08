# Integration, reliability, performance

## Integration and reliability (existing suites)

| Property                                                 | Where                                                                            |
| -------------------------------------------------------- | -------------------------------------------------------------------------------- |
| outbox drains once, idempotent consumers                 | `dw_platform/tests/integration/test_outbox_drain.py`                             |
| HTTP idempotency keys (reuse refused with a new payload) | `test_http_idempotency.py`, `apps/api/tests/unit/test_idempotency_dependency.py` |
| checkpoint and resume of an approved run                 | `dw_agent_runtime/tests/integration`                                             |
| partitions created with RLS and the audit revoke         | `platform.ensure_time_partitions` tests                                          |
| worker lanes register and reap                           | `apps/worker/tests`                                                              |

They run in `py-integration-all`. A retry test asserts the effect happened
once (row count, outbox state), not that the call returned.

## Performance

- `perf-api` (opt-in `QA_PERF=1`): k6 (`grafana/k6:1.8.3`, Docker) runs
  `tests/performance/k6/api-health.js`, 2 virtual users for 30 s on
  `/api/v1/health` and `/api/v1/ready`. Thresholds (provisional, from the
  first observed baseline; tighten after three runs): error rate below 1 %,
  p95 below 500 ms.
- Target: `QA_PERF_TARGET`, only `localhost` or `127.0.0.1` (`PERF_HOSTS`,
  a stack the tester started). Never production, never a customer's UAT;
  anything else is BLOCKED by the harness.
- Not done: authenticated read load, the agent loop under concurrency, a
  soak. Each needs an isolated stack with fictional data first.

## Laptop vs server

A laptop with other work on it runs single files and the light lanes.
`full`, `release`, `py-unit-all`, `py-integration-all`, semgrep over the tree
and any load go to a server, in a separate directory and compose project,
without touching the CI runner's containers. When the server is
unreachable those suites are BLOCKED with the reason.
