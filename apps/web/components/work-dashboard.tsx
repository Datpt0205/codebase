"use client";

import Link from "next/link";
import { Card, Skeleton, theme, Tooltip, Typography } from "antd";
import {
  Icon,
  PANEL_RADIUS,
  STATUS_TONES,
  type IconName,
  type StatusTone,
} from "@dw/ui";

/**
 * The head of a «Việc cần làm» page, shared by the contexts that draw one
 * (one worker's, then another's): the counts as tiles, each a link
 * to the list it counts, and the open cases by who holds them. It knows no
 * context: a page hands it numbers and words it already read.
 */

/** One count on the overview and where it opens. */
export type OverviewCount = {
  key: string;
  label: string;
  value: number;
  /** "+" where the count is a page of a longer list. */
  more?: boolean;
  href: string;
  /** What the number is made of, in words (top reasons, the oldest). */
  detail?: string;
  icon: IconName;
  /** The tile's colour once it counts anything. */
  tone: Extract<StatusTone, "pri" | "err" | "warn" | "gray">;
};

/** The tiles and, beside them, the holders' panel a page passes. */
export function WorkOverview({
  counts,
  loading,
  children,
}: {
  counts: OverviewCount[];
  loading: boolean;
  /** The panel beside the tiles (`HeldBars`). */
  children: React.ReactNode;
}) {
  return (
    <div className="grid grid-cols-1 gap-3 xl:grid-cols-3">
      <ul className="m-0 grid list-none grid-cols-2 gap-3 p-0 md:grid-cols-3 xl:col-span-2">
        {counts.map((count) => (
          <li key={count.key} className="flex">
            <CountTile count={count} loading={loading} />
          </li>
        ))}
      </ul>
      {children}
    </div>
  );
}

function CountTile({
  count,
  loading,
}: {
  count: OverviewCount;
  loading: boolean;
}) {
  const { token } = theme.useToken();
  const look = STATUS_TONES[count.value ? count.tone : "gray"];
  return (
    <Link
      href={count.href}
      className="flex w-full min-w-0 items-start gap-3 px-3 py-2.5 text-foreground hover:bg-muted"
      style={{
        background: token.colorBgContainer,
        border: `${token.lineWidth}px ${token.lineType} ${token.colorBorderSecondary}`,
        borderRadius: PANEL_RADIUS,
      }}
    >
      <span
        aria-hidden
        className="hidden shrink-0 items-center justify-center sm:flex"
        style={{
          width: token.controlHeightLG,
          height: token.controlHeightLG,
          borderRadius: token.borderRadiusLG,
          background: look.bg,
          color: look.fg,
          fontSize: token.fontSizeHeading1,
        }}
      >
        <Icon name={count.icon} />
      </span>
      <span className="flex min-w-0 flex-col">
        <Typography.Text type="secondary">{count.label}</Typography.Text>
        {loading ? (
          <Skeleton.Button active size="small" />
        ) : (
          <Typography.Text
            strong
            style={{
              fontSize: token.fontSizeHeading1,
              color: count.value && count.tone !== "pri" ? look.fg : undefined,
            }}
          >
            {count.value}
            {count.more ? "+" : ""}
          </Typography.Text>
        )}
        {count.detail ? (
          <Typography.Text ellipsis={{ tooltip: count.detail }}>
            {count.detail}
          </Typography.Text>
        ) : null}
      </span>
    </Link>
  );
}

/** One holder of open cases: its name, how many, and what they are made of. */
export interface HeldRow {
  key: string;
  label: string;
  total: number;
  /** The row's parts in words, on hover ("3 báo giá, 2 đơn hàng"). */
  detail: string;
}

/** The open cases by who holds them: one length a holder, one colour. */
export function HeldBars({
  rows,
  noun,
  loading,
}: {
  rows: readonly HeldRow[];
  /** What is counted, for the panel's total ("hồ sơ", "yêu cầu"). */
  noun: string;
  loading: boolean;
}) {
  const { token } = theme.useToken();
  const most = Math.max(1, ...rows.map((row) => row.total));
  const open = rows.reduce((sum, row) => sum + row.total, 0);
  return (
    <Card
      size="small"
      title="Hồ sơ đang mở, ai đang giữ"
      extra={
        <Typography.Text type="secondary">
          {loading ? "" : `${open} ${noun}`}
        </Typography.Text>
      }
      loading={loading}
    >
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {rows.map((row) => (
          <li key={row.key}>
            <Tooltip title={row.detail}>
              <span className="grid grid-cols-[8rem_1fr_2rem] items-center gap-2">
                <Typography.Text ellipsis>{row.label}</Typography.Text>
                <span
                  aria-hidden
                  className="block h-2"
                  style={{
                    background: token.colorFillTertiary,
                    borderRadius: token.borderRadiusSM,
                  }}
                >
                  <span
                    className="block h-2"
                    style={{
                      width: `${(row.total / most) * 100}%`,
                      background: token.colorPrimary,
                      borderRadius: token.borderRadiusSM,
                    }}
                  />
                </span>
                <Typography.Text strong className="text-end tabular-nums">
                  {row.total}
                </Typography.Text>
              </span>
            </Tooltip>
          </li>
        ))}
      </ul>
    </Card>
  );
}
