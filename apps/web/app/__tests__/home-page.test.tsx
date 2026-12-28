import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

// The landing page offers exactly the areas the nav registry would, for the
// scopes the session holds. The audit trail is `audit.events` on the API
// (approval-audit-and-workspace/02), so a member holding only the inbox's
// `approvals.read` must not be offered it.
let scopes: string[] = [];
let roles: string[] = [];
vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    displayName: "Lan",
    active: { workspaceId: "w1", workspaceName: "W1" },
    isPlatformOperator: false,
    roles,
    hasScope: (scope: string) => scopes.includes(scope),
  }),
}));

const replace = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));
// The merged list reads the API; its own states are `my-work.test.tsx`'s.
vi.mock("../../components/my-work", () => ({
  MyWorkList: () => <div>merged-work-list</div>,
}));

import { NAV } from "../../lib/nav/registry";
import { barNav, navPages, visibleNav } from "../../lib/nav/visibility";
import HomePage from "../page";

afterEach(() => {
  cleanup();
  replace.mockReset();
  roles = [];
});

function offered(label: string): boolean {
  return screen.queryByRole("link", { name: new RegExp(label) }) !== null;
}

describe("home page destinations", () => {
  it("does not offer the audit log to a member who reads only the inbox", () => {
    scopes = ["approvals.read", "runs.read"];
    render(<HomePage />);

    expect(offered("Duyệt")).toBe(true);
    expect(offered("Nhật ký kiểm toán")).toBe(false);
  });

  it("offers the audit log to a holder of audit.events", () => {
    scopes = ["approvals.read", "runs.read", "audit.events"];
    render(<HomePage />);

    expect(offered("Duyệt")).toBe(true);
    expect(offered("Nhật ký kiểm toán")).toBe(true);
  });

  it("keeps someone who works in two workers here, on their one list", () => {
    scopes = ["sales.case.read", "purchasing.request.read"];
    roles = ["purchasing_pic"];
    render(<HomePage />);

    expect(replace).not.toHaveBeenCalled();
    expect(screen.getByText("merged-work-list")).toBeTruthy();
  });

  it("shows everyone their list across every DW", () => {
    scopes = ["approvals.read", "approvals.decide"];
    render(<HomePage />);

    expect(screen.getByText("merged-work-list")).toBeTruthy();
  });

  it("keeps everyone else on the landing page", () => {
    scopes = ["approvals.read"];
    render(<HomePage />);

    expect(replace).not.toHaveBeenCalled();
  });
});

/** What every member holds, and each role's own over it (the role seed). */
const MEMBER = [
  "approvals.read",
  "directory.read",
  "integrations.read",
  "knowledge.read",
  "memory.read",
  "runs.read",
];
const BUYING = "purchasing.request.read";

const ROLES: { who: string; roles: string[]; scopes: string[] }[] = [
  {
    who: "Lãnh đạo",
    roles: ["executive", "sales_viewer"],
    scopes: [...MEMBER, "sales.overview.read"],
  },
  {
    who: "Nhân viên mua hàng",
    roles: ["member", "purchasing_pic"],
    scopes: [...MEMBER, BUYING],
  },
  {
    who: "Sales và Mua hàng",
    roles: ["member", "sales_pic", "purchasing_pic"],
    scopes: [...MEMBER, "sales.case.read", BUYING],
  },
  {
    who: "Quản trị hệ thống",
    roles: ["org_admin"],
    scopes: [
      ...MEMBER,
      "audit.events",
      "platform.members.read",
      "platform.members.write",
      "sales.rules.propose",
    ],
  },
  {
    who: "Người duyệt",
    roles: ["approver"],
    scopes: [...MEMBER, "approvals.decide"],
  },
  { who: "Nhân viên chưa thuộc DW nào", roles: ["member"], scopes: MEMBER },
];

/** The cards' addresses, in order. */
function cards(): string[] {
  return screen.queryAllByRole("link").map((a) => a.getAttribute("href")!);
}

function open(role: (typeof ROLES)[number]) {
  ({ roles, scopes } = role);
  render(<HomePage />);
}

const role = (who: string) => ROLES.find((r) => r.who === who)!;

describe("the home page's cards are the person's own menu", () => {
  it.each(ROLES)(
    "$who: a card for each page of the menu, and no other",
    (r) => {
      open(r);
      const viewer = {
        isPlatformOperator: false,
        isSupportStaff: false,
        roles: r.roles,
        hasScope: (scope: string) => r.scopes.includes(scope),
      };
      const visible = visibleNav(NAV, viewer);
      // The sidebar on a page of either context, and on none.
      const menu = new Set(
        ["/", "/sales", "/purchasing"].flatMap((path) =>
          navPages(barNav(visible, viewer, path).entries).map((p) => p.href),
        ),
      );
      menu.delete("/");
      expect(menu.size).toBeGreaterThan(0);
      expect([...cards()].sort()).toEqual([...menu].sort());
    },
  );

  it("shows Lãnh đạo the overview page alone, no Duyệt, Tri thức or Tích hợp", () => {
    open(role("Lãnh đạo"));
    expect(cards()).toEqual(["/sales/overview"]);
    expect(screen.getByText("Số hồ sơ ở mỗi bước")).toBeTruthy();
  });

  it("keeps the platform's cards for who works in no DW, and the admin's for admin/IT", () => {
    open(role("Người duyệt"));
    expect(cards()).toEqual([
      "/approvals",
      "/knowledge",
      "/memory",
      "/integrations",
    ]);
    cleanup();
    open(role("Quản trị hệ thống"));
    for (const href of ["/approvals", "/admin", "/audit", "/sales/rules"])
      expect(cards()).toContain(href);
  });

  it("says no card is about samples, on a server that runs the real sources", () => {
    for (const r of ROLES) {
      open(r);
      expect(screen.queryByText(/mẫu giả lập|Email mẫu/)).toBeNull();
      cleanup();
    }
  });
});

// This repository ships no context; the shell is tested with two invented ones.
vi.mock("../../lib/nav/registry", () => import("../../lib/testing/sample-nav"));
