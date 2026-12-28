"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import {
  ClockCircleOutlined,
  RightOutlined,
  SearchOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import {
  Avatar,
  Badge,
  Card,
  Input,
  Segmented,
  Select,
  theme,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { STATUS_TONES, type StatusTone } from "@dw/ui";
import { dayDeadline, UNKNOWN_TIME } from "../lib/dates";
import { initials } from "../lib/initials";
import { useIsPhone } from "../lib/use-is-phone";

/**
 * The pieces a work list is drawn with, from a worker's list screens: the "Cần xử
 * lý" panel, the toolbar (tabs with counts, search, sort), the two-line row
 * title, the assignee and the deadline. Lifted from
 * one context's own list parts when a second context's "Việc cần làm"
 * needed them: one copy, so every context's lists read alike
 * (ui-quality.md section 1, CLAUDE.md "never copied").
 */

// ------------------------------------------------------------ Cần xử lý --

export interface PriorityItem {
  key: string;
  /** What kind of urgency: the dot's colour; the lead says it in words. */
  tone: Extract<StatusTone, "err" | "warn" | "pri" | "unk" | "ok">;
  /** The words that carry the meaning ("Quá hạn", "3 thư chưa xử lý"). */
  lead: ReactNode;
  text?: ReactNode;
  sub?: ReactNode;
  /** Where the row goes: the record, or the list filtered to it. */
  href?: string;
  extra?: ReactNode;
}

/**
 * "Cần xử lý": what on this list needs someone first, one line each, each a
 * link to it. A list with nothing urgent says so instead of drawing nothing.
 */
export function PriorityPanel({
  items,
  calm,
}: {
  items: PriorityItem[];
  /** The sentence when nothing is urgent. */
  calm: string;
}) {
  const { token } = theme.useToken();
  const dot: Record<PriorityItem["tone"], string> = {
    err: token.colorError,
    warn: token.colorWarning,
    pri: token.colorPrimary,
    unk: STATUS_TONES.unk.fg,
    ok: token.colorSuccess,
  };
  const rows = items.length
    ? items
    : [{ key: "calm", tone: "ok" as const, lead: calm }];
  return (
    <Card
      size="small"
      title="Cần xử lý"
      styles={{ body: { padding: 0 } }}
      aria-label="Cần xử lý"
    >
      <ul className="m-0 list-none p-0">
        {rows.map((item, index) => {
          const body = (
            <span className="flex min-w-0 items-center gap-3 px-3 py-2.5">
              <span
                aria-hidden
                className="size-1.5 shrink-0 rounded-full"
                style={{ background: dot[item.tone] }}
              />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="min-w-0">
                  <Typography.Text strong>{item.lead}</Typography.Text>
                  {item.text ? (
                    <Typography.Text> {item.text}</Typography.Text>
                  ) : null}
                </span>
                {item.sub ? (
                  <Typography.Text type="secondary">{item.sub}</Typography.Text>
                ) : null}
              </span>
              {"extra" in item && item.extra ? item.extra : null}
              {"href" in item && item.href ? (
                <RightOutlined aria-hidden />
              ) : null}
            </span>
          );
          return (
            <li
              key={item.key}
              style={{
                borderTop: index
                  ? `1px solid ${token.colorBorderSecondary}`
                  : undefined,
              }}
            >
              {"href" in item && item.href ? (
                <Link
                  href={item.href}
                  className="block text-foreground hover:bg-muted"
                >
                  {body}
                </Link>
              ) : (
                body
              )}
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// -------------------------------------------------------------- toolbar --

export interface ListTab<T extends string> {
  value: T;
  label: string;
  /** Left out when the list on screen does not hold this tab's rows. */
  count?: number;
}

/**
 * Tabs with counts, a search the browser runs over the loaded rows, a filter
 * slot, and a sort. Every value is in the URL (`useListView`).
 */
export function ListToolbar<Tab extends string, Sort extends string>({
  tabs,
  tab,
  onTab,
  query,
  onQuery,
  placeholder,
  filter,
  sorts,
  sort,
  onSort,
  controls = true,
}: {
  tabs: ListTab<Tab>[];
  tab: Tab;
  onTab: (tab: Tab) => void;
  query: string;
  onQuery: (query: string) => void;
  /** An example of what can be typed; the field's name is "Tìm". */
  placeholder: string;
  filter?: ReactNode;
  sorts: { value: Sort; label: string }[];
  sort: Sort;
  onSort: (sort: Sort) => void;
  /**
   * False on a group the search, the filter and the order do not act on (a
   * list of another kind drawn under the same groups): only the groups show.
   */
  controls?: boolean;
}) {
  return (
    <div className="flex flex-wrap items-center gap-3">
      <div className="max-w-full overflow-x-auto">
        <Segmented<Tab>
          aria-label="Nhóm"
          value={tab}
          onChange={onTab}
          options={tabs.map((t) => ({
            value: t.value,
            label: (
              <span>
                {t.label}{" "}
                <Typography.Text type="secondary">{t.count}</Typography.Text>
              </span>
            ),
          }))}
        />
      </div>
      {controls ? (
        // One block: where the groups leave it too little room it moves under
        // them whole, the order still at the right edge, so no control is
        // ever left alone on a row of its own.
        <div className="flex grow basis-full flex-wrap items-center gap-3 sm:basis-[46rem]">
          <SearchField
            query={query}
            onQuery={onQuery}
            placeholder={placeholder}
          />
          {filter}
          <Select<Sort>
            aria-label="Sắp xếp"
            value={sort}
            onChange={onSort}
            options={sorts}
            className="w-full sm:ml-auto sm:w-56"
          />
        </div>
      ) : null}
    </div>
  );
}

/** How long the list waits after the last key before it filters. */
export const SEARCH_DELAY_MS = 250;

/**
 * The typed text stays in the field; the list and the URL follow
 * `SEARCH_DELAY_MS` after the last key, and at once when it is cleared. Bound
 * to the URL directly, every key replaced the URL and the value still in it
 * came back into the field before the next key arrived, so fast typing lost
 * characters ("vlx po 2609" ended as "9", measured 2026-10-28) and the whole
 * table was filtered and drawn again per key.
 */
export function SearchField({
  query,
  onQuery,
  placeholder,
}: {
  query: string;
  onQuery: (query: string) => void;
  placeholder: string;
}) {
  const [text, setText] = useState(query);
  // What this field last handed the list, so a change from elsewhere (Xóa bộ
  // lọc, Back) can be told from the echo of its own.
  const sent = useRef(query);
  const latest = useRef(onQuery);
  useEffect(() => {
    latest.current = onQuery;
  }, [onQuery]);
  useEffect(() => {
    if (query !== sent.current) {
      sent.current = query;
      setText(query);
    }
  }, [query]);
  useEffect(() => {
    if (text === sent.current) return;
    const send = () => {
      sent.current = text;
      latest.current(text);
    };
    if (text === "") {
      send();
      return;
    }
    const timer = setTimeout(send, SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [text]);
  return (
    <Input
      allowClear
      aria-label="Tìm trong danh sách"
      prefix={<SearchOutlined aria-hidden />}
      placeholder={placeholder}
      value={text}
      onChange={(event) => setText(event.target.value)}
      className="w-full sm:w-80"
    />
  );
}

// ------------------------------------------------------------ the rows --

/**
 * A list's columns as a phone draws them: below `md` only the first column,
 * whose `RowTitle` carries a `phone` line with what the hidden columns say
 * that matters there, and any column `keep` names because it holds the row's
 * action. A column pinned right is pinned only from `md`, where there is room
 * for it. 2026-10-27, at 390 px: each list showed its first column and the
 * deadline, state and owner sat off-screen to the right.
 */
export function usePhoneColumns() {
  const isPhone = useIsPhone();
  return function phone<T>(
    columns: ColumnsType<T>,
    keep: readonly string[] = [],
  ): ColumnsType<T> {
    if (!isPhone) return columns;
    return columns
      .filter((column, i) => i === 0 || keep.includes(String(column.key)))
      .map((column) => ({ ...column, fixed: undefined }));
  };
}

/**
 * How a list's table sits on a phone: laid out to the screen's width,
 * never scrolled sideways, so a long title ends in "…" instead of running off
 * the edge. On a desk, as wide as its content.
 */
export function usePhoneTable() {
  const isPhone = useIsPhone();
  return {
    scroll: (y?: number) => ({ x: isPhone ? undefined : "max-content", y }),
    tableLayout: isPhone ? ("fixed" as const) : undefined,
  };
}

/**
 * The row's two lines: its name, which is the link (opens in a new tab,
 * truncated with the whole on hover), over its identifier in monospace and
 * whatever else identifies it. An identifier is never truncated. `phone` is
 * a third line drawn on a phone only (`usePhoneColumns`).
 */
export function RowTitle({
  href,
  title,
  code,
  sub,
  phone,
  unread = false,
  unreadLabel = "Có câu trả lời chưa xem",
}: {
  href: string;
  title: string;
  code?: string | null;
  sub?: ReactNode;
  phone?: ReactNode;
  /** The case's conversation holds an answer the person has not seen. */
  unread?: boolean;
  /** The unread mark's words, naming whose answer it is. */
  unreadLabel?: string;
}) {
  const { token } = theme.useToken();
  const isPhone = useIsPhone();
  const link = (
    <Link href={href} className="min-w-0 text-foreground hover:underline">
      <Typography.Text strong ellipsis={{ tooltip: title }}>
        {title}
      </Typography.Text>
    </Link>
  );
  return (
    <span className="flex min-w-0 max-w-md flex-col">
      {unread ? (
        <span className="flex min-w-0 items-center gap-1">
          {link}
          <Tooltip title={unreadLabel}>
            <span role="img" aria-label={unreadLabel} className="shrink-0">
              <Badge status="processing" />
            </span>
          </Tooltip>
        </span>
      ) : (
        link
      )}
      <span className="flex min-w-0 items-baseline gap-1">
        {code ? (
          <Typography.Text
            type="secondary"
            className="shrink-0 whitespace-nowrap"
            style={{ fontFamily: token.fontFamilyCode }}
          >
            {code}
          </Typography.Text>
        ) : null}
        {sub ? (
          <Typography.Text
            type="secondary"
            className="min-w-0"
            ellipsis={{ tooltip: sub }}
          >
            {code ? "· " : null}
            {sub}
          </Typography.Text>
        ) : null}
      </span>
      {phone && isPhone ? (
        <span className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
          {phone}
        </span>
      ) : null}
    </span>
  );
}

/** Who holds the row: initials, the whole name on hover, focus and to a reader. */
export function Assignee({
  name,
  none = "Chưa giao",
  group = false,
}: {
  name: string | null;
  none?: string;
  /** A whole role holds it, not one person: a team mark, not initials. */
  group?: boolean;
}) {
  const { token } = theme.useToken();
  if (!name) return <Typography.Text type="secondary">{none}</Typography.Text>;
  return (
    <Tooltip title={name}>
      <span
        tabIndex={0}
        role="img"
        aria-label={`Phụ trách: ${name}`}
        className="inline-flex"
      >
        <Avatar
          size={28}
          aria-hidden
          style={{
            backgroundColor: token.colorFill,
            color: token.colorText,
            fontSize: token.fontSizeSM,
            fontWeight: token.fontWeightStrong,
          }}
        >
          {group ? <TeamOutlined /> : initials(name)}
        </Avatar>
      </span>
    </Tooltip>
  );
}

/**
 * A date-only deadline: time left first, red with a clock once passed, amber
 * with a clock while the server calls it due soon (`due_soon`, the tenant's
 * follow-up policy: the screen holds no threshold of its own), plain beyond;
 * the day itself under it. The words carry the urgency, the colour repeats it.
 */
export function DueText({
  day,
  now,
  soon,
  done = false,
}: {
  day: string;
  now: number;
  /** The server's "sắp đến hạn" for this case. */
  soon: boolean;
  /** A finished case shows the day only. */
  done?: boolean;
}) {
  const { token } = theme.useToken();
  const deadline = dayDeadline(day, now);
  if (!deadline) return <span>{UNKNOWN_TIME}</span>;
  const colour = deadline.overdue
    ? token.colorErrorText
    : soon
      ? token.colorWarningText
      : undefined;
  return (
    <span className="flex flex-col items-end text-end">
      {done ? null : (
        <Typography.Text
          strong={!!colour}
          style={colour ? { color: colour } : undefined}
        >
          {colour ? <ClockCircleOutlined aria-hidden className="me-1" /> : null}
          {deadline.relative}
        </Typography.Text>
      )}
      <Typography.Text type={done ? undefined : "secondary"}>
        {deadline.absolute}
      </Typography.Text>
    </span>
  );
}

/**
 * The footer every list ends with: where the list stands. Every list is loaded
 * whole, so the search runs over all of it; a tab shows a part on purpose.
 */
export function listFooter(
  shown: number,
  inTab: number,
  total: number,
  noun: string,
  searching: boolean,
): string {
  if (searching)
    return `${shown}/${inTab} ${noun} khớp bộ lọc · đã tải đủ ${total} ${noun}`;
  if (inTab < total)
    return `${inTab} ${noun} trong nhóm này · đã tải đủ ${total} ${noun}`;
  return `Đã hiện đủ ${total} ${noun}`;
}
