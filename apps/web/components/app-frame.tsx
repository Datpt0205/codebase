"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Button,
  Card,
  Flex,
  Spin,
  theme,
  Typography,
  type GlobalToken,
  type MenuProps,
} from "antd";
import { LogoutOutlined } from "@ant-design/icons";
import { AppShell, SIDEBAR } from "@dw/ui";
import { useAssistants } from "../lib/assistants/registry";
import { useAuth } from "../lib/auth/auth-context";
import { isSignInFree } from "../lib/auth/public-paths";
import { useNavBadges } from "../lib/nav/badges";
import { NAV } from "../lib/nav/registry";
import { isNavGroup, type NavEntry, type NavItem } from "../lib/nav/types";
import {
  barNav,
  currentPage,
  flowsOn,
  navPages,
  visibleNav,
} from "../lib/nav/visibility";
import { FirstSetupGate } from "./first-setup";
import { LoginScreen } from "./login-screen";
import { NotificationBell } from "./notification-bell";
import { PushRenewal } from "./push-settings";
import { SessionChip } from "./session-chip";
import { WorkspaceSwitcher } from "./workspace-switcher";
import { BrandMark } from "./brand-mark";
import { GlobalSearch } from "./global-search";
import { SessionExpiryBanner } from "./session-expiry-banner";
import { SupportBannerSlot } from "./support-banner";
import { useSupportGrant } from "../lib/support/session";

function CenteredCard({ children }: { children: ReactNode }) {
  return (
    <Flex align="center" justify="center" className="min-h-screen p-6">
      <Card className="w-full max-w-md text-center">{children}</Card>
    </Flex>
  );
}

function FullScreenSpin({ tip }: { tip: string }) {
  return (
    <Flex
      align="center"
      justify="center"
      gap="small"
      className="min-h-screen"
      role="status"
    >
      <Spin />
      <Typography.Text type="secondary">{tip}</Typography.Text>
    </Flex>
  );
}

type MenuItems = NonNullable<MenuProps["items"]>;

/** A page as a menu item: its label is the link, so it opens in a new tab,
 * can be copied, and works from the keyboard (antd focuses the link). A count
 * sits at the row's end, as the prototype draws it, with its meaning in the
 * link's name. */
function pageItem(
  page: NavItem,
  current: string | undefined,
  badges: Record<string, number>,
  token: GlobalToken,
): MenuItems[number] {
  const Icon = page.icon;
  const count = page.badgeKey ? badges[page.badgeKey] : undefined;
  return {
    key: page.href,
    icon: <Icon className="size-4" aria-hidden />,
    label: (
      <Link
        href={page.opens ?? page.href}
        aria-current={page.href === current ? "page" : undefined}
        aria-label={count ? `${page.label} (${count})` : undefined}
        className="flex items-center gap-2"
      >
        <span className="min-w-0 flex-1 truncate">{page.label}</span>
        {count ? (
          <span
            aria-hidden
            className="shrink-0 px-1.5 text-center tabular-nums"
            style={{
              // On the dark sidebar, on any row (theme.test.ts measures it).
              minWidth: token.controlHeightXS + token.sizeXXS,
              lineHeight: `${token.controlHeightXS}px`,
              borderRadius: token.borderRadiusXS,
              backgroundColor: SIDEBAR.count,
              color: SIDEBAR.text,
              fontSize: token.fontSizeSM,
              fontWeight: token.fontWeightStrong,
            }}
          >
            {count > 99 ? "99+" : count}
          </span>
        ) : null}
      </Link>
    ),
  };
}

/** The word over the pages that lead the sidebar, before any group. */
const LEAD_GROUP = "Chung";

/**
 * The sidebar as the Indigo prototype draws it: each
 * top-level group a fixed label over its pages (antd's item group), the
 * pages that lead the bar under "Chung"; a group inside a group is a section that opens and closes.
 */
function sidebarItems(
  entries: readonly NavEntry[],
  current: string | undefined,
  badges: Record<string, number>,
  token: GlobalToken,
): MenuItems {
  // Every loose page goes under the one "Chung" that leads the bar, wherever
  // it sits in the entries: a one-context bar puts the platform pages it
  // keeps ("Duyệt") after the context's groups, which
  // drew a second "Chung" under the same key.
  const lead = entries.filter((entry): entry is NavItem => !isNavGroup(entry));
  const items: MenuItems = lead.length
    ? [
        {
          type: "group",
          key: "group:lead",
          label: LEAD_GROUP,
          children: lead.map((page) => pageItem(page, current, badges, token)),
        },
      ]
    : [];
  for (const entry of entries) {
    if (!isNavGroup(entry)) continue;
    items.push({
      type: "group",
      key: `group:${entry.key}`,
      label: entry.label,
      children: menuItems(entry.items, current, badges, token),
    });
  }
  return items;
}

function menuItems(
  entries: readonly NavEntry[],
  current: string | undefined,
  badges: Record<string, number>,
  token: GlobalToken,
): MenuItems {
  return entries.map((entry) => {
    if (!isNavGroup(entry)) return pageItem(entry, current, badges, token);
    const Icon = entry.icon;
    return {
      key: `group:${entry.key}`,
      icon: <Icon className="size-4" aria-hidden />,
      label: entry.label,
      // A group may hold groups: a submenu inside it.
      children: menuItems(entry.items, current, badges, token),
    };
  });
}

/** Auth gate + application shell. Children render only once a workspace is
 * active; every other state gets a dedicated full-screen view. */
export function AppFrame({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const { status, error, logout, active, isPlatformOperator, isSupportStaff } =
    auth;
  const pathname = usePathname();
  const router = useRouter();
  const badges = useNavBadges();
  // A grant open in this tab: its pages are reached through it.
  const grant = useSupportGrant();
  const { token } = theme.useToken();
  const assistants = useAssistants();
  const request = useAssistantRequest(pathname);

  // The nav the user can actually reach, and the bar drawn from it: a
  // context's own pages for someone whose work is that context alone.
  const visible = useMemo(() => visibleNav(NAV, auth), [auth]);
  // The flow of a family the person was last on,
  // which the bar keeps on a page of no flow ("Duyệt", the home page).
  const [lastFlow, setLastFlow] = useState<Record<string, string>>({});
  const flow = useMemo(
    () => flowsOn(visible, pathname, lastFlow),
    [visible, pathname, lastFlow],
  );
  useEffect(() => {
    if (!flow) return;
    const { family, active } = flow;
    setLastFlow((last) =>
      last[family] === active.key ? last : { ...last, [family]: active.key },
    );
  }, [flow]);
  const bar = useMemo(
    () => barNav(visible, auth, pathname, lastFlow),
    [visible, auth, pathname, lastFlow],
  );
  const nav = bar.entries;
  const pages = useMemo(() => navPages(nav), [nav]);
  // Where the logo points.
  const home = pages[0]?.href ?? "/";
  const page = currentPage(pages, pathname);
  const current = page?.unlitOn?.includes(pathname) ? undefined : page?.href;
  const brandProduct =
    bar.contexts.length === 1 ? bar.context?.context?.product : undefined;

  // Where to send the user when the page they are on isn't one they can use.
  const redirectTo = useMemo(() => {
    if (status !== "ready") return null;
    // A Platform Operator with no tenant membership (ADR-002) belongs on the
    // provisioning area — every other page needs a workspace context.
    if (!active && isPlatformOperator && !pathname.startsWith("/platform")) {
      return "/platform";
    }
    // A support staff member with no membership of their own (ADR 0024)
    // works only through the grants listed on /support.
    if (
      !active &&
      !isPlatformOperator &&
      isSupportStaff &&
      !grant &&
      !pathname.startsWith("/support")
    ) {
      return "/support";
    }
    return null;
  }, [status, active, isPlatformOperator, isSupportStaff, grant, pathname]);

  useEffect(() => {
    if (redirectTo) router.replace(redirectTo);
  }, [redirectTo, router]);

  // The dev-login page renders outside the gate (it is how you authenticate),
  // and so does a page opened without signing in (first setup).
  if (pathname === "/dev-login" || isSignInFree(pathname))
    return <>{children}</>;

  if (status === "loading") return <FullScreenSpin tip="Đang tải…" />;

  if (status === "unauthenticated") return <LoginScreen />;

  if (status === "error") {
    return (
      <CenteredCard>
        <Typography.Title level={4}>
          Không kết nối được máy chủ
        </Typography.Title>
        <Typography.Paragraph type="secondary">{error}</Typography.Paragraph>
        <Flex justify="center" gap="small">
          <Button type="primary" onClick={() => window.location.reload()}>
            Thử lại
          </Button>
          <Button onClick={logout}>Đăng xuất</Button>
        </Flex>
      </CenteredCard>
    );
  }

  if (status === "no-workspace") {
    // A deployment waiting for its first operator asks for the setup code
    // instead (first-setup.tsx).
    return (
      <FirstSetupGate
        checking={<FullScreenSpin tip="Đang tải…" />}
        fallback={
          <CenteredCard>
            <Typography.Title level={4}>
              Bạn chưa thuộc không gian làm việc nào
            </Typography.Title>
            <Typography.Paragraph type="secondary">
              Bạn đã đăng nhập nhưng chưa được thêm vào không gian làm việc nào.
              Hãy nhờ quản trị viên của công ty cấp quyền.
            </Typography.Paragraph>
            <Button icon={<LogoutOutlined aria-hidden />} onClick={logout}>
              Đăng xuất
            </Button>
          </CenteredCard>
        }
      />
    );
  }

  // status === "ready". While a redirect is pending, hold a loader instead of
  // mounting a page the user can't use — that is what stops its data calls from
  // firing a 403 (and a toast) before the redirect lands.
  if (redirectTo) return <FullScreenSpin tip="Đang chuyển…" />;
  return (
    <>
      <AppShell
        brand={
          // Several contexts are sections of one bar (visibility.ts barNav),
          // so the brand names a product only for someone with one.
          <Link
            href={home}
            aria-label={
              brandProduct
                ? `Digital Worker · ${brandProduct}, về trang đầu`
                : "Digital Worker, về trang đầu"
            }
            className="flex items-center gap-2"
          >
            <BrandMark product={brandProduct} />
          </Link>
        }
        workspace={<WorkspaceSwitcher />}
        navItems={sidebarItems(nav, current, badges, token)}
        selectedKey={current}
        search={<GlobalSearch pages={pages} />}
        assistant={{
          assistants,
          pathname,
          memoryKey: auth.principalId
            ? `dw.assistant.last:${auth.principalId}`
            : undefined,
          request,
        }}
        banner={
          <>
            <SessionExpiryBanner />
            <SupportBannerSlot />
          </>
        }
        actions={
          <>
            <NotificationBell />
            <PushRenewal />
            <SessionChip
              contextPrefix={bar.context?.context?.roleKeyPrefix ?? null}
            />
          </>
        }
      >
        {children}
      </AppShell>
    </>
  );
}

/**
 * The chat panel asked for by the address (`?hoi=<assistant>`, a session with
 * `&phien=`).
 * Read from the address as each page arrives, so the panel opens once per
 * arrival.
 */
function useAssistantRequest(pathname: string) {
  const [request, setRequest] = useState<{
    assistant: string;
    session: string | null;
    at: string;
  } | null>(null);
  useEffect(() => {
    const query = new URLSearchParams(window.location.search);
    const assistant = query.get("hoi");
    if (assistant)
      setRequest({
        assistant,
        session: query.get("phien"),
        at: `${pathname}?${query}`,
      });
  }, [pathname]);
  return request;
}
