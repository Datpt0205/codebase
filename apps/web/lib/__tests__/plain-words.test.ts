import { readFileSync, readdirSync } from "node:fs";
import { join, relative, resolve, sep } from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

/**
 * A screen says "không gian làm việc", never "workspace". This reads the words of every page: strings, templates and the
 * text between tags. Comments, names in code and addresses keep the English
 * word. What the server sends is held by `apps/api/tests/unit/test_plain_words.py`.
 */

const WEB = resolve(__dirname, "../..");
const ROOTS = [
  join(WEB, "app"),
  join(WEB, "components"),
  join(WEB, "lib"),
  resolve(WEB, "../../packages/typescript/ui/src"),
];

const VIETNAMESE = /[à-ỹÀ-ỸđĐ]/;
/** The English word in a Vietnamese sentence, or leading a label. */
const ENGLISH = /\bworkspaces?\b/i;
const A_LABEL = /^\s*Workspaces?\b/;

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory())
      return ["node_modules", "__tests__"].includes(entry.name)
        ? []
        : sources(path);
    return /\.tsx?$/.test(entry.name) ? [path] : [];
  });
}

function said(source: string, name = "x.tsx"): string[] {
  const file = ts.createSourceFile(name, source, ts.ScriptTarget.Latest, true);
  const found: string[] = [];
  const visit = (node: ts.Node): void => {
    if (
      ts.isStringLiteralLike(node) ||
      ts.isJsxText(node) ||
      ts.isTemplateHead(node) ||
      ts.isTemplateMiddleOrTemplateTail(node)
    ) {
      const text = node.text;
      if (A_LABEL.test(text) || (ENGLISH.test(text) && VIETNAMESE.test(text)))
        found.push(text.trim().replace(/\s+/g, " "));
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return found;
}

describe("the words on a screen", () => {
  it("says 'không gian làm việc', never 'workspace'", () => {
    const files = ROOTS.flatMap(sources);
    expect(files.length).toBeGreaterThan(100);
    const found = files.flatMap((path) => {
      const name = relative(WEB, path).split(sep).join("/");
      return said(readFileSync(path, "utf8"), path).map((s) => `${name}: ${s}`);
    });
    expect(found).toEqual([]);
  });

  it("sees the word wherever a page can write it, and only there", () => {
    expect(
      said(`
        // workspace này
        const at = "/admin/workspaces";
        const a = "Tạo workspace";
        const b = \`Gỡ \${name} khỏi workspace?\`;
        const c = <p title="Workspace">Chưa có workspace nào</p>;
      `),
    ).toEqual([
      "Tạo workspace",
      "khỏi workspace?",
      "Workspace",
      "Chưa có workspace nào",
    ]);
  });
});
