import { expect, test } from "@playwright/test";
import { NAV_ITEMS } from "../lib/nav/registry";
import { signIn } from "./dev-login";

/**
 * axe-core on every page of the menu, rendered in a browser, as the personas
 * see them (DESIGN.md "Accessibility"; ui-quality.md section 12). Where
 * `components/__tests__/a11y-shared.test.tsx` checks the shared pieces
 * without a layout, this one has one: colour contrast as rendered, landmarks
 * of the whole page, names of every control a screen adds.
 *
 * It fails on axe's serious and critical findings under WCAG 2.2 A/AA.
 * Moderate and minor ones are attached to the report, not failed on, until a
 * person has looked at them: an axe pass is not WCAG conformance (keyboard,
 * screen reader, reflow and target size by hand are still owed).
 *
 * The engine is the pinned `axe-core` of the unit test, injected into the
 * page, so one version decides both. Needs the stack and the seed, like the
 * other specs (`make test-web`).
 */

// Playwright loads specs as CommonJS, so `require.resolve` (not import.meta).
const AXE = require.resolve("axe-core/axe.min.js");
const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];
const FAILING = new Set(["serious", "critical"]);

// The platform admin (every page) and the director (a tenant's widest role).
const PERSONAS = (process.env.DW_A11Y_AS ?? "dev|chi.le,dev|giang.do")
  .split(",")
  .map((subject) => subject.trim())
  .filter(Boolean);

type Finding = {
  id: string;
  impact: string | null;
  help: string;
  targets: string[];
};

/**
 * Serious findings that predate this check. They are defects with an owner
 * (`docs/quality-engineering/defects.yaml`), not accepted risk: the run
 * attaches them as `axe-known.json` so they stay visible, and fails on
 * anything else. Fixing one means deleting its entry.
 *
 * Two defects are theme-wide, so they are known by what they hit, not by
 * page (ui-quality.md section 12 names both traps):
 * - antd `type="secondary"` text, Select placeholders and a table's empty
 *   row (its colspan cell) are under 4.5:1 on the page grey;
 * - antd's preset status tags (`<Tag color="processing">` and kin) draw the
 *   status colour as text on its tint (`/audit`, `/admin/settings`,
 *   `/admin/separation-of-duties` and `/platform` use presets).
 * Which pages show them depends on the data on screen when axe runs, so a
 * page list would chase them. A
 * contrast finding is known only when every element it names is one of
 * those; any other element failing contrast still fails the run.
 */
const KNOWN_CONTRAST = new RegExp(
  [
    String.raw`\.ant-typography-secondary`,
    String.raw`\.ant-select-placeholder`,
    String.raw`\.ant-table-expanded-row-fixed`,
    String.raw`\.ant-table-cell\[colspan`,
    String.raw`\.ant-tag-(?:processing|success|warning|error|default)`,
  ].join("|"),
);

/** Defects of one page: page → axe rule. */
const KNOWN_ON_PAGE: Record<string, string[]> = {
  // Preset tags of several colours (`color="processing"`, "cyan", …): the
  // page's event-label table uses antd presets.
  "/audit": ["color-contrast"],
};

function isKnown(href: string, finding: Finding): boolean {
  if (KNOWN_ON_PAGE[href]?.includes(finding.id)) return true;
  return (
    finding.id === "color-contrast" &&
    finding.targets.length > 0 &&
    finding.targets.every((target) => KNOWN_CONTRAST.test(target))
  );
}

// axe needs no service worker, and one that sets the app badge crashes
// Playwright's headless shell ("Target crashed").
test.use({ serviceWorkers: "block" });

for (const subject of PERSONAS) {
  test(`axe on every menu page as ${subject}`, async ({ page }, testInfo) => {
    // A cold `next dev` compiles each page on its first visit: 20 s a page
    // ran out before the last page on a laptop.
    test.setTimeout(60_000 + NAV_ITEMS.length * 40_000);
    await signIn(page, subject);
    const failing: string[] = [];
    const known: string[] = [];
    const advisory: Record<string, Finding[]> = {};
    for (const item of NAV_ITEMS) {
      await test.step(item.href, async () => {
        await page.goto(item.href);
        await page
          .waitForLoadState("networkidle", { timeout: 15_000 })
          .catch(() => undefined);
        await page.addScriptTag({ path: AXE });
        const found: Finding[] = await page.evaluate(async (tags) => {
          const axe = (window as unknown as { axe: typeof import("axe-core") })
            .axe;
          const result = await axe.run(document, {
            runOnly: { type: "tag", values: tags },
          });
          return result.violations.map((v) => ({
            id: v.id,
            impact: v.impact ?? null,
            help: v.help,
            targets: v.nodes.map((n) => n.target.join(" ")),
          }));
        }, WCAG);
        for (const finding of found) {
          if (FAILING.has(finding.impact ?? "")) {
            const line = `${item.href} ${finding.id} (${finding.impact}): ${finding.help} @ ${finding.targets.slice(0, 5).join(" | ")}`;
            (isKnown(item.href, finding) ? known : failing).push(line);
          } else {
            (advisory[item.href] ??= []).push(finding);
          }
        }
      });
    }
    await testInfo.attach("axe-known.json", {
      body: JSON.stringify(known, null, 2),
      contentType: "application/json",
    });
    await testInfo.attach("axe-advisory.json", {
      body: JSON.stringify(advisory, null, 2),
      contentType: "application/json",
    });
    expect(failing, "new axe serious/critical findings (not in KNOWN)").toEqual(
      [],
    );
  });
}
