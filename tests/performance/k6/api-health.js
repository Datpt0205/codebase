// k6 smoke load for `scripts/qa.py` suite `perf-api` (opt-in QA_PERF=1).
// Only against an isolated stack the tester started (the harness refuses any
// other host). Unauthenticated health and readiness only: a first baseline,
// not a load test of a business flow. Thresholds are PROVISIONAL, set from
// the first observed runs; tighten after three runs on the same target.
import http from "k6/http";
import { check, sleep } from "k6";

const TARGET = __ENV.TARGET;

export const options = {
  vus: 2,
  duration: "30s",
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<500"],
    checks: ["rate>0.99"],
  },
};

export default function () {
  for (const path of ["/api/v1/health", "/api/v1/ready"]) {
    const res = http.get(`${TARGET}${path}`, { tags: { route: path } });
    check(res, { [`${path} 200`]: (r) => r.status === 200 });
  }
  sleep(1);
}
