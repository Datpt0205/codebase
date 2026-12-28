/**
 * An empty list or table says something the reader needs, in text they can
 * read (axe). antd draws it in its disabled colour, and the theme
 * gives that colour a readable step; the check over the theme's object passed
 * while the browser drew the pale one, because every antd element states the
 * theme's variables again. So this one asks what reaches the words: the
 * nearest element above them that sets the variable, and what it sets.
 */
import { StyleProvider, createCache } from "@ant-design/cssinjs";
import { cleanup, render, screen } from "@testing-library/react";
import { List, Table, theme } from "antd";
import { appTheme, UiProvider } from "@dw/ui";
import { afterEach, describe, expect, it } from "vitest";

const VARIABLE = "--ant-color-text-disabled:";

/** The page's rules that set the variable, in the order they win: the last has the most classes. */
function rules(): { selector: string; value: string }[] {
  const css = [...document.querySelectorAll("style")]
    .map((s) => s.textContent)
    .join("\n");
  return [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter((m) => m[2]!.includes(VARIABLE))
    .map((m) => ({
      selector: m[1]!.trim(),
      value: m[2]!.split(VARIABLE)[1]!.split(";")[0]!,
    }))
    .sort((a, b) => classes(a.selector) - classes(b.selector));
}

const classes = (selector: string) => selector.split(",")[0]!.split(".").length;

function reaching(element: Element): string {
  const all = rules();
  for (let at: Element | null = element; at; at = at.parentElement) {
    const own = all.filter((rule) => at!.matches(rule.selector)).at(-1);
    if (own) return own.value;
  }
  throw new Error("nothing sets the colour");
}

afterEach(cleanup);

describe("an empty list or table", () => {
  it.each([
    ["List", <List key="l" dataSource={[]} locale={{ emptyText: "Trống" }} />],
    [
      "Table",
      <Table
        key="t"
        dataSource={[]}
        columns={[{ title: "Mã" }]}
        locale={{ emptyText: "Trống" }}
      />,
    ],
  ])("%s says so in readable text", (_, empty) => {
    render(
      <StyleProvider cache={createCache()}>
        <UiProvider>{empty}</UiProvider>
      </StyleProvider>,
    );
    // Whose contrast on every surface `theme.test.ts` measures.
    expect(reaching(screen.getByText("Trống"))).toBe(
      theme.getDesignToken(appTheme).colorTextTertiary,
    );
  });
});
