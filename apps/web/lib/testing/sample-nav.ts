import { vi } from "vitest";
import { iconOf } from "@dw/ui/icons";
import type { NavEntry, NavItem } from "../nav/types";

/**
 * Two invented contexts, for the tests of what the shell does once a bounded
 * context is plugged in. This repository ships none, so the registry alone
 * would leave the context bar, the role picker and the home page untested.
 *
 *   vi.mock("../../lib/nav/registry", () => import("../../lib/testing/sample-nav"));
 */
export const SAMPLE_CONTEXTS: NavEntry[] = [
  {
    key: "sales",
    label: "Sales",
    icon: iconOf("cart"),
    context: { product: "DWA Đơn hàng & Báo giá", roleKeyPrefix: "sales_" },
    items: [
      {
        href: "/sales",
        label: "Việc cần làm",
        hint: "Việc đang chờ bạn",
        icon: iconOf("inbox"),
        scope: "sales.case.read",
        exact: true,
      },
      {
        href: "/sales/inbox",
        label: "Hộp thư",
        hint: "Thư đến và hướng xử lý",
        icon: iconOf("mail"),
        scope: "sales.case.read",
      },
      {
        href: "/sales/orders",
        label: "Đơn hàng",
        hint: "Đơn hàng đã đọc và kết quả kiểm tra",
        icon: iconOf("cart"),
        scope: "sales.case.read",
      },
      {
        key: "sales-setup",
        label: "Thiết lập DWA",
        icon: iconOf("settings"),
        items: [
          {
            href: "/sales/rules",
            label: "Quy tắc",
            hint: "Cách DWA làm từng bước",
            icon: iconOf("sliders"),
            scope: "sales.rules.propose",
          },
          {
            href: "/sales/overview",
            label: "Tổng quan quy trình",
            hint: "Số hồ sơ ở mỗi bước",
            icon: iconOf("chart"),
            scope: "sales.overview.read",
          },
        ],
      },
    ],
  },
  {
    key: "purchasing",
    label: "Mua hàng",
    icon: iconOf("cart"),
    context: { product: "DWB Purchasing", roleKeyPrefix: "purchasing_" },
    items: [
      {
        href: "/purchasing",
        label: "Việc cần làm",
        hint: "Yêu cầu mua đang chờ bạn",
        icon: iconOf("inbox"),
        scope: "purchasing.request.read",
      },
    ],
  },
];

const actual =
  await vi.importActual<typeof import("../nav/registry")>("../nav/registry");
const { navPages } =
  await vi.importActual<typeof import("../nav/visibility")>(
    "../nav/visibility",
  );

const tail = actual.NAV.findIndex((entry) => "items" in entry);
export const NAV: NavEntry[] = [
  ...actual.NAV.slice(0, tail),
  ...SAMPLE_CONTEXTS,
  ...actual.NAV.slice(tail),
];
export const NAV_ITEMS: NavItem[] = navPages(NAV);
