"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ComponentType,
  type ReactNode,
} from "react";
import {
  Avatar,
  Badge,
  Button,
  Collapse,
  Empty,
  Flex,
  Input,
  Segmented,
  Skeleton,
  Tag,
  theme,
  Tooltip,
  Typography,
} from "antd";
import {
  ArrowLeftOutlined,
  CompressOutlined,
  ExpandOutlined,
  FolderOpenOutlined,
  MessageOutlined,
  PlusOutlined,
  PushpinFilled,
  PushpinOutlined,
  RobotOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import { ChatDockPanel, useChatDock } from "./chat-dock";
import { useOnline } from "./network-status";

/** The launcher's words on the bar, and the panel's name. */
export const DOCK_LABEL = "Hỏi DW";
/** The words for starting a new general conversation, wherever it is
 * offered. "chung" says it is not a case's (the cases'
 * conversations come first, the general one is a bonus). */
export const NEW_CHAT_LABEL = "Trò chuyện chung mới";
/** The two kinds of conversation, as the list and the bar name them. */
const CASE_WORD = "Hồ sơ";
const GENERAL_WORD = "Trò chuyện chung";
/** The panel's width while expanded on a desktop ("Mở rộng"). */
const EXPANDED_WIDTH = "min(1040px, calc(100vw - 96px))";
/** The list's column while expanded. */
const LIST_COLUMN = 320;
/** How long the search waits after the last key before asking. */
const SEARCH_DELAY_MS = 300;

/** A time as the list shows it: relative, the absolute one on hover. */
export type DockWhen = {
  /** "2 giờ trước". */
  relative: string;
  /** "09:00 14/10/2026 (giờ Việt Nam)". */
  absolute: string;
  /** The instant, for `<time dateTime>`. */
  at: string;
};

/** A case's conversation as the list draws it; the context words it. */
export type DockThread = {
  /** The context's key for the case, stable. */
  key: string;
  /** What people remember: the customer (shortened when long)... */
  title: string;
  /** ...and the case's number, never shortened ("PO 100103603"). */
  reference: string;
  /** Its state, in words. */
  state: string;
  when: DockWhen;
  /** What waits on the reader, in words ("Chờ bạn tự kiểm"); null: nothing. */
  waiting: string | null;
  /** An answer kept after the reader last looked. */
  unread: boolean;
  /** How many of the worker's messages and answers the reader has not
   * seen, as a messenger counts them. */
  unreadCount: number;
  /** The first words of its last message, on one line; null: none, or
   * none the list may show. */
  preview: string | null;
  /** The reader pinned it to the top. */
  pinned: boolean;
  /** It waits on nobody any more: folded under "Cũ hơn", unless pinned. */
  closed: boolean;
};

/** A general conversation, named by its first question. */
export type DockSession = { key: string; title: string; when: DockWhen };

/** What the panel shows: a new general conversation, one of them, or a
 * case's. A null title is learnt once the conversation has loaded. */
export type DockTarget =
  | { kind: "new" }
  | { kind: "session" | "thread"; key: string; title: string | null };

export type DockListProps = {
  /** The search, already settled (typed, then a pause). */
  query: string;
  /** What is open now, marked in the list. */
  current: DockTarget | null;
  onOpen: (target: DockTarget) => void;
  onNew: () => void;
  onClearQuery: () => void;
};

export type DockConversationProps = {
  target: DockTarget;
  /** What a page registered for this case (`useDockThread`), its own
   * controls say; undefined when no page on screen holds it. */
  extras: unknown;
  /** The panel is closed, or another conversation is in front: an answer
   * landing then is told, and its "Mở" calls `onOpen`. */
  closed: boolean;
  onOpen: () => void;
  /** The conversation learnt its id (a new one's first answer) or its title. */
  onTarget: (target: DockTarget) => void;
  /** Opens a case's conversation in the panel (a case named in an answer). */
  openThread: (key: string, title: string | null) => void;
};

/**
 * A bounded context's assistant, registered with the shell (`AppShell`'s
 * `assistants`): who it is, which pages it is the default on, and the two
 * regions it draws, its list and a conversation. The shell decides nothing
 * about a context: it draws the frame, switches between the assistants the
 * person may use, and remembers the last one used. Each conversation belongs
 * to one assistant; nothing here reads a question to pick one.
 */
export type DockAssistant = {
  /** The context's own key. */
  id: string;
  /** The switch's label, the worker's name. */
  short: string;
  /** Who answers: "Trợ lý" and the worker's name. */
  name: string;
  /** Pages under these paths open with this assistant. */
  paths: readonly string[];
  /** The search box's example. */
  searchHint: string;
  List: ComponentType<DockListProps>;
  Conversation: ComponentType<DockConversationProps>;
};

/** A page's (or a list item's) case, registered with the dock. */
type Registered = {
  id: string;
  assistant: string;
  key: string;
  title: string | null;
  extras: unknown;
  page: boolean;
};

type DockApi = {
  register: (entry: Registered) => void;
  withdraw: (id: string) => void;
  openThread: (assistant: string, key: string, title: string | null) => void;
  /** Something in the conversation opened a part of the page: below `lg`,
   * where the conversation is a sheet over the page, the sheet closes. */
  showPage: () => void;
};

const DockApiContext = createContext<DockApi | null>(null);

/**
 * A case's conversation offered by what is on screen: its controls
 * (`extras`) reach the conversation while it is mounted. With `page`, it is
 * the page's own case: the dock opens at it by default, docked open on a
 * desktop as the page arrives. Outside a dock it does nothing.
 */
export function useDockThread({
  assistant,
  threadKey,
  title = null,
  extras,
  page = false,
}: {
  assistant: string;
  threadKey: string;
  title?: string | null;
  extras?: unknown;
  page?: boolean;
}): { open: () => void } {
  const dock = useContext(DockApiContext);
  const id = useId();
  useEffect(() => {
    dock?.register({ id, assistant, key: threadKey, title, extras, page });
  }, [dock, id, assistant, threadKey, title, extras, page]);
  useEffect(() => () => dock?.withdraw(id), [dock, id]);
  return {
    open: () => dock?.openThread(assistant, threadKey, title),
  };
}

/** Opens a case's conversation in the dock from anywhere under the shell, or
 * gives the page its place back; null outside one. */
export function useAssistantDock(): Pick<
  DockApi,
  "openThread" | "showPage"
> | null {
  return useContext(DockApiContext);
}

/** What the panel holds per assistant: what is open, and its mount. */
type Held = { target: DockTarget | null; instance: number };

function readLast(key: string | undefined): string | null {
  if (!key) return null;
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function storeLast(key: string | undefined, id: string) {
  if (!key) return;
  try {
    window.localStorage.setItem(key, id);
  } catch {
    // A private window or blocked storage: remembered for this page only.
  }
}

function sameTarget(a: DockTarget | null, b: DockTarget | null): boolean {
  if (!a || !b) return a === b;
  if (a.kind === "new" || b.kind === "new") return a.kind === b.kind;
  return a.kind === b.kind && a.key === b.key;
}

export type AssistantDockProps = {
  /** The assistants this person may use (each context checked its own
   * scope); none: no launcher at all. */
  assistants: readonly DockAssistant[];
  /** The page on screen, for the default assistant. */
  pathname: string;
  /** Where this person's last used assistant is kept, in this browser. */
  memoryKey?: string;
  /** Opened from a link (an old "Hỏi đáp" address): the assistant, and a
   * general conversation of theirs; `at` tells two requests apart. */
  request?: { assistant: string; session: string | null; at: string } | null;
  children: ReactNode;
};

/**
 * The one chat panel: "Hỏi DW" on the bar of every page
 * opens it docked on the right from `lg` up, a bottom sheet below. It holds
 * the assistants the person may use, a switch at the top when there are
 * two, opening with the page's own , else the one used last.
 * Each lists the person's conversations, general ones and their cases', and
 * opens any of them here; a case page opens its own. "Mở rộng" widens it to
 * the list beside the conversation. Conversations stay mounted while it is
 * closed or another is in front, so an answer still arriving is not lost.
 */
export function AssistantDock({
  assistants,
  pathname,
  memoryKey,
  request,
  children,
}: AssistantDockProps) {
  const [entries, setEntries] = useState<Registered[]>([]);
  const [chosen, setChosen] = useState<string | null>(null);
  const [held, setHeld] = useState<Record<string, Held>>({});
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [settled, setSettled] = useState<Record<string, string>>({});
  const [expanded, setExpanded] = useState(false);
  const [mounted, setMounted] = useState(false);
  const { open, setOpen, lg } = useChatDock({
    label: DOCK_LABEL,
    enabled: assistants.length > 0,
  });

  const allowed = useCallback(
    (id: string | null | undefined) =>
      id ? assistants.find((a) => a.id === id) : undefined,
    [assistants],
  );
  const active = allowed(chosen) ?? assistants[0];
  const page = [...entries]
    .reverse()
    .find((e) => e.page && allowed(e.assistant));

  const choose = useCallback(
    (id: string) => {
      setChosen(id);
      storeLast(memoryKey, id);
    },
    [memoryKey],
  );
  const show = useCallback((assistant: string, target: DockTarget | null) => {
    setHeld((all) => {
      const now = all[assistant] ?? { target: null, instance: 0 };
      if (sameTarget(now.target, target) && target?.kind !== "new") return all;
      return {
        ...all,
        [assistant]: { target, instance: now.instance + 1 },
      };
    });
  }, []);

  // Opening: the page's case, else the page's assistant, else the last used.
  const wasOpen = useRef(false);
  useEffect(() => {
    if (open && !wasOpen.current) {
      setMounted(true);
      if (page) {
        choose(page.assistant);
        show(page.assistant, {
          kind: "thread",
          key: page.key,
          title: page.title,
        });
      } else {
        const byPath = assistants.find((a) =>
          a.paths.some((p) => pathname === p || pathname.startsWith(`${p}/`)),
        );
        const last = allowed(readLast(memoryKey));
        const pick = byPath ?? last ?? assistants[0];
        if (pick) setChosen(pick.id);
      }
    }
    wasOpen.current = open;
    // Only the opening decides; later moves are the person's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // A case page arriving docks its conversation open on a desktop.
  const pageKey = page ? `${page.assistant}:${page.key}` : null;
  const shownPage = useRef<string | null>(null);
  useEffect(() => {
    if (!page || pageKey === shownPage.current || lg !== true) return;
    shownPage.current = pageKey;
    choose(page.assistant);
    show(page.assistant, { kind: "thread", key: page.key, title: page.title });
    setOpen(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pageKey, lg]);

  // An old "Hỏi đáp" address: open at what it named.
  useEffect(() => {
    if (!request || !allowed(request.assistant)) return;
    choose(request.assistant);
    show(
      request.assistant,
      request.session
        ? { kind: "session", key: request.session, title: null }
        : null,
    );
    setOpen(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [request?.at, request?.assistant]);

  // The search asks once typing pauses.
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(typed), SEARCH_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [typed]);

  const sheet = useRef(false);
  sheet.current = lg !== true;
  const api = useMemo<DockApi>(
    () => ({
      register: (entry) =>
        setEntries((all) => {
          const at = all.findIndex((e) => e.id === entry.id);
          if (at < 0) return [...all, entry];
          const next = [...all];
          next[at] = entry;
          return next;
        }),
      withdraw: (id) => setEntries((all) => all.filter((e) => e.id !== id)),
      openThread: (assistant, key, title) => {
        choose(assistant);
        show(assistant, { kind: "thread", key, title });
        setOpen(true);
      },
      showPage: () => {
        if (sheet.current) setOpen(false);
      },
    }),
    [choose, show, setOpen],
  );

  const wide = expanded && lg === true;
  const current = active ? (held[active.id]?.target ?? null) : null;

  const listOf = (a: DockAssistant) => (
    <DockListFrame
      assistant={a}
      typed={typed[a.id] ?? ""}
      onType={(text) => setTyped((all) => ({ ...all, [a.id]: text }))}
      query={(settled[a.id] ?? "").trim()}
      current={held[a.id]?.target ?? null}
      onOpen={(target) => show(a.id, target)}
      onNew={() => show(a.id, { kind: "new" })}
    />
  );

  return (
    <DockApiContext.Provider value={api}>
      {children}
      {assistants.length && mounted && active ? (
        <ChatDockPanel
          label={DOCK_LABEL}
          title={<DockTitle name={active.name} />}
          open={open}
          onClose={() => setOpen(false)}
          lg={lg}
          width={wide ? EXPANDED_WIDTH : undefined}
          actions={
            <>
              <Tooltip title={NEW_CHAT_LABEL}>
                <Button
                  type="text"
                  icon={<PlusOutlined aria-hidden />}
                  aria-label={NEW_CHAT_LABEL}
                  onClick={() => show(active.id, { kind: "new" })}
                />
              </Tooltip>
              {lg ? (
                <Tooltip title={expanded ? "Thu nhỏ" : "Mở rộng"}>
                  <Button
                    type="text"
                    icon={
                      expanded ? (
                        <CompressOutlined aria-hidden />
                      ) : (
                        <ExpandOutlined aria-hidden />
                      )
                    }
                    aria-label={expanded ? "Thu nhỏ" : "Mở rộng"}
                    aria-pressed={expanded}
                    onClick={() => setExpanded((e) => !e)}
                  />
                </Tooltip>
              ) : null}
            </>
          }
        >
          {assistants.length > 1 ? (
            <Segmented
              block
              value={active.id}
              onChange={(id) => choose(String(id))}
              aria-label="Chọn trợ lý"
              options={assistants.map((a) => ({ value: a.id, label: a.short }))}
              className="mb-2 shrink-0"
            />
          ) : null}
          <div className="flex min-h-0 flex-1">
            {wide || !current ? (
              <div
                className="flex min-h-0 flex-col overflow-y-auto"
                style={
                  wide ? { width: LIST_COLUMN, flexShrink: 0 } : { flex: 1 }
                }
              >
                {listOf(active)}
              </div>
            ) : null}
            {assistants.map((a) => {
              const mine = held[a.id];
              const front = a.id === active.id && (wide || current !== null);
              if (!mine?.target) {
                return a.id === active.id && wide ? (
                  <Empty
                    key={a.id}
                    className="flex-1 self-center"
                    image={Empty.PRESENTED_IMAGE_SIMPLE}
                    description="Chọn một cuộc trò chuyện bên trái, hoặc bắt đầu cuộc mới."
                  />
                ) : null;
              }
              const target = mine.target;
              const extras =
                target.kind === "thread"
                  ? [...entries]
                      .reverse()
                      .find((e) => e.assistant === a.id && e.key === target.key)
                      ?.extras
                  : undefined;
              return (
                <div
                  key={a.id}
                  hidden={!front}
                  className="min-w-0 flex-1 flex-col"
                  style={{
                    display: front ? "flex" : "none",
                    paddingInlineStart: wide ? 12 : 0,
                  }}
                >
                  <ConversationBar
                    target={target}
                    onBack={wide ? undefined : () => show(a.id, null)}
                  />
                  {/* Only the conversation scrolls: the bar
                      and its way back stay on top however long it runs, and
                      nothing scrolls into view under the box at its foot. */}
                  <div className="flex min-h-0 flex-1 flex-col overflow-x-hidden overflow-y-auto">
                    <a.Conversation
                      key={mine.instance}
                      target={target}
                      extras={extras}
                      closed={!open || !front}
                      onOpen={() => {
                        choose(a.id);
                        setOpen(true);
                      }}
                      onTarget={(next) =>
                        setHeld((all) => ({
                          ...all,
                          [a.id]: { target: next, instance: mine.instance },
                        }))
                      }
                      openThread={(key, title) =>
                        api.openThread(a.id, key, title)
                      }
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </ChatDockPanel>
      ) : null}
    </DockApiContext.Provider>
  );
}

/** Who answers, and whether this browser can reach it. */
function DockTitle({ name }: { name: string }) {
  const { token } = theme.useToken();
  const online = useOnline();
  return (
    <Flex align="center" gap={10}>
      <Avatar
        icon={<RobotOutlined aria-hidden />}
        style={{ backgroundColor: token.colorPrimary }}
      />
      <Flex vertical>
        <Flex align="center" gap={6}>
          <Typography.Text strong>{name}</Typography.Text>
          <Tag>AI</Tag>
        </Flex>
        <Badge
          status={online ? "success" : "default"}
          text={online ? "Đang kết nối" : "Mất kết nối mạng"}
        />
      </Flex>
    </Flex>
  );
}

/** Above a conversation: back to the list, and which conversation it is. */
function ConversationBar({
  target,
  onBack,
}: {
  target: DockTarget;
  onBack?: () => void;
}) {
  const isCase = target.kind === "thread";
  const title =
    target.kind === "new"
      ? NEW_CHAT_LABEL
      : (target.title ?? (isCase ? CASE_WORD : GENERAL_WORD));
  return (
    <Flex align="center" gap={4} className="mb-2 min-w-0 shrink-0">
      {onBack ? (
        <Tooltip title="Về danh sách">
          <Button
            type="text"
            icon={<ArrowLeftOutlined aria-hidden />}
            aria-label="Về danh sách"
            onClick={onBack}
          />
        </Tooltip>
      ) : null}
      {target.kind === "thread" ? (
        <FolderOpenOutlined aria-hidden />
      ) : (
        <MessageOutlined aria-hidden />
      )}
      {/* Which kind of conversation this is, in words (never colour alone). */}
      <Tag color={isCase ? "processing" : "default"} className="shrink-0">
        {isCase ? CASE_WORD : GENERAL_WORD}
      </Tag>
      {/* Wrapped, never shortened: it holds the case's number. */}
      <Typography.Text strong className="min-w-0">
        {title}
      </Typography.Text>
    </Flex>
  );
}

/** The search over the context's list, then the list itself. */
function DockListFrame({
  assistant,
  typed,
  onType,
  query,
  current,
  onOpen,
  onNew,
}: {
  assistant: DockAssistant;
  typed: string;
  onType: (text: string) => void;
  query: string;
  current: DockTarget | null;
  onOpen: (target: DockTarget) => void;
  onNew: () => void;
}) {
  const List = assistant.List;
  return (
    <Flex vertical gap={8}>
      <Input
        allowClear
        value={typed}
        onChange={(e) => onType(e.target.value)}
        prefix={<SearchOutlined aria-hidden className="me-1" />}
        placeholder={assistant.searchHint}
        aria-label={`Tìm trong cuộc trò chuyện với ${assistant.short}`}
      />
      <List
        query={query}
        current={current}
        onOpen={onOpen}
        onNew={onNew}
        onClearQuery={() => onType("")}
      />
    </Flex>
  );
}

export type DockListViewProps = {
  /** The person's cases, in the server's order; undefined while loading. */
  threads: readonly DockThread[] | undefined;
  /** Their general conversations, newest first. */
  sessions: readonly DockSession[] | undefined;
  loading: boolean;
  /** The region's error state, drawn instead of the list. */
  error: ReactNode;
  /** "Xem thêm" when the server holds more. */
  more?: ReactNode;
  query: string;
  current: DockTarget | null;
  onOpen: (target: DockTarget) => void;
  onNew: () => void;
  onClearQuery: () => void;
  /** Pins or unpins a thread on the server; the list shows the outcome
   * once it reloads. Left out: no pin is offered. */
  onPin?: (thread: DockThread, pinned: boolean) => Promise<void>;
  /** Said when there is nothing yet. */
  empty: string;
};

/**
 * The list a context's `List` draws with its data: the person's cases
 * first, those waiting on them or holding an unseen answer at the top as the
 * server ordered them (a dot and words, never colour alone), the closed
 * folded under "Cũ hơn"; then their general conversations, folded while
 * there are cases (DW serves the work; the general chat is
 * a bonus), with the button that starts a new one inside.
 */
export function DockListView({
  threads,
  sessions,
  loading,
  error,
  more,
  query,
  current,
  onOpen,
  onNew,
  onClearQuery,
  onPin,
  empty,
}: DockListViewProps) {
  if (error) return <>{error}</>;
  if (loading || !threads || !sessions)
    return <Skeleton active paragraph={{ rows: 4 }} />;
  // A pinned thread stays at the top, closed or not.
  const open = threads.filter((t) => !t.closed || t.pinned);
  const closed = threads.filter((t) => t.closed && !t.pinned);
  const isOpen = (kind: "thread" | "session", key: string) =>
    current?.kind === kind && current.key === key;
  if (!threads.length && !sessions.length)
    return query ? (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={`Không có cuộc trò chuyện nào khớp “${query}”.`}
      >
        <Button onClick={onClearQuery}>Xóa tìm kiếm</Button>
      </Empty>
    ) : (
      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={empty}>
        <Button type="primary" onClick={onNew}>
          {NEW_CHAT_LABEL}
        </Button>
      </Empty>
    );
  return (
    <Flex vertical gap={12}>
      {threads.length ? (
        <section aria-label="Hồ sơ của bạn">
          <Typography.Text strong>Hồ sơ của bạn</Typography.Text>
          <Flex vertical className="mt-1">
            {open.map((t) => (
              <ThreadRow
                key={t.key}
                thread={t}
                current={isOpen("thread", t.key)}
                onPin={onPin}
                onOpen={() =>
                  onOpen({
                    kind: "thread",
                    key: t.key,
                    title: `${t.title} · ${t.reference}`,
                  })
                }
              />
            ))}
          </Flex>
          {closed.length ? (
            <Collapse
              ghost
              size="small"
              items={[
                {
                  key: "older",
                  label: `Cũ hơn (${closed.length})`,
                  children: closed.map((t) => (
                    <ThreadRow
                      key={t.key}
                      thread={t}
                      current={isOpen("thread", t.key)}
                      onPin={onPin}
                      onOpen={() =>
                        onOpen({
                          kind: "thread",
                          key: t.key,
                          title: `${t.title} · ${t.reference}`,
                        })
                      }
                    />
                  )),
                },
              ]}
            />
          ) : null}
          {more}
        </section>
      ) : null}
      <section aria-label={GENERAL_WORD}>
        <Collapse
          // A search opens it, so a match is never hidden.
          key={query ? "searching" : "all"}
          ghost
          size="small"
          // Open when it is all there is, a general one is open, or searching.
          defaultActiveKey={
            !threads.length ||
            query !== "" ||
            current?.kind === "session" ||
            current?.kind === "new"
              ? ["general"]
              : []
          }
          items={[
            {
              key: "general",
              label: (
                <Typography.Text strong>
                  {sessions.length
                    ? `${GENERAL_WORD} (${sessions.length})`
                    : GENERAL_WORD}
                </Typography.Text>
              ),
              children: (
                <Flex vertical gap={4}>
                  <Button
                    type="dashed"
                    block
                    icon={<PlusOutlined aria-hidden />}
                    onClick={onNew}
                  >
                    {NEW_CHAT_LABEL}
                  </Button>
                  {sessions.map((s) => (
                    <Row
                      key={s.key}
                      current={isOpen("session", s.key)}
                      icon={<MessageOutlined aria-hidden />}
                      title={s.title}
                      detail={<When when={s.when} />}
                      onOpen={() =>
                        onOpen({ kind: "session", key: s.key, title: s.title })
                      }
                    />
                  ))}
                </Flex>
              ),
            },
          ]}
        />
      </section>
    </Flex>
  );
}

function When({ when }: { when: DockWhen }) {
  return (
    <time dateTime={when.at} title={when.absolute}>
      {when.relative}
    </time>
  );
}

function ThreadRow({
  thread,
  current,
  onOpen,
  onPin,
}: {
  thread: DockThread;
  current: boolean;
  onOpen: () => void;
  onPin?: (thread: DockThread, pinned: boolean) => Promise<void>;
}) {
  const [pinning, setPinning] = useState(false);
  const flag =
    thread.waiting ??
    (thread.unread || thread.unreadCount > 0 ? "Có trả lời chưa xem" : null);
  const pinWord = thread.pinned ? "Bỏ ghim" : "Ghim lên đầu";
  const pin = async () => {
    if (!onPin) return;
    setPinning(true);
    try {
      await onPin(thread, !thread.pinned);
    } finally {
      setPinning(false);
    }
  };
  return (
    <Flex align="start" gap={2} className="w-full min-w-0">
      <div className="min-w-0 flex-1">
        <Row
          current={current}
          icon={
            <Badge
              count={thread.unreadCount}
              size="small"
              overflowCount={99}
              title={`${thread.unreadCount} tin chưa xem`}
            >
              <FolderOpenOutlined aria-hidden />
            </Badge>
          }
          title={thread.title}
          reference={thread.reference}
          flagged={flag !== null}
          detail={
            <Flex vertical className="min-w-0">
              {thread.preview ? (
                <Typography.Text ellipsis={{ tooltip: thread.preview }}>
                  {thread.preview}
                </Typography.Text>
              ) : null}
              <span>
                {flag ? (
                  <Typography.Text strong>{flag} · </Typography.Text>
                ) : null}
                {thread.state} · <When when={thread.when} />
              </span>
            </Flex>
          }
          onOpen={onOpen}
        />
      </div>
      {onPin ? (
        <Tooltip title={pinWord}>
          <Button
            type="text"
            size="small"
            aria-label={`${pinWord} hồ sơ ${thread.reference}`}
            aria-pressed={thread.pinned}
            loading={pinning}
            icon={
              thread.pinned ? (
                <PushpinFilled aria-hidden />
              ) : (
                <PushpinOutlined aria-hidden />
              )
            }
            onClick={() => void pin()}
          />
        </Tooltip>
      ) : null}
    </Flex>
  );
}

function Row({
  current,
  icon,
  title,
  reference,
  detail,
  flagged = false,
  onOpen,
}: {
  current: boolean;
  icon: ReactNode;
  title: string;
  reference?: string;
  detail: ReactNode;
  flagged?: boolean;
  onOpen: () => void;
}) {
  const { token } = theme.useToken();
  return (
    <Button
      type="text"
      block
      onClick={onOpen}
      aria-current={current || undefined}
      className="h-auto! justify-start! px-2! py-1.5! text-start"
      style={current ? { background: token.controlItemBgActive } : undefined}
    >
      <Flex align="start" gap={8} className="w-full min-w-0">
        <span className="pt-0.5">{icon}</span>
        <Flex vertical className="min-w-0 flex-1">
          <Flex align="center" gap={6} className="min-w-0">
            {flagged ? <Badge status="processing" aria-hidden /> : null}
            <Typography.Text strong={flagged} ellipsis={{ tooltip: title }}>
              {title}
            </Typography.Text>
            {reference ? (
              <Typography.Text strong={flagged} className="shrink-0">
                {` · ${reference}`}
              </Typography.Text>
            ) : null}
          </Flex>
          <Typography.Text className="whitespace-normal">
            {detail}
          </Typography.Text>
        </Flex>
      </Flex>
    </Button>
  );
}
