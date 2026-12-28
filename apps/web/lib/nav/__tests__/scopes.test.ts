import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { scopeLabel } from "../scopes";

const ROOT = resolve(__dirname, "../../../../..");

/** The scopes the platform's reference data grants (`platform.roles`). */
function seededScopes(): string[] {
  const sql = readFileSync(
    resolve(ROOT, "db/migrations/sql/0001_platform_reference.sql"),
    "utf8",
  );
  const start = sql.indexOf("INSERT INTO platform.roles");
  expect(start).toBeGreaterThanOrEqual(0);
  const block = sql.slice(start, sql.indexOf(";", start));
  return [
    ...new Set([...block.matchAll(/"([a-z_.]+)"/g)].map((m) => m[1]!)),
  ].filter((scope) => !WITHDRAWN.has(scope));
}

/** Seeded by the immutable baseline and taken away by a later revision, so
 * no role holds them and no screen names them. */
const WITHDRAWN = new Set([
  // c08117bc621b: member feedback and its inbox are gone.
  "feedback.inbox",
]);

describe("scope labels", () => {
  it("names every scope the platform seeds, never by its code", () => {
    const scopes = seededScopes();
    expect(scopes).toContain("approvals.decide");
    for (const scope of scopes)
      expect(scopeLabel(scope), scope).not.toBe(scope);
  });

  it("shows a scope it does not name as its code", () => {
    expect(scopeLabel("xx.unlisted")).toBe("xx.unlisted");
  });
});
