import { describe, expect, it, vi } from "vitest";
import { NAV } from "../registry";
import { isNavGroup, type NavEntry, type NavItem } from "../types";
import {
  barNav,
  isNavItemVisible,
  visibleNav,
  type NavViewer,
} from "../visibility";

const Icon = () => null;

function item(overrides: Partial<NavItem>): NavItem {
  return { href: "/x", label: "X", hint: "x", icon: Icon, ...overrides };
}

function viewer(scopes: string[], extra: Partial<NavViewer> = {}): NavViewer {
  return {
    isPlatformOperator: false,
    isSupportStaff: false,
    hasScope: (scope) => scopes.includes(scope),
    roles: [],
    ...extra,
  };
}

describe("isNavItemVisible", () => {
  it("shows an anyScope item to a holder of one of its scopes, hides it otherwise", () => {
    const entry = item({ anyScope: ["a.read", "b.read"] });
    expect(isNavItemVisible(entry, viewer(["b.read"]))).toBe(true);
    expect(isNavItemVisible(entry, viewer(["c.read"]))).toBe(false);
    expect(isNavItemVisible(entry, viewer([]))).toBe(false);
  });

  it("needs both when scope and anyScope are declared", () => {
    const entry = item({ scope: "s", anyScope: ["a", "b"] });
    expect(isNavItemVisible(entry, viewer(["s", "a"]))).toBe(true);
    expect(isNavItemVisible(entry, viewer(["a"]))).toBe(false);
    expect(isNavItemVisible(entry, viewer(["s"]))).toBe(false);
  });

  it("hides an empty anyScope: a configuration error fails closed", () => {
    expect(isNavItemVisible(item({ anyScope: [] }), viewer(["a"]))).toBe(false);
  });

  it("shows a supportStaffOnly item to a support staff member only", () => {
    const page = item({ supportStaffOnly: true });
    expect(isNavItemVisible(page, viewer(["s"]))).toBe(false);
    expect(
      isNavItemVisible(page, viewer([], { isPlatformOperator: true })),
    ).toBe(false);
    expect(isNavItemVisible(page, viewer([], { isSupportStaff: true }))).toBe(
      true,
    );
  });

  it("keeps scope, operatorOnly and roles as they were", () => {
    expect(isNavItemVisible(item({}), viewer([]))).toBe(true);
    expect(isNavItemVisible(item({ scope: "s" }), viewer(["s"]))).toBe(true);
    expect(isNavItemVisible(item({ scope: "s" }), viewer([]))).toBe(false);
    expect(isNavItemVisible(item({ operatorOnly: true }), viewer(["s"]))).toBe(
      false,
    );
    expect(
      isNavItemVisible(
        item({ operatorOnly: true }),
        viewer([], { isPlatformOperator: true }),
      ),
    ).toBe(true);
    expect(
      isNavItemVisible(
        item({ roles: ["approver"] }),
        viewer([], { roles: ["member"] }),
      ),
    ).toBe(false);
    expect(
      isNavItemVisible(
        item({ roles: ["approver"] }),
        viewer([], { roles: ["approver"] }),
      ),
    ).toBe(true);
  });
});

describe("the sidebar drawn from NAV", () => {
  const labels = (entries: NavEntry[]) =>
    entries.map((e) => (isNavGroup(e) ? `[${e.label}]` : e.label));

  it("leads with the home page and approvals, closes with knowledge, admin and the platform", () => {
    const admin = viewer(
      [
        "approvals.read",
        "sales.case.read",
        "knowledge.read",
        "platform.members.read",
      ],
      { isPlatformOperator: true },
    );
    expect(labels(barNav(visibleNav(NAV, admin), admin).entries)).toEqual([
      "Trang chủ",
      "Duyệt",
      "[Sales]",
      // A section with one page the viewer sees is that page.
      "Tri thức",
      "Vai trò và quyền",
      "Nền tảng",
    ]);
  });

  it("orders a context's pages as the work runs, the setup pages last", () => {
    const pic = viewer([
      "sales.case.read",
      "sales.rules.propose",
      "sales.overview.read",
    ]);
    const bar = barNav(visibleNav(NAV, pic), pic);
    expect(labels(bar.entries)).toEqual([
      "Việc cần làm",
      "Hộp thư",
      "Đơn hàng",
      "[Thiết lập DWA]",
    ]);
  });

  it("does not make someone who only reads the audit log an administrator", () => {
    const auditor = viewer(["sales.case.read", "audit.events"]);
    const bar = barNav(visibleNav(NAV, auditor), auditor);
    // Their work is Sales alone: its pages are the bar.
    expect(bar.context?.key).toBe("sales");
    const admin = viewer(["sales.case.read", "platform.members.read"]);
    expect(barNav(visibleNav(NAV, admin), admin).context).toBeNull();
  });
});

// This repository ships no context; the shell is tested with two invented ones.
vi.mock("../../nav/registry", () => import("../../testing/sample-nav"));
