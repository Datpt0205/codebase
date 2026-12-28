// The icons alone: the nav is read by Playwright's specs in Node, where
// the rest of `@dw/ui` (the chat's library) does not load.
import { iconOf } from "@dw/ui/icons";
import type { NavEntry, NavItem } from "./types";
import { navPages } from "./visibility";

/**
 * Platform-level nav (not owned by any bounded context), in two parts around
 * the contexts' groups, in the order the work runs: the
 * home page and the approvals lead the sidebar; knowledge, administration and
 * the platform close it, each a group under its own label.
 * The provisioning area (ADR-002) is shown only to a Platform Operator.
 */
const platformLead: NavEntry[] = [
  {
    href: "/",
    label: "Trang chủ",
    hint: "Không gian làm việc này chạy gì và nên đi đâu tiếp",
    icon: iconOf("home"),
    exact: true,
  },
  {
    href: "/approvals",
    label: "Duyệt",
    hint: "Thao tác đang chờ người quyết",
    icon: iconOf("shield"),
    scope: "approvals.read",
    contextBarScope: "approvals.decide",
  },
];

/**
 * Admin/IT, «Quản trị hệ thống». Their menu is «Chung» and «Quản trị», so «Tri thức» is left off it though the role still holds
 * `knowledge.write` (admins publish the company's knowledge)
 * and the pages still answer their URL.
 */
const ADMIN_IT = "org_admin";

const platformTail: NavEntry[] = [
  {
    key: "knowledge",
    label: "Tri thức",
    icon: iconOf("book"),
    items: [
      {
        href: "/knowledge",
        label: "Tri thức",
        hint: "Tài liệu worker truy xuất, và việc nạp chúng",
        icon: iconOf("book"),
        scope: "knowledge.read",
        // Admins and heads publish the company's knowledge:
        // kept on a head's context bar, where the group would not reach.
        contextBarScope: "knowledge.write",
        exceptRoles: [ADMIN_IT],
      },
      {
        href: "/memory",
        label: "Bộ nhớ",
        hint: "Bộ nhớ dài hạn có bằng chứng",
        icon: iconOf("bulb"),
        scope: "memory.read",
        exceptRoles: [ADMIN_IT],
      },
    ],
  },
  {
    key: "admin",
    label: "Quản trị",
    icon: iconOf("settings"),
    // `administration` sits on the pages that administer the tenant, not on
    // the group: whoever reads only the audit log or the integrations is not
    // an administrator (`barNav`).
    items: [
      {
        href: "/integrations",
        label: "Tích hợp",
        hint: "Danh mục công cụ và chính sách chúng chạy theo",
        icon: iconOf("flow"),
        scope: "integrations.read",
      },
      {
        href: "/audit",
        label: "Nhật ký kiểm toán",
        hint: "Mọi lượt chạy, quyết định và thao tác, theo thứ tự",
        icon: iconOf("history"),
        // The scope `GET /audit/events` enforces; `approvals.read` (every member
        // has it) offered a link to a page the API refuses.
        scope: "audit.events",
      },
      ...administer([
        {
          href: "/admin",
          label: "Vai trò và quyền",
          hint: "Quản lý người dùng, vai và quyền trong không gian làm việc",
          icon: iconOf("user"),
          scope: "platform.members.read",
          exact: true,
        },
        {
          href: "/admin/workspaces",
          label: "Không gian làm việc",
          hint: "Các không gian làm việc (phòng ban) của công ty",
          icon: iconOf("building"),
          scope: "platform.workspaces.write",
        },
        {
          href: "/admin/mailboxes",
          label: "Hộp thư",
          hint: "Thư còn đến hộp thư của từng người không, và thư gửi đi",
          icon: iconOf("mail"),
          // The scope `GET /admin/mailboxes` reads under: who is told of a
          // quiet folder.
          scope: "platform.members.write",
        },
        {
          href: "/admin/hierarchy",
          label: "Tuyến báo cáo",
          hint: "Ai báo cáo cho ai trong không gian làm việc",
          icon: iconOf("flow"),
          scope: "platform.members.write",
        },
        {
          href: "/admin/separation-of-duties",
          label: "Tách nhiệm",
          hint: "Nhiệm vụ không một người nào được giữ cùng lúc, và các miễn trừ",
          icon: iconOf("shield"),
          scope: "platform.roles.read",
        },
        {
          href: "/admin/settings",
          label: "Thiết lập công ty",
          hint: "Tên công ty, múi giờ và ngôn ngữ",
          icon: iconOf("settings"),
          scope: "platform.tenant.settings.write",
        },
        {
          href: "/admin/background-failures",
          label: "Việc nền lỗi",
          hint: "Việc chạy nền đã dừng sau nhiều lần thử, và chạy lại",
          icon: iconOf("alert"),
          scope: "platform.tenant.settings.write",
        },
      ]),
      // ADR 0024, the customer's side: the org admin asks (`support.request`),
      // a head grants (`support.grant`). Not `administration`, so a head's
      // context bar stays the context's, with this page kept on it.
      {
        href: "/admin/support-access",
        label: "Cấp quyền hỗ trợ",
        hint: "Cho đội hỗ trợ xem dữ liệu, có thời hạn: yêu cầu, duyệt, thu hồi",
        icon: iconOf("lock"),
        anyScope: ["support.request", "support.grant"],
        contextBarScope: "support.grant",
      },
    ],
  },
  {
    key: "platform",
    label: "Vận hành",
    icon: iconOf("building"),
    items: [
      {
        href: "/platform",
        label: "Nền tảng",
        hint: "Công ty, quản trị viên công ty và người vận hành",
        icon: iconOf("building"),
        operatorOnly: true,
        administration: true,
      },
      {
        href: "/support",
        label: "Quyền hỗ trợ",
        hint: "Quyền hỗ trợ khách cấp cho bạn: phạm vi, chế độ và hạn",
        icon: iconOf("lock"),
        supportStaffOnly: true,
      },
    ],
  },
];

/** Pages that administer the tenant (`NavItem.administration`). */
function administer(items: NavItem[]): NavItem[] {
  return items.map((item) => ({ ...item, administration: true }));
}

/**
 * Navbar registry — the ONLY place nav manifests are aggregated.
 *
 * PLUG-IN POINT: a bounded context ships its own manifest inside its route
 * folder (e.g. `app/<context>/_meta/nav.ts` exporting `NavEntry[]`, usually
 * one group named after the context) and adds exactly one import + one spread
 * here, in the context's wiring PR:
 *
 *   import { contextNav } from "../../app/<context>/_meta/nav";
 *   ...platformLead, ...contextNav, ...platformTail,
 *
 * Day-to-day nav changes (labels, icons, scopes, new pages) then live in the
 * context-owned manifest — this file is edited once per context and frozen.
 */
export const NAV: NavEntry[] = [
  ...platformLead,
  // <context navs plug in here>
  ...platformTail,
];

/** Every page in `NAV`, groups opened up: for what lists pages, not the bar. */
export const NAV_ITEMS: NavItem[] = navPages(NAV);
