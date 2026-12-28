import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

let pathname = "/sales/orders";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));

// The bell polls the inbox; an empty one keeps it quiet.
vi.mock("../../lib/session", () => ({
  apiClient: () => ({
    listNotifications: vi.fn().mockResolvedValue({ items: [], unread: 0 }),
    markNotificationRead: vi.fn(),
    markAllNotificationsRead: vi.fn(),
  }),
}));

let auth: Record<string, unknown> = {};
vi.mock("../../lib/auth/auth-context", () => ({ useAuth: () => auth }));

import { AppFrame } from "../app-frame";

/** The role catalogue's names, as `/auth/bootstrap` sends them. */
const ROLE_NAMES: Record<string, string> = {
  member: "Member",
  director: "Director",
  platform_admin: "Platform admin",
  sales_pic: "Sales phụ trách (OWNER)",
  sales_head: "Trưởng bộ phận Sales",
};

/** A signed-in member of one workspace, holding `scopes` through `roles`. */
function signIn(scopes: string[], roles: string[] = ["member", "sales_pic"]) {
  const active = {
    tenantId: "t-1",
    tenantSlug: "alpha",
    tenantName: "Công ty Alpha",
    workspaceId: "w-1",
    workspaceSlug: "sales",
    workspaceName: "Phòng Kinh doanh",
    roles,
    scopes,
    roleNames: Object.fromEntries(
      roles.map((key) => [key, ROLE_NAMES[key] ?? key]),
    ),
  };
  auth = {
    status: "ready",
    error: null,
    displayName: "Nguyễn Văn An",
    email: "an.nguyen@alpha.local",
    active,
    memberships: [active],
    roles,
    scopes,
    isPlatformOperator: false,
    hasScope: (scope: string) =>
      roles.includes("platform_admin") || scopes.includes(scope),
    hasRole: (role: string) => roles.includes(role),
    logout: vi.fn(),
    selectWorkspace: vi.fn(),
  };
}

/** The platform member role's scopes. */
const MEMBER = [
  "approvals.read",
  "directory.read",
  "integrations.read",
  "knowledge.read",
  "memory.read",
  "runs.read",
];

/** A Sales OWNER's role scopes, as the sales migration grants them. */
const OWNER = [
  "sales.overview.read",
  "sales.case.read",
  "sales.price.read",
  "sales.inbox.process",
  "sales.order.prepare",
  "sales.order.cross_check",
  "sales.quote.prepare",
  "sales.worker.pause",
];

function renderShell() {
  return render(
    <UiProvider>
      <AppFrame>
        <p>Nội dung trang</p>
      </AppFrame>
    </UiProvider>,
  );
}

function openDrawer() {
  fireEvent.click(screen.getByRole("button", { name: "Mở menu" }));
  // The only dialog: under test antd gives every component the id
  // "test-id", so the drawer's title is not its name here.
  return screen.getByRole("dialog");
}

/** The sidebar (the drawer holds a second navigation once open). */
function theBar() {
  return screen.getAllByRole("navigation", { name: "Điều hướng chính" })[0]!;
}

afterEach(() => {
  cleanup();
  pathname = "/sales/orders";
});

describe("the shell's navbar", () => {
  it("is the Sales pages for a OWNER, the platform's own pages left off", () => {
    signIn([...MEMBER, ...OWNER]);
    renderShell();

    expect(screen.getByText("Nội dung trang")).toBeTruthy();
    const bar = theBar();
    expect(
      within(bar)
        .getByRole("link", { name: "Việc cần làm" })
        .getAttribute("href"),
    ).toBe("/sales");
    expect(within(bar).queryByRole("menuitem", { name: /^Sales$/ })).toBeNull();
    expect(within(bar).queryByRole("link", { name: "Duyệt" })).toBeNull();
    expect(within(bar).queryByRole("link", { name: "Trang chủ" })).toBeNull();
    // One workspace is no choice: the block is not drawn.
    expect(screen.queryByText("Không gian làm việc")).toBeNull();

    const drawer = openDrawer();
    const pages = [
      ["Việc cần làm", "/sales"],
      ["Hộp thư", "/sales/inbox"],
      ["Đơn hàng", "/sales/orders"],
      ["Tổng quan quy trình", "/sales/overview"],
    ];
    for (const [name, href] of pages) {
      expect(
        within(drawer).getByRole("link", { name }).getAttribute("href"),
      ).toBe(href);
    }
    expect(within(drawer).queryByRole("link", { name: "Duyệt" })).toBeNull();
  });

  it("names the brand after the product and points it at the first page", () => {
    signIn([...MEMBER, ...OWNER]);
    renderShell();
    expect(
      screen
        .getByRole("link", {
          name: "Digital Worker · DWA Đơn hàng & Báo giá, về trang đầu",
        })
        .getAttribute("href"),
    ).toBe("/sales");

    cleanup();
    signIn([], ["member"]);
    pathname = "/";
    renderShell();
    expect(
      screen
        .getByRole("link", { name: "Digital Worker, về trang đầu" })
        .getAttribute("href"),
    ).toBe("/");
  });

  it("names the OWNER's role in Vietnamese, from the role catalogue", () => {
    signIn([...MEMBER, ...OWNER]);
    renderShell();
    const account = screen.getByRole("button", {
      name: "Tài khoản: Nguyễn Văn An, Sales phụ trách (OWNER)",
    });
    expect(account.textContent).toContain("Sales phụ trách (OWNER)");
    expect(account.textContent).toContain("NA");
    expect(screen.queryByText("Staff")).toBeNull();
  });

  it("names a role from the one label table, the catalogue only for a key it lacks", () => {
    signIn([...MEMBER, ...OWNER], ["org_admin"]);
    (auth.active as { roleNames: Record<string, string> }).roleNames.org_admin =
      "Tên do danh mục vai đặt";
    renderShell();
    // The table names org_admin; a catalogue rename does not fork the label.
    expect(
      screen.getByRole("button", {
        name: "Tài khoản: Nguyễn Văn An, Quản trị hệ thống",
      }),
    ).toBeTruthy();
  });

  it("falls back to the catalogue's name for a Sales role the table does not hold", () => {
    signIn([...MEMBER, ...OWNER], ["member", "sales_trainee"]);
    (
      auth.active as { roleNames: Record<string, string> }
    ).roleNames.sales_trainee = "Tên do danh mục vai đặt";
    renderShell();
    expect(
      screen.getByRole("button", {
        name: "Tài khoản: Nguyễn Văn An, Tên do danh mục vai đặt",
      }),
    ).toBeTruthy();
  });

  it("marks the page on screen as the current one", () => {
    signIn([...MEMBER, ...OWNER]);
    renderShell();
    const drawer = openDrawer();
    expect(
      within(drawer)
        .getByRole("link", { name: "Đơn hàng" })
        .getAttribute("aria-current"),
    ).toBe("page");
    expect(
      within(drawer)
        .getByRole("link", { name: "Việc cần làm" })
        .getAttribute("aria-current"),
    ).toBeNull();
  });

  /** The sidebar's group labels, as drawn (antd's item-group titles). */
  const groupLabels = () =>
    [...document.querySelectorAll(".ant-menu-item-group-title")].map(
      (el) => el.textContent,
    );

  it("keeps the platform's menus, Sales as one group, for an administrator", () => {
    signIn([...MEMBER, ...OWNER], ["platform_admin", "member"]);
    pathname = "/approvals";
    renderShell();

    // A fixed label over its pages, as the prototype draws it.
    expect(groupLabels()).toContain("Sales");
    const drawer = openDrawer();
    expect(
      within(drawer).getByRole("link", { name: "Duyệt" }).getAttribute("href"),
    ).toBe("/approvals");
    expect(
      screen.getByRole("button", {
        name: "Tài khoản: Nguyễn Văn An, Quản trị toàn quyền",
      }),
    ).toBeTruthy();
  });

  it("leaves Sales out for someone who may not read it", () => {
    signIn(["approvals.read"], ["member"]);
    pathname = "/approvals";
    renderShell();

    expect(groupLabels()).not.toContain("Sales");
    // The group labels are read at all: the platform's own are there.
    expect(groupLabels()).toContain("Chung");
    const drawer = openDrawer();
    expect(within(drawer).queryByRole("link", { name: "Đơn hàng" })).toBeNull();
    expect(
      within(drawer).getByRole("link", { name: "Duyệt" }).getAttribute("href"),
    ).toBe("/approvals");
  });
});

describe("no feedback button (removed 2026-11-26), and no floating one", () => {
  /** antd's breakpoints for a screen `width` px wide. */
  function screenOf(width: number) {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: (query: string) => {
        const min = /min-width:\s*(\d+)px/.exec(query);
        return {
          matches: min !== null && width >= Number(min[1]),
          media: query,
          onchange: null,
          addListener: () => {},
          removeListener: () => {},
          addEventListener: () => {},
          removeEventListener: () => {},
          dispatchEvent: () => false,
        };
      },
    });
  }
  const original = window.matchMedia;
  afterEach(() => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: original,
    });
  });

  function shell() {
    signIn(["sales.case.read"]);
    render(
      <UiProvider>
        <AppFrame>
          <p>Nội dung trang</p>
        </AppFrame>
      </UiProvider>,
    );
  }

  it.each([390, 1440])("at %ipx draws no feedback button", (width) => {
    screenOf(width);
    shell();
    expect(screen.queryByRole("button", { name: "Gửi phản hồi" })).toBeNull();
  });

  it("keeps no room under the page for a floating button: the conversation opens from the bar", () => {
    screenOf(1440);
    shell();
    expect(document.querySelector("[data-float-room]")).toBeNull();
    expect(document.querySelector(".ant-float-btn")).toBeNull();
  });
});

// This repository ships no context; the shell is tested with two invented ones.
vi.mock("../../lib/nav/registry", () => import("../../lib/testing/sample-nav"));
