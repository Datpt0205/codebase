import { readFileSync, readdirSync, statSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";
import { describe, expect, it } from "vitest";

/**
 * Colour, type and radius have one owner, the antd theme in `@dw/ui`
 * (CLAUDE.md "Web UI", DESIGN.md "Tokens"). A screen reads `theme.useToken()`,
 * an `--ant-*` variable or a Tailwind name that `globals.css` maps to one; it
 * never writes the value itself, because a value written twice drifts the day
 * the theme changes (failure-modes.md #2) and a re-theme then misses it.
 *
 * This reads every source of the web app and of `@dw/ui` and fails on:
 * - a colour literal (`#0066cc`, `rgb(…)`, `rgba(…)`, `hsl(…)`),
 * - a type or radius number in a style object (`fontSize: 12`,
 *   `borderRadius: "6px"`, `fontWeight: 600`, `lineHeight`, `letterSpacing`),
 * - a Tailwind arbitrary value that carries one (`text-[13px]`, `bg-[#fff]`,
 *   `rounded-[10px]`, `shadow-[…]`).
 *
 * The theme's own files define the values and are exempt. What was already
 * there on 2026-12-07 is `BASELINE`, each with its count: the count may only
 * fall. A file whose count falls must lower its entry, so the list never
 * hides room for a new literal.
 */

const WEB = resolve(__dirname, "../..");
const UI_SRC = resolve(WEB, "../../packages/typescript/ui/src");
const ROOTS = [
  join(WEB, "app"),
  join(WEB, "components"),
  join(WEB, "lib"),
  UI_SRC,
];

/** Where the values are defined, paths from `apps/web`. */
const OWNERS = new Set([
  "../../packages/typescript/ui/src/theme.ts",
  "../../packages/typescript/ui/src/theme-class.ts",
]);

/**
 * Literals that predate this check, with how many each file
 * holds. Almost all are Tailwind's `text-xs` (12 px, the theme's
 * `fontSizeSM` by value but not by owner). The fix is one change, not
 * fourteen: map Tailwind's text scale to the theme in `globals.css`
 * (`--text-xs: var(--ant-font-size-sm)` and a 13 px body step), after which
 * these read the theme and their entries go. The markdown renderer also
 * sizes an answer in px, never under ui-quality.md's 12 px floor.
 */
const BASELINE: Record<string, number> = {
  "app/admin/hierarchy/page.tsx": 2,
  "app/admin/settings/page.tsx": 1,
  "app/admin/workspaces/page.tsx": 1,
  "app/audit/page.tsx": 1,
  "app/dev-login/page.tsx": 1,
  "app/integrations/page.tsx": 2,
  "app/knowledge/page.tsx": 1,
  "app/memory/page.tsx": 3,
  "app/platform/page.tsx": 3,
  "components/admin/members-manager.tsx": 2,
  "components/email-picker.tsx": 1,
  "components/login-screen.tsx": 1,
  "components/markdown-answer.tsx": 12,
  "components/platform/support-console.tsx": 3,
};

const COLOUR =
  /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b|\b(?:rgba?|hsla?)\(/g;
const STYLE_NUMBER =
  /\b(?:fontSize|fontWeight|lineHeight|letterSpacing|borderRadius)\s*:\s*(?:-?\d|["'`]-?[\d.]+(?:px|rem|em|%)?["'`])/g;
const TAILWIND_ARBITRARY =
  /\b(?:text|bg|border|ring|outline|fill|stroke|rounded(?:-[a-z]+)?|shadow|font|leading|tracking|from|via|to|decoration|accent|caret)-\[[^\]\s]+\]/g;
/** Tailwind's own palette: a second set of colours beside the theme's. */
const TAILWIND_PALETTE =
  /\b(?:bg|text|border|ring|outline|fill|stroke|from|via|to|divide|placeholder|decoration)-(?:white|black|slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)(?:-\d{2,3})?(?:\/\d+)?\b/g;
/** Tailwind's own type scale (14/12/16 px), not the theme's 13/12 (ui-quality.md section 1). */
const TAILWIND_TYPE =
  /(?<![\w-])(?:text-(?:xs|sm|base|lg|xl|[2-9]xl)|font-(?:thin|extralight|light|normal|medium|semibold|bold|extrabold|black))(?![\w-])/g;
/** An easing curve: motion is antd's, timed by the theme's `motion*` tokens. */
const EASING = /\bcubic-bezier\(/g;

/** Comments are prose about values (`#1f9d4c is 2.96:1`), not values. */
function withoutComments(text: string): string {
  return text
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:"'`])\/\/[^\n]*/g, "$1");
}

/**
 * Type sizes a class writes under 12 px, the smallest ui-quality.md allows. An
 * `em` size is refused under 1: it is a share of its parent's 12 or 13 px.
 */
export function tooSmallText(text: string): string[] {
  return [...withoutComments(text).matchAll(/\btext-\[([\d.]+)(px|r?em)\]/g)]
    .filter(([, size, unit]) => {
      if (unit === "em") return Number(size) < 1;
      return Number(size) * (unit === "rem" ? 16 : 1) < 12;
    })
    .map((match) => match[0]);
}

/** A colour hex in code is a quoted value; `href="#a1"` style anchors are rare
 * enough that a hit there is worth the reviewer's look. */
export function designLiterals(text: string): string[] {
  const code = withoutComments(text);
  return [
    ...code.matchAll(COLOUR),
    ...code.matchAll(STYLE_NUMBER),
    ...code.matchAll(TAILWIND_ARBITRARY),
    ...code.matchAll(TAILWIND_PALETTE),
    ...code.matchAll(TAILWIND_TYPE),
    ...code.matchAll(EASING),
  ].map((match) => match[0]);
}

function sources(root: string): string[] {
  const found: string[] = [];
  const walk = (dir: string) => {
    for (const name of readdirSync(dir)) {
      if (
        name === "node_modules" ||
        name === "__tests__" ||
        name.startsWith(".")
      ) {
        continue;
      }
      const path = join(dir, name);
      if (statSync(path).isDirectory()) walk(path);
      else if (/\.(ts|tsx|css)$/.test(name) && !/\.test\.tsx?$/.test(name)) {
        found.push(path);
      }
    }
  };
  walk(root);
  return found;
}

function fromWeb(path: string): string {
  return relative(WEB, path).split(sep).join("/");
}

describe("design literals", () => {
  it("finds what it is meant to find, and not prose or preset names", () => {
    expect(designLiterals('const c = "#0066cc";')).toEqual(["#0066cc"]);
    expect(designLiterals("background: rgba(0, 0, 0, 0.1)")).toEqual(["rgba("]);
    expect(designLiterals("<b style={{ fontSize: 12 }}>")).toEqual([
      "fontSize: 1",
    ]);
    expect(designLiterals('{ borderRadius: "6px" }')).toHaveLength(1);
    expect(designLiterals('className="text-[13px] rounded-[10px]"')).toEqual([
      "text-[13px]",
      "rounded-[10px]",
    ]);
    expect(designLiterals('className="bg-[#fff]"')).toContain("bg-[#fff]");
    expect(designLiterals('className="bg-slate-100 text-white"')).toEqual([
      "bg-slate-100",
      "text-white",
    ]);
    expect(designLiterals('className="text-sm font-semibold"')).toEqual([
      "text-sm",
      "font-semibold",
    ]);
    expect(designLiterals("ease: cubic-bezier(.2,0,0,1)")).toEqual([
      "cubic-bezier(",
    ]);
    // Not values: a comment, an antd preset colour name, a token read, a
    // keyword, a Tailwind name the theme maps.
    expect(designLiterals("// #1f9d4c is 2.96:1 on its tint")).toEqual([]);
    expect(designLiterals("/* rgba(0,0,0,.1) */")).toEqual([]);
    expect(designLiterals('{ color: "processing" }')).toEqual([]);
    expect(designLiterals("{ fontSize: token.fontSizeSM }")).toEqual([]);
    expect(designLiterals('{ boxShadow: "none" }')).toEqual([]);
    expect(
      designLiterals(
        'className="text-foreground text-muted-foreground text-success-text grid-cols-[1fr_auto]"',
      ),
    ).toEqual([]);
    expect(designLiterals('const url = "https://example.test/#top";')).toEqual(
      [],
    );
  });

  it("no text is under 12 px", () => {
    expect(
      tooSmallText('className="text-[11.5px] text-[0.92em] text-[0.7rem]"'),
    ).toEqual(["text-[11.5px]", "text-[0.92em]", "text-[0.7rem]"]);
    expect(tooSmallText('className="text-[12px] text-[1em]"')).toEqual([]);
    const small = ROOTS.flatMap(sources).flatMap((path) =>
      tooSmallText(readFileSync(path, "utf8")).map(
        (hit) => `${fromWeb(path)}: ${hit}`,
      ),
    );
    expect(small).toEqual([]);
  });

  it("no screen writes a colour, type or radius value the theme owns", () => {
    const counts = new Map<string, string[]>();
    for (const root of ROOTS) {
      for (const path of sources(root)) {
        const file = fromWeb(path);
        if (OWNERS.has(file)) continue;
        const hits = designLiterals(readFileSync(path, "utf8"));
        if (hits.length) counts.set(file, hits);
      }
    }
    const over = [...counts]
      .filter(([file, hits]) => hits.length > (BASELINE[file] ?? 0))
      .map(([file, hits]) => `${file}: ${hits.join(", ")}`);
    expect(over, "read the value from the theme (DESIGN.md, Tokens)").toEqual(
      [],
    );
    // The list only shrinks: an entry above what its file now holds is room
    // for a new literal nobody decided.
    const stale = Object.entries(BASELINE)
      .filter(([file, allowed]) => (counts.get(file)?.length ?? 0) < allowed)
      .map(
        ([file, allowed]) =>
          `${file}: ${counts.get(file)?.length ?? 0} < ${allowed}`,
      );
    expect(stale, "lower BASELINE to what the file holds").toEqual([]);
  });
});
