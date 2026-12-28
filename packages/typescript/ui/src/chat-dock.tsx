"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { Button, Drawer, Flex, Grid, theme } from "antd";
import { CloseOutlined } from "@ant-design/icons";
import { SHELL_BAR_HEIGHT } from "./theme";

/** The docked conversation's width on a desktop. */
export const CHAT_DOCK_WIDTH = 380;

/** What the shell's bar draws for the conversation on screen. */
export type DockLauncher = {
  label: string;
  open: boolean;
  toggle: () => void;
};

type DockShell = {
  publish: (id: string, launcher: DockLauncher) => void;
  withdraw: (id: string) => void;
};

const DockContext = createContext<DockShell | null>(null);

/**
 * The shell's side of the dock: the conversations a page
 * offers, the last one mounted on top. The bar draws its launcher, and the
 * page narrows by the dock's width while it is open on a desktop.
 */
export function useDockShell(): {
  provider: (children: ReactNode) => ReactNode;
  launcher: DockLauncher | null;
} {
  const [entries, setEntries] = useState<
    { id: string; launcher: DockLauncher }[]
  >([]);
  const shell = useMemo<DockShell>(
    () => ({
      publish: (id, launcher) =>
        setEntries((all) => {
          const at = all.findIndex((e) => e.id === id);
          if (at < 0) return [...all, { id, launcher }];
          const next = [...all];
          next[at] = { id, launcher };
          return next;
        }),
      withdraw: (id) => setEntries((all) => all.filter((e) => e.id !== id)),
    }),
    [],
  );
  return {
    provider: (children) => (
      <DockContext.Provider value={shell}>{children}</DockContext.Provider>
    ),
    launcher: entries.at(-1)?.launcher ?? null,
  };
}

/**
 * A conversation's place in the dock: whether it is open, and its launcher
 * on the shell's bar while `enabled`. Open by default on a desktop when
 * `openOnDesktop` (a case's own conversation); otherwise opened from the bar.
 */
export function useChatDock({
  label,
  enabled = true,
  openOnDesktop = false,
}: {
  label: string;
  enabled?: boolean;
  openOnDesktop?: boolean;
}) {
  const shell = useContext(DockContext);
  const id = useId();
  const lg = Grid.useBreakpoint().lg;
  const [open, setOpen] = useState(false);
  const toggle = useCallback(() => setOpen((o) => !o), []);

  useEffect(() => {
    if (lg === true && openOnDesktop && enabled) setOpen(true);
  }, [lg, openOnDesktop, enabled]);
  useEffect(() => {
    if (!enabled) setOpen(false);
  }, [enabled]);
  useEffect(() => {
    if (!shell) return;
    if (enabled) shell.publish(id, { label, open, toggle });
    else shell.withdraw(id);
  }, [shell, id, enabled, label, open, toggle]);
  useEffect(() => () => shell?.withdraw(id), [shell, id]);

  return { open, setOpen, lg };
}

export type ChatDockPanelProps = {
  /** The conversation's name, the panel's accessible name. */
  label: string;
  /** Drawn at the top: who answers. */
  title: ReactNode;
  open: boolean;
  onClose: () => void;
  /** Undefined until measured; `useChatDock` gives it. */
  lg: boolean | undefined;
  /** Controls beside the close button (a new conversation). */
  actions?: ReactNode;
  /** Wider than `CHAT_DOCK_WIDTH` on a desktop ("Mở rộng"): it then lies
   * over the page instead of narrowing it further. */
  width?: number | string;
  footer?: ReactNode;
  children: ReactNode;
};

/**
 * The conversation itself: docked on the right under the bar from `lg` up,
 * sliding in and out by the theme's motion, kept mounted while closed so an
 * answer still arriving is not lost; a bottom sheet below `lg`
 * (`ui-quality.md`: a sheet on a phone). Its body is a column, so a
 * conversation can fill it and keep its box at the foot.
 */
export function ChatDockPanel({
  label,
  title,
  open,
  onClose,
  lg,
  actions,
  width,
  footer,
  children,
}: ChatDockPanelProps) {
  const { token } = theme.useToken();
  if (lg === undefined) return null;
  if (!lg)
    return (
      <Drawer
        open={open}
        onClose={onClose}
        placement="bottom"
        size="88vh"
        title={title}
        extra={actions}
        footer={footer}
        forceRender
        styles={{
          body: {
            display: "flex",
            flexDirection: "column",
            overflow: "hidden",
          },
        }}
      >
        {children}
      </Drawer>
    );
  return (
    <aside
      aria-label={label}
      aria-hidden={!open}
      inert={!open}
      data-dock-open={open}
      style={{
        position: "fixed",
        insetInlineEnd: 0,
        top: SHELL_BAR_HEIGHT,
        bottom: 0,
        width: width ?? CHAT_DOCK_WIDTH,
        zIndex: 20,
        boxShadow: width ? token.boxShadowSecondary : undefined,
        display: "flex",
        flexDirection: "column",
        background: token.colorBgContainer,
        borderInlineStart: `1px solid ${token.colorBorderSecondary}`,
        transform: open ? "none" : "translateX(100%)",
        visibility: open ? "visible" : "hidden",
        transition: `transform ${token.motionDurationMid} ${token.motionEaseOut}, width ${token.motionDurationMid} ${token.motionEaseOut}, visibility ${token.motionDurationMid}`,
      }}
    >
      <Flex
        align="center"
        justify="space-between"
        gap={8}
        style={{
          padding: `${token.paddingXS}px ${token.paddingSM}px`,
          borderBottom: `1px solid ${token.colorBorderSecondary}`,
        }}
      >
        {title}
        <Flex align="center" gap={4}>
          {actions}
          <Button
            type="text"
            icon={<CloseOutlined aria-hidden />}
            aria-label={`Đóng ${label}`}
            onClick={onClose}
          />
        </Flex>
      </Flex>
      <div
        style={{
          flex: 1,
          // The list and the conversation inside each scroll themselves: one
          // scrollbar, never one inside another.
          minHeight: 0,
          overflow: "hidden",
          padding: token.paddingSM,
          display: "flex",
          flexDirection: "column",
        }}
      >
        {children}
      </div>
      {footer ? (
        <div
          style={{
            padding: token.paddingXS,
            borderTop: `1px solid ${token.colorBorderSecondary}`,
          }}
        >
          {footer}
        </div>
      ) : null}
    </aside>
  );
}
