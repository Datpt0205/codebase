import type { ComponentType } from "react";

/**
 * A nav icon: one of the product's own (`iconOf` from `@dw/ui`, the
 * prototype's set). The bar draws it at 1rem with
 * `className`, and hides it from assistive tech.
 */
export type NavIcon = ComponentType<{
  className?: string;
  "aria-hidden"?: boolean;
}>;

export interface NavItem {
  href: string;
  label: string;
  hint: string;
  /** `iconOf(<name>)` from `@dw/ui`; drawn `aria-hidden` beside the label. */
  icon: NavIcon;
  exact?: boolean;
  /**
   * Where the item's link goes when that is not `href`: a page two flows
   * share (one «Việc cần làm» for two flows). `href` stays the item's own place; the item is also the
   * current page on this exact address (`currentPage`). A `#part` may follow
   * the address: the item's own part of a page both flows stand on.
   */
  opens?: string;
  /**
   * Addresses under `href` the menu lights nothing for, though the page is
   * this context's (two flows' «Nhật ký thư»).
   */
  unlitOn?: readonly string[];
  /** Scope required to see this item (omit = always visible). */
  scope?: string;
  /**
   * Shown to a holder of at least one of these scopes, for a page two groups
   * open with different scopes. With `scope` as well, both must hold. An empty
   * list is a configuration error and hides the item. Navigation, not
   * authorization: the API still checks.
   */
  anyScope?: string[];
  /**
   * Roles this item is for; the user needs one of them (omit = every role).
   * This is navigation, not authorization — the API still checks `scope`.
   */
  roles?: string[];
  /**
   * Roles whose holders are not offered this item, whatever else they hold
   * (admin/IT's menu is «Chung» and «Quản trị»).
   * Navigation, not authorization: the page still answers its URL by scope.
   */
  exceptRoles?: string[];
  /** Key into `useNavBadges()` for a count shown beside the label. */
  badgeKey?: string;
  /** Shown only to a Platform Operator (ADR-002), regardless of scope/role. */
  operatorOnly?: boolean;
  /**
   * Shown only to a member of the support team (`is_support_staff` of the
   * bootstrap, ADR 0024), regardless of scope/role.
   */
  supportStaffOnly?: boolean;
  /** Administers the tenant or the platform (see `barNav`). */
  administration?: boolean;
  /**
   * A platform page kept on a single context's bar (`barNav`) for a holder
   * of this scope: "Duyệt" for whoever decides approvals, whose rule
   * versions and master data wait there and nowhere on the context's own bar. A list is for a page two contexts open with different
   * scopes (a family's shared files): kept for a holder of ANY of
   * them. An empty list keeps it for nobody.
   */
  contextBarScope?: string | string[];
}

/**
 * Pages that sit under one name in the sidebar: a section that opens and
 * closes. A group has no page of its own and shows only while one of its
 * items does.
 *
 * A group may hold groups: a context's group keeps its daily pages in the
 * order the work runs and its setup pages in a section of their own. A group
 * (other than a context's) left with one page the viewer sees is drawn as
 * that page (`visibleNav`), so nobody opens a section to reach their only
 * item in it.
 */
export interface NavGroup {
  key: string;
  label: string;
  icon: NavIcon;
  items: NavEntry[];
  /**
   * Set on a bounded context's group: the product it is, and the prefix its
   * role keys carry (the context's migration owns the keys). Someone whose
   * work is this context alone gets its pages as the bar (`barNav`) and their
   * role named by the role catalogue.
   *
   * `flow` is set on a context that is one flow of a family (two flows
   * NVL and CCDC): the contexts of one `family` are one
   * section of the bar, under one label, with one flow's pages shown at a
   * time (`barNav`); `name` is what the switch between them calls this one.
   * The people of a family work every flow of it: the
   * admin's role picker gives them one select, titled `familyProduct`, which
   * every flow of the family declares the same.
   */
  context?: {
    product: string;
    roleKeyPrefix: string;
    flow?: { family: string; familyProduct: string; name: string };
  };
}

export type NavEntry = NavItem | NavGroup;

export function isNavGroup(entry: NavEntry): entry is NavGroup {
  return "items" in entry;
}
