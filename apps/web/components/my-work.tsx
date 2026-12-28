"use client";

import { useCallback } from "react";
import Link from "next/link";
import { Alert, Card, Empty, Flex, Skeleton, Tag, Typography } from "antd";
import { StatusTag } from "@dw/ui";
import type { MyWork } from "@dw/api-client";
import { formatDate, formatDateTime } from "../lib/dates";
import { workSource } from "../lib/my-work/registry";
import type { MyWorkItem } from "../lib/my-work/types";
import { apiClient } from "../lib/session";
import { useCachedResource } from "../lib/use-cached-resource";
import { LoadError } from "./load-error";

/**
 * "Việc của tôi" across every DW: what each DW and the
 * approvals wait on this person for, late first, in the server's order (the
 * page never re-sorts it). A row links into its own page, which decides it:
 * nothing is decided here. A DW that did not answer is named, the rest still
 * show; one with more than it gave links to its own list.
 */
export function MyWorkList() {
  const work = useCachedResource<MyWork>(
    "platform/my-work",
    useCallback(() => apiClient().myWork(), []),
  );
  const data = work.data;
  return (
    <Card
      size="small"
      title={data ? `Việc của tôi (${data.items.length})` : "Việc của tôi"}
    >
      {work.error && !data ? (
        <LoadError error={work.error} onRetry={work.reload} />
      ) : !data ? (
        <Skeleton active paragraph={{ rows: 3 }} />
      ) : (
        <Flex vertical gap={12}>
          {data.unanswered.map((key) => {
            const source = workSource(key);
            return (
              <Alert
                key={key}
                type="warning"
                showIcon
                title={`${source.label} chưa trả lời`}
                description={
                  <>
                    Việc của {source.label} có thể còn thiếu ở đây.{" "}
                    <Link href={source.page}>Mở trang {source.label}</Link>
                  </>
                }
              />
            );
          })}
          {data.items.length === 0 ? (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description="Không có việc nào đang chờ bạn."
            />
          ) : (
            <Flex vertical gap={8} role="list">
              {data.items.map((item) => (
                <Row
                  key={`${item.source}:${item.kind}:${item.id}`}
                  item={item}
                />
              ))}
            </Flex>
          )}
          {data.more.map((key) => {
            const source = workSource(key);
            return (
              <Typography.Text key={key}>
                {source.label} còn việc khác ngoài danh sách này.{" "}
                <Link href={source.page}>Xem hết ở trang {source.label}</Link>
              </Typography.Text>
            );
          })}
        </Flex>
      )}
    </Card>
  );
}

function Row({ item }: { item: MyWorkItem }) {
  const source = workSource(item.source);
  return (
    <Flex gap={8} wrap align="center" role="listitem">
      <Tag>{source.label}</Tag>
      <Link href={item.link}>{source.title(item)}</Link>
      {item.subject ? (
        <Typography.Text code>{item.subject}</Typography.Text>
      ) : (
        // A row with no record number (an approval, a routed mail) is told
        // from its siblings by when it came in.
        <Typography.Text>Gửi {formatDateTime(item.since)}</Typography.Text>
      )}
      {item.late ? <StatusTag tone="err">Quá hạn</StatusTag> : null}
      {item.due ? (
        <Typography.Text>Hạn {formatDate(item.due)}</Typography.Text>
      ) : null}
    </Flex>
  );
}
