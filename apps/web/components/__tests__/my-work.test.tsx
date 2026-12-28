import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { App } from "antd";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MyWork } from "@dw/api-client";

// "Việc của tôi" across every DW: every region state, each
// row worded by its own source's table and linked into its own page, a DW
// that did not answer named, and one with more linked to its own list.

const myWork = vi.fn();
vi.mock("../../lib/session", () => ({ apiClient: () => ({ myWork }) }));

// A workspace per test: the resource cache is keyed by it, so no test reads
// another's answer.
let workspace = 0;
vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    active: { workspaceId: `w${workspace}`, workspaceName: "W" },
    hasScope: () => true,
  }),
}));

import { MyWorkList as List } from "../my-work";

// Inside antd's App, as the shell renders it: a failed read is also a toast.
function MyWorkList() {
  return (
    <App>
      <List />
    </App>
  );
}

function item(overrides: Partial<MyWork["items"][number]>) {
  return {
    source: "sales",
    kind: "order",
    id: "o-1",
    action: "cross_check",
    subject: "PO 4500123",
    due: null,
    late: false,
    since: "2026-11-27T01:00:00Z",
    link: "/sales?item=order:o-1",
    ...overrides,
  };
}

beforeEach(() => {
  workspace += 1;
});

afterEach(() => {
  cleanup();
  myWork.mockReset();
});

describe("MyWorkList", () => {
  it("shows a skeleton until the list arrives", () => {
    myWork.mockReturnValue(new Promise(() => {}));
    const { container } = render(<MyWorkList />);

    expect(container.querySelector(".ant-skeleton")).not.toBeNull();
    expect(screen.queryByText("Không có việc nào đang chờ bạn.")).toBeNull();
  });

  it("says when nothing waits on the person", async () => {
    myWork.mockResolvedValue({ items: [], unanswered: [], more: [] });
    render(<MyWorkList />);

    expect(
      await screen.findByText("Không có việc nào đang chờ bạn."),
    ).toBeTruthy();
  });

  it("shows the server's error with a retry that asks again", async () => {
    myWork.mockRejectedValueOnce(new Error("down"));
    myWork.mockResolvedValue({ items: [], unanswered: [], more: [] });
    render(<MyWorkList />);

    fireEvent.click(await screen.findByRole("button", { name: "Thử lại" }));

    expect(
      await screen.findByText("Không có việc nào đang chờ bạn."),
    ).toBeTruthy();
    expect(myWork).toHaveBeenCalledTimes(2);
  });

  it("words each row by its own source and links it into its own page", async () => {
    myWork.mockResolvedValue({
      items: [
        item({ late: true, due: "2026-12-01" }),
        item({
          kind: "message",
          id: "m-9",
          action: "route",
          subject: "Hỏi giá",
          link: "/sales?item=message:m-9",
        }),
        item({
          source: "approvals",
          kind: "sales.rules",
          id: "a-1",
          action: "decide",
          subject: null,
          link: "/approvals/a-1",
        }),
      ],
      unanswered: [],
      more: [],
    });
    render(<MyWorkList />);

    const sales = await screen.findByRole("link", {
      name: "Đối chiếu ERP với PO",
    });
    expect(sales.getAttribute("href")).toBe("/sales?item=order:o-1");
    expect(
      screen.getByRole("link", { name: "Xử lý thư" }).getAttribute("href"),
    ).toBe("/sales?item=message:m-9");
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getAllByText("DWA")).toHaveLength(2);
    expect(screen.getByText("Duyệt")).toBeTruthy();
    expect(screen.getByText("PO 4500123")).toBeTruthy();
    expect(screen.getByText("Quá hạn")).toBeTruthy();
    expect(screen.getByText("Hạn 01/12/2026")).toBeTruthy();
    // The server's order, never re-sorted here.
    const links = screen
      .getAllByRole("link")
      .map((a) => a.getAttribute("href"));
    expect(links).toEqual([
      "/sales?item=order:o-1",
      "/sales?item=message:m-9",
      "/approvals/a-1",
    ]);
  });

  it("tells two approvals of one type apart by when each was sent", async () => {
    const approval = (id: string, since: string) =>
      item({
        source: "approvals",
        kind: "sales.rules",
        id,
        action: "decide",
        subject: null,
        since,
        link: `/approvals/${id}`,
      });
    myWork.mockResolvedValue({
      items: [
        approval("a-1", "2026-11-27T01:00:00Z"),
        approval("a-2", "2026-11-27T07:30:00Z"),
      ],
      unanswered: [],
      more: [],
    });
    render(<MyWorkList />);

    const first = await screen.findByText(/^Gửi 08:00 27\/11\/2026/);
    const second = screen.getByText(/^Gửi 14:30 27\/11\/2026/);
    const rows = screen.getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]!.contains(first) && rows[1]!.contains(second)).toBe(true);
    // A row with its record number shows that instead.
    expect(screen.queryByText("PO 4500123")).toBeNull();
  });

  it("names a DW that did not answer and still shows the rest", async () => {
    myWork.mockResolvedValue({
      items: [item({})],
      unanswered: ["sales"],
      more: [],
    });
    render(<MyWorkList />);

    expect(await screen.findByText("DWA chưa trả lời")).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "Mở trang DWA" }).getAttribute("href"),
    ).toBe("/sales");
    expect(
      screen.getByRole("link", { name: "Đối chiếu ERP với PO" }),
    ).toBeTruthy();
  });

  it("links a DW with more than it gave to its own list", async () => {
    myWork.mockResolvedValue({
      items: [item({})],
      unanswered: [],
      more: ["sales"],
    });
    render(<MyWorkList />);

    const all = await screen.findByRole("link", {
      name: "Xem hết ở trang DWA",
    });
    expect(all.getAttribute("href")).toBe("/sales");
  });

  it("shows a source the page does not know by its key and codes, never another's words", async () => {
    myWork.mockResolvedValue({
      items: [
        item({ source: "quality", action: "inspect", link: "/quality?item=x" }),
      ],
      unanswered: [],
      more: [],
    });
    render(<MyWorkList />);

    expect(await screen.findByRole("link", { name: "inspect" })).toBeTruthy();
    expect(screen.getByText("quality")).toBeTruthy();
  });
});

// This repository ships no context; one invented source stands in for one.
vi.mock("../../lib/my-work/registry", async (original) => {
  const actual = await original<typeof import("../../lib/my-work/registry")>();
  return {
    ...actual,
    workSource: (key: string) =>
      key === "sales"
        ? {
            key,
            label: "DWA",
            page: "/sales",
            title: (item: { action: string }) =>
              item.action === "route" ? "Xử lý thư" : "Đối chiếu ERP với PO",
          }
        : actual.workSource(key),
  };
});
