import { cleanup, render } from "@testing-library/react";
import { Button } from "antd";
import axe from "axe-core";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it } from "vitest";
import {
  AppShell,
  InfoTip,
  MaskedValue,
  PageHeader,
  RegionState,
  StatusTag,
  UiProvider,
} from "@dw/ui";

/**
 * axe-core over the pieces every screen is built from (`@dw/ui`), as a
 * screen renders them: names, roles, ARIA, landmarks and lists (WCAG 2.2 A
 * and AA rules axe can decide). A shared piece that loses its accessible name
 * fails here once instead of on every page.
 *
 * What it cannot see (failure-modes.md #0): jsdom computes no layout, so
 * colour contrast, target size, reflow and focus visibility are not
 * measured here. Contrast pairs are `theme.test.ts`'s; the rendered page is
 * `e2e/a11y.spec.ts`'s, which runs the same engine in a browser.
 */

const WCAG = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** Rules that need a layout jsdom does not have. */
const NEEDS_LAYOUT = { "color-contrast": { enabled: false } };

afterEach(cleanup);

async function violations(node: ReactNode): Promise<string[]> {
  const { container } = render(<UiProvider>{node}</UiProvider>);
  const result = await axe.run(container, {
    runOnly: { type: "tag", values: WCAG },
    rules: NEEDS_LAYOUT,
  });
  return result.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`,
  );
}

const NAV = [
  { key: "/sales", label: <a href="/sales">Việc cần làm</a> },
  { key: "/sales/inbox", label: <a href="/sales/inbox">Hộp thư</a> },
  {
    key: "group:setup",
    label: "Thiết lập DWA",
    children: [
      { key: "/sales/layouts", label: <a href="/sales/layouts">Mẫu PO</a> },
    ],
  },
];

describe("shared pieces pass axe's WCAG 2.2 A/AA rules", () => {
  it("the engine finds what it is meant to find", async () => {
    // A guard that cannot fail proves nothing (failure-modes.md #3).
    expect(
      await violations(
        <div>
          <button type="button" />
          {/* eslint-disable-next-line @next/next/no-img-element, jsx-a11y/alt-text -- the defect axe must find */}
          <img src="/x.png" />
        </div>,
      ),
    ).toEqual(
      expect.arrayContaining([
        expect.stringMatching(/^button-name/),
        expect.stringMatching(/^image-alt/),
      ]),
    );
  });

  it("the shell with its sidebar and a page in it", async () => {
    expect(
      await violations(
        <AppShell brand="DW" navItems={NAV} selectedKey="/sales/inbox">
          <PageHeader
            title="Hộp thư"
            subtitle="12 thư mới, 3 chưa xử lý"
            actions={<Button type="primary">DW xử lý tất cả</Button>}
            help="Thư khách gửi vào hộp thư chung."
          />
          <p>Nội dung</p>
        </AppShell>,
      ),
    ).toEqual([]);
  });

  it("status tags, a tip, a masked value", async () => {
    expect(
      await violations(
        <div>
          <StatusTag tone="ok">Đã tạo hồ sơ</StatusTag>
          <StatusTag tone="unk" tip="Máy chưa đọc được giá trị này">
            Chưa rõ
          </StatusTag>
          <InfoTip>Giải thích ngắn.</InfoTip>
          <MaskedValue sentence="Chỉ Sales phụ trách xem được giá." />
        </div>,
      ),
    ).toEqual([]);
  });

  it.each([
    "empty",
    "error",
    "forbidden",
    "notfound",
    "conflict",
    "offline",
  ] as const)("a region in its %s state", async (kind) => {
    expect(
      await violations(
        <RegionState
          kind={kind}
          action={<Button>Thử lại</Button>}
          requestId={kind === "error" ? "req-1" : undefined}
        />,
      ),
    ).toEqual([]);
  });
});
