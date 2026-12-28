import { hasAnyRole } from "./roles";
import {
  isNavGroup,
  type NavEntry,
  type NavGroup,
  type NavItem,
} from "./types";

/** What the menu knows about the person looking at it. */
export interface NavViewer {
  isPlatformOperator: boolean;
  isSupportStaff: boolean;
  hasScope: (scope: string) => boolean;
  roles: readonly string[];
}

/**
 * Whether a nav item is offered to this viewer: the ONE rule the menu
 * (`components/app-frame.tsx`) starts from. What the menu then draws is
 * `barNav`'s, and the home page's cards are read from that (`menuPages`).
 *
 * Navigation, not authorization: the API checks the scope on every request.
 */
export function isNavItemVisible(item: NavItem, viewer: NavViewer): boolean {
  if (item.operatorOnly && !viewer.isPlatformOperator) return false;
  if (item.supportStaffOnly && !viewer.isSupportStaff) return false;
  if (item.scope && !viewer.hasScope(item.scope)) return false;
  if (item.anyScope !== undefined) {
    // An empty list asks for nothing and would show to everyone: refuse it.
    if (item.anyScope.length === 0) return false;
    if (!item.anyScope.some((scope) => viewer.hasScope(scope))) return false;
  }
  if (item.roles && !hasAnyRole(viewer.roles, item.roles)) return false;
  if (item.exceptRoles && hasAnyRole(viewer.roles, item.exceptRoles))
    return false;
  return true;
}

/** The entries the person is shown, groups narrowed to what they see. */
export function visibleNav(
  entries: readonly NavEntry[],
  viewer: NavViewer,
): NavEntry[] {
  return visibleEntries(entries, viewer, false);
}

/**
 * A group keeps the entries the viewer sees and is dropped when none is left.
 * A group left with one page becomes that page, so nobody opens a section to
 * reach their only item in it; a context's group stays a group whatever its
 * size, because `barNav` reads its `context`.
 */
function visibleEntries(
  entries: readonly NavEntry[],
  viewer: NavViewer,
  nested: boolean,
): NavEntry[] {
  return entries.flatMap((entry): NavEntry[] => {
    if (!isNavGroup(entry))
      return isNavItemVisible(entry, viewer) ? [entry] : [];
    const items = visibleEntries(entry.items, viewer, true);
    if (items.length === 0) return [];
    if (
      (nested || !entry.context) &&
      items.length === 1 &&
      !isNavGroup(items[0]!)
    )
      return items;
    return [{ ...entry, items }];
  });
}

/** Every page in `entries`, groups (and groups inside them) opened up, in order. */
export function navPages(entries: readonly NavEntry[]): NavItem[] {
  return entries.flatMap((entry) =>
    isNavGroup(entry) ? navPages(entry.items) : [entry],
  );
}

/**
 * Every page the person's menu can hold, in the menu's order: `barNav`'s own
 * answer, so the home page shows no card the menu leaves off (UAT 2026-12-28:
 * «Lãnh đạo» had three). A family of flows (two of one team) is on the bar one
 * flow at a time, with a switch to the other: the pages of each count.
 */
export function menuPages(
  visible: readonly NavEntry[],
  viewer: Pick<NavViewer, "hasScope">,
): NavItem[] {
  const lastFlows = contextGroups(visible).flatMap(({ key, context }) =>
    context?.flow ? [{ [context.flow.family]: key }] : [],
  );
  const shown = new Set(
    [{}, ...lastFlows].flatMap((last) =>
      navPages(barNav(visible, viewer, undefined, last).entries),
    ),
  );
  return navPages(visible).filter((page) => shown.has(page));
}

/**
 * The page the path is on: the longest href that matches it, where an `exact`
 * item matches only itself (so `/orders/open` is its own page, not the
 * overview at `/orders`), and an item is also on the address it `opens`,
 * whichever part of that page (`#second`) its link names.
 */
export function currentPage(
  pages: readonly NavItem[],
  pathname: string,
): NavItem | undefined {
  let best: NavItem | undefined;
  for (const page of pages) {
    const matches =
      pathname === page.opens?.split("#")[0] ||
      (page.exact
        ? pathname === page.href
        : pathname === page.href || pathname.startsWith(page.href + "/"));
    if (matches && (!best || page.href.length > best.href.length)) best = page;
  }
  return best;
}

/**
 * The page of another flow at the place the path holds in its own (the switch from one flow's «Pipeline hồ sơ» opens the other's, not its
 * first page). `pages` are the other flow's, `roots` the addresses the flows
 * are shown at (`public-paths.json`'s keys). Undefined where the other flow
 * has no page there (one flow's reports, a case), and the caller opens its first.
 */
export function samePlaceIn(
  pages: readonly NavItem[],
  pathname: string,
  roots: readonly string[],
): NavItem | undefined {
  const rootOf = (href: string) =>
    roots.find((root) => href === root || href.startsWith(root + "/"));
  const from = rootOf(pathname);
  const to = pages.map((page) => rootOf(page.href)).find(Boolean);
  if (from === undefined || to === undefined) return undefined;
  const place = pathname.slice(from.length);
  // The flow's own first address holds every path under it: only itself there.
  return currentPage(
    pages.filter((page) => page.href !== to || place === ""),
    to + place,
  );
}

/** What the navbar draws: the entries, and the context they belong to. */
export interface Bar {
  entries: NavEntry[];
  /** The bounded context the bar is, when it is one. */
  context: NavGroup | null;
  /**
   * Every bounded context the person reaches, a family of flows
   * counted once (the flow shown): more than one, and each is a section of
   * the bar.
   */
  contexts: readonly NavGroup[];
}

/** A platform page the viewer holds the `contextBarScope` of (one, or any of several). */
function keptOnContextBar(
  page: NavItem,
  viewer: Pick<NavViewer, "hasScope"> | undefined,
): boolean {
  const { contextBarScope } = page;
  if (!contextBarScope || !viewer) return false;
  const scopes = Array.isArray(contextBarScope)
    ? contextBarScope
    : [contextBarScope];
  return scopes.some((scope) => viewer.hasScope(scope));
}

/** The bounded contexts among the entries a person sees. */
function contextGroups(visible: readonly NavEntry[]): NavGroup[] {
  return visible.filter(
    (entry): entry is NavGroup => isNavGroup(entry) && !!entry.context,
  );
}

/**
 * The context whose page the path is on. A page two flows of a family share
 * (a «Hộp thư» each opens) is the one the person came from
 * (``lastFlow``), else the first.
 */
function contextOn(
  contexts: readonly NavGroup[],
  pathname: string | undefined,
  lastFlow: Readonly<Record<string, string>>,
): NavGroup | undefined {
  if (pathname === undefined) return undefined;
  const on = contexts.filter(
    (group) => currentPage(navPages([group]), pathname) !== undefined,
  );
  return (
    on.find((g) => lastFlow[g.context?.flow?.family ?? ""] === g.key) ?? on[0]
  );
}

/**
 * The flows of the family the page is on , those
 * the person sees (`visibleNav`'s output), and the one the page is on. Null
 * on a page of no flow. What the switch between flows draws, and what the
 * bar remembers as the last flow.
 */
export function flowsOn(
  visible: readonly NavEntry[],
  pathname: string,
  lastFlow: Readonly<Record<string, string>> = {},
): { family: string; flows: NavGroup[]; active: NavGroup } | null {
  const contexts = contextGroups(visible);
  const active = contextOn(contexts, pathname, lastFlow);
  const family = active?.context?.flow?.family;
  if (!active || !family) return null;
  return {
    family,
    flows: contexts.filter((g) => g.context?.flow?.family === family),
    active,
  };
}

/**
 * The bar for what a person can see (`visibleNav`'s output). Someone who
 * reaches exactly one bounded context and administers nothing works in that
 * context: its pages are the bar and the platform's own pages (an
 * operational person never uses them) are left off, but for a platform page
 * whose `contextBarScope` the viewer holds (Duyệt, for whoever decides).
 * Anyone who administers the tenant or the platform keeps every entry.
 * Someone who reaches several contexts sees them all on one bar, each
 * context its own section , the one the
 * page is on (``pathname``, else the first) as `context`.
 * The flows of one family (`context.flow`) count
 * as one context here: the bar holds one of them, the one the page is on,
 * else the last one the person was on (``lastFlow``, by family), else the
 * first; the pages switch between them (`flowsOn`).
 * Navigation, never authorization: a page left off still answers its URL
 * with the server's decision.
 */
export function barNav(
  visible: readonly NavEntry[],
  viewer?: Pick<NavViewer, "hasScope">,
  pathname?: string,
  lastFlow: Readonly<Record<string, string>> = {},
): Bar {
  const every = contextGroups(visible);
  const onPath = contextOn(every, pathname, lastFlow);
  // One flow of a family: the page's, else the last one, else the first.
  const leftOff = new Set<NavEntry>(
    every.filter((group) => {
      const family = group.context?.flow?.family;
      if (!family) return false;
      const flows = every.filter((g) => g.context?.flow?.family === family);
      const pick =
        flows.find((g) => g === onPath) ??
        flows.find((g) => g.key === lastFlow[family]) ??
        flows[0];
      return group !== pick;
    }),
  );
  const drawn = visible.filter((entry) => !leftOff.has(entry));
  const contexts = every.filter((group) => !leftOff.has(group));
  // A page that administers, wherever it sits (the admin pages are inside
  // "Quản trị", beside the audit log, which does not administer).
  const administers = navPages(drawn).some((page) => page.administration);
  if (contexts.length && !administers) {
    const active = onPath ?? contexts[0]!;
    // Wherever the page sits: one nested in a platform group (knowledge)
    // is kept as well as one at the top ("Duyệt").
    const kept = navPages(drawn).filter((page) =>
      keptOnContextBar(page, viewer),
    );
    // One context: its pages are the bar. Several: each is a section.
    const own = contexts.length === 1 ? active.items : contexts;
    return { entries: [...own, ...kept], context: active, contexts };
  }
  return { entries: [...drawn], context: null, contexts };
}
