"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Button,
  ConfigProvider,
  Divider,
  Drawer,
  Grid,
  Layout,
  Menu,
  theme,
  type MenuProps,
} from "antd";
import { AssistantDock, type AssistantDockProps } from "./assistant-dock";
import { StatusSlot } from "./bar-status";
import { CHAT_DOCK_WIDTH, useDockShell } from "./chat-dock";
import { Icon } from "./icons";
import { OfflineBanner } from "./network-status";
import {
  SIDEBAR,
  SIDEBAR_COLLAPSED_WIDTH,
  SIDEBAR_WIDTH,
  sidebarTheme,
} from "./theme";

type NavItems = NonNullable<MenuProps["items"]>;

export interface AppShellProps {
  /** The product mark, usually a link home. */
  brand: ReactNode;
  /** The active workspace (and the way to switch it), beside the brand. */
  workspace?: ReactNode;
  /**
   * The pages, as antd menu items whose labels are the links. A top-level
   * item group (`type: "group"`) is a fixed label over its pages, as the
   * Indigo prototype draws it; an item with `children` inside one is a
   * section that opens and closes.
   */
  navItems: NavItems;
  /** The key of the item for the page on screen, when it is one. */
  selectedKey?: string;
  /** The bar's search, between the workspace and the actions. */
  search?: ReactNode;
  /** What sits at the end of the bar: notifications, account. */
  actions?: ReactNode;
  /**
   * A strip under the bar on every page while a state of the session holds:
   * the support-grant banner. Nothing when absent.
   */
  banner?: ReactNode;
  /**
   * The assistants the contexts registered (`assistant-dock.tsx`): "Hỏi DW"
   * on the bar and the one docked conversation panel. None: no launcher.
   */
  assistant?: Omit<AssistantDockProps, "children">;
  children: ReactNode;
}

/** Where the person's choices for the sidebar are kept, in this browser. */
const COLLAPSED_KEY = "dw.nav.collapsed";
const OPEN_KEY = "dw.nav.open";

function readStored<T>(key: string): T | null {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === null ? null : (JSON.parse(raw) as T);
  } catch {
    return null;
  }
}

/**
 * The keys of the groups that hold `selected`, outermost first: the sidebar
 * opens on the section of the page on screen, the rest closed, until the
 * person opens or closes one themselves.
 */
function pathTo(items: NavItems, selected: string | undefined): string[] {
  if (!selected) return [];
  for (const item of items) {
    if (!item || !("children" in item) || !Array.isArray(item.children))
      continue;
    const children = item.children as NavItems;
    const holds = children.some((child) => child?.key === selected);
    const below = pathTo(children, selected);
    if (holds || below.length) return [String(item.key), ...below];
  }
  return [];
}

function store(key: string, value: unknown) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // A private window or blocked storage: the choice lasts this page only.
  }
}

/**
 * The sidebar folded to its icons: each fixed group label becomes antd's own
 * divider between the groups' pages (a label has no room on the rail), so
 * nothing but antd draws the folded menu (antd's defaults
 * and the theme's tokens, no CSS inside its components).
 */
function foldGroups(items: NavItems): NavItems {
  return items.flatMap((item, index) =>
    item && "type" in item && item.type === "group"
      ? [
          ...(index > 0
            ? [{ type: "divider" as const, key: `${String(item.key)}:fold` }]
            : []),
          ...((item.children ?? []) as NavItems),
        ]
      : [item],
  );
}

/**
 * Every group's key, nested ones included: the drawer opens with every
 * section open.
 */
function groupKeys(items: NavItems): string[] {
  return items.flatMap((item) =>
    item && "children" in item && Array.isArray(item.children)
      ? [String(item.key), ...groupKeys(item.children as NavItems)]
      : [],
  );
}

/**
 * The one shell every screen renders in (CLAUDE.md "Web UI"; Indigo Pulse 2026-12-08): the dark sidebar on the left, the
 * full height of the window, with the brand and the workspace at its head and
 * the pages grouped by the work they serve under fixed labels (the prototype's sidebar; a section inside a group opens and closes), the
 * whole sidebar folding to a rail of its icons; over the page a bar with
 * search, "Hỏi DW", notifications and the account; and the
 * one chat panel docked on the right (`assistant-dock.tsx`, the assistants
 * the contexts registered), the page narrowing
 * while it is open. Below the `lg` breakpoint the sidebar is a drawer and the
 * conversation a bottom sheet. Tailwind's `lg` is antd's `screenLG`
 * (`globals.css`), so every `lg:` layout switches at the same width.
 * Under the bar, the offline banner whenever the browser has no network.
 */
export function AppShell({
  brand,
  workspace,
  navItems,
  selectedKey,
  search,
  actions,
  banner,
  assistant,
  children,
}: AppShellProps) {
  const { token } = theme.useToken();
  const lg = Grid.useBreakpoint().lg;
  const dock = useDockShell();
  const [status, setStatus] = useState<HTMLElement | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const allGroups = useMemo(() => groupKeys(navItems), [navItems]);
  const onScreen = useMemo(
    () => pathTo(navItems, selectedKey),
    [navItems, selectedKey],
  );
  const [openKeys, setOpenKeys] = useState<string[] | null>(null);
  const selectedKeys = selectedKey ? [selectedKey] : [];

  // Read after mount: the server renders the default, so hydration matches.
  useEffect(() => {
    setCollapsed(readStored<boolean>(COLLAPSED_KEY) === true);
    const open = readStored<unknown>(OPEN_KEY);
    if (Array.isArray(open))
      setOpenKeys(open.filter((k): k is string => typeof k === "string"));
  }, []);

  const fold = () => {
    setCollapsed((c) => {
      store(COLLAPSED_KEY, !c);
      return !c;
    });
  };
  const launcher = dock.launcher;
  const docked = lg === true && launcher?.open === true;

  return dock.provider(
    <AssistantDock
      assistants={assistant?.assistants ?? []}
      pathname={assistant?.pathname ?? ""}
      memoryKey={assistant?.memoryKey}
      request={assistant?.request}
    >
      <Layout hasSider className="min-h-dvh">
        <ConfigProvider theme={sidebarTheme}>
          <Layout.Sider
            className="hidden lg:block"
            theme="dark"
            width={SIDEBAR_WIDTH}
            collapsedWidth={SIDEBAR_COLLAPSED_WIDTH}
            collapsed={collapsed}
            trigger={null}
            style={{
              position: "sticky",
              top: 0,
              height: "100dvh",
              borderInlineEnd: `1px solid ${SIDEBAR.border}`,
            }}
          >
            {/* The pages scroll; the fold stays at the sider's foot (not beside the brand). */}
            <div className="flex h-full flex-col">
              {lg ? (
                <div
                  className="flex flex-col gap-2"
                  style={{ padding: token.paddingSM, paddingBottom: 0 }}
                >
                  {/* Folded, the brand shows its mark; its name stays its
                    accessible name. It must not wrap: clipped to the mark's
                    width, a wrapping name stood one word per line, a box
                    hundreds of pixels tall that pushed the pages down the
                    rail and made it scroll. */}
                  <div
                    className={
                      collapsed
                        ? "w-9 self-center overflow-hidden whitespace-nowrap"
                        : "min-w-0"
                    }
                  >
                    {brand}
                  </div>
                  {workspace && !collapsed ? (
                    <div className="min-w-0">{workspace}</div>
                  ) : null}
                </div>
              ) : null}
              <nav
                aria-label="Điều hướng chính"
                // Up and down only, and with no bar drawn:
                // a long nav scrolls by wheel, touch and focus; a bar beside
                // it narrowed the 60px rail and looked like a second frame.
                className="min-h-0 flex-1 overflow-x-hidden overflow-y-auto"
                style={{
                  paddingBlock: token.paddingXS,
                  scrollbarWidth: "none",
                }}
              >
                <Menu
                  mode="inline"
                  theme="dark"
                  inlineIndent={12}
                  items={collapsed ? foldGroups(navItems) : navItems}
                  selectedKeys={selectedKeys}
                  {...(collapsed
                    ? {}
                    : {
                        // A section holding the page on screen is always open.
                        openKeys: [
                          ...new Set([...(openKeys ?? []), ...onScreen]),
                        ],
                        onOpenChange: (keys: string[]) => {
                          setOpenKeys(keys);
                          store(OPEN_KEY, keys);
                        },
                      })}
                  className="border-e-0"
                />
              </nav>
              <div
                style={{
                  borderTop: `1px solid ${SIDEBAR.border}`,
                  padding: token.paddingXS,
                }}
              >
                <Button
                  type="text"
                  block
                  icon={
                    <Icon
                      name="chev-l"
                      style={collapsed ? { transform: "scaleX(-1)" } : {}}
                    />
                  }
                  aria-label={collapsed ? "Mở rộng menu" : "Thu gọn menu"}
                  aria-expanded={!collapsed}
                  onClick={fold}
                  className={collapsed ? undefined : "justify-start!"}
                >
                  {collapsed ? null : "Thu gọn menu"}
                </Button>
              </div>
            </div>
          </Layout.Sider>
          <Drawer
            title="Menu"
            placement="left"
            size="min(20rem, 86vw)"
            open={drawerOpen}
            onClose={() => setDrawerOpen(false)}
          >
            {workspace ? (
              <div className="mb-3 sm:hidden">{workspace}</div>
            ) : null}
            {search ? <div className="mb-3 md:hidden">{search}</div> : null}
            <nav aria-label="Điều hướng chính">
              <Menu
                mode="inline"
                theme="dark"
                inlineIndent={12}
                items={navItems}
                selectedKeys={selectedKeys}
                defaultOpenKeys={allGroups}
                onClick={() => setDrawerOpen(false)}
                className="border-e-0"
              />
            </nav>
          </Drawer>
        </ConfigProvider>
        <Layout>
          <Layout.Header className="sticky top-0 z-30 flex items-center gap-2 border-b sm:gap-3">
            <Button
              type="text"
              className="lg:hidden"
              icon={<Icon name="menu" />}
              aria-label="Mở menu"
              aria-expanded={drawerOpen}
              onClick={() => setDrawerOpen(true)}
            />
            {/* Below lg the sidebar is a drawer: the brand and the
              workspace sit in the bar instead, drawn in one place only. */}
            {lg ? null : (
              <>
                <div className="flex shrink-0 items-center">{brand}</div>
                {workspace ? (
                  <>
                    <Divider
                      orientation="vertical"
                      className="hidden sm:block"
                    />
                    <div className="hidden min-w-0 shrink sm:flex">
                      {workspace}
                    </div>
                  </>
                ) : null}
              </>
            )}
            {/* What the page's context says of its worker (`BarStatus`), on
              the left, opposite the search. */}
            <div
              ref={setStatus}
              className="flex min-w-0 flex-1 items-center leading-normal"
            />
            <div className="hidden w-64 min-w-0 shrink items-center justify-end leading-normal md:flex xl:w-80">
              {search}
            </div>
            <div className="ml-auto flex shrink-0 items-center gap-3">
              {launcher ? (
                <Button
                  type={launcher.open ? "primary" : "text"}
                  icon={<Icon name="chat" />}
                  aria-label={launcher.label}
                  aria-pressed={launcher.open}
                  onClick={launcher.toggle}
                >
                  <span className="hidden xl:inline">{launcher.label}</span>
                </Button>
              ) : null}
              {actions}
            </div>
          </Layout.Header>
          {/* The bar keeps the full width; only what is under it narrows
            for the docked chat, which starts under the bar. Narrowing the
            bar as well pushed its actions aside and left a blank strip
            over the chat. */}
          <div
            className="flex min-w-0 flex-1 flex-col"
            style={{
              paddingInlineEnd: docked ? CHAT_DOCK_WIDTH : 0,
              transition: `padding ${token.motionDurationMid} ${token.motionEaseOut}`,
            }}
          >
            <OfflineBanner />
            {banner}
            <Layout.Content className="min-w-0 px-4 py-4 sm:px-5 lg:px-6">
              <div className="mx-auto w-full max-w-[100rem]">
                <StatusSlot.Provider value={status}>
                  {children}
                </StatusSlot.Provider>
              </div>
            </Layout.Content>
          </div>
        </Layout>
      </Layout>
    </AssistantDock>,
  );
}
