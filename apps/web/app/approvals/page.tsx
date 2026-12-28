"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Button, Card, Flex, Table, Tag, Typography } from "antd";
import {
  CheckSquareOutlined,
  ExportOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import type { Approval } from "@dw/contracts";
import { PageHeader, RegionState } from "@dw/ui";
import { LoadError } from "../../components/load-error";
import { LoadMore } from "../../components/load-more";
import { ToolApprovalPayload } from "../../components/tool-approval";
import { approvalHeadline, approvalInbox } from "../../lib/approvals/registry";
import { ApprovalDecision } from "../../components/approval-decision";
import { ApprovalHostDetail } from "../../components/approval-host-detail";
import { ApprovalHandover } from "../../components/approval-handover";
import { APPROVAL_STATUS } from "../../lib/approvals/status";
import { formatDateTime } from "../../lib/dates";
import { apiClient } from "../../lib/session";
import { useCachedPages } from "../../lib/use-cached-pages";
import { useFillHeight } from "../../lib/use-fill-height";
import { useIsPhone } from "../../lib/use-is-phone";

export default function ApprovalsPage() {
  const fill = useFillHeight();
  // On a phone (below `md`) each card's primary action, the decision or the
  // link to the inbox that decides it, is a large touch target
  // (ui-quality.md section 12).
  const phone = useIsPhone();
  const {
    items: approvals,
    loading,
    loadingMore,
    error: loadError,
    hasMore,
    loadMore,
    reload,
  } = useCachedPages(
    "approvals:pending",
    useCallback(
      (cursor: string | null) => apiClient().listApprovals({ cursor }),
      [],
    ),
  );

  const recent = useCachedPages(
    "approvals:decided",
    useCallback(
      (cursor: string | null) =>
        apiClient().listDecidedApprovals({ cursor, limit: 20 }),
      [],
    ),
  );
  const pending = approvals.filter((item) => item.status === "pending");
  const decided = recent.items;
  // After a decision the list is read again and focus moves to the next
  // request waiting (ui-quality.md: a queue goes one item at a time).
  const [moveOn, setMoveOn] = useState(false);
  const reloadRecent = recent.reload;
  const reloadAll = useCallback(() => {
    reload();
    reloadRecent();
  }, [reload, reloadRecent]);
  const decidedOne = useCallback(() => {
    setMoveOn(true);
    reloadAll();
  }, [reloadAll]);
  useEffect(() => {
    if (!moveOn || loading) return;
    setMoveOn(false);
    document
      .querySelector<HTMLAnchorElement>("a[data-approval-title]")
      ?.focus();
  }, [moveOn, loading, pending]);

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        icon={<CheckSquareOutlined />}
        title="Duyệt"
        subtitle={
          loading ? undefined : (
            <span role="status">{`${pending.length} yêu cầu chờ quyết`}</span>
          )
        }
        help="Những việc cần người quyết trước khi thực hiện: một phiên bản quy tắc, một thao tác DW không được tự làm. Việc đang chờ quyết chưa được thực hiện. Mỗi yêu cầu mở được ở trang riêng, quyết ngay tại đó."
        actions={
          <Button
            icon={<ReloadOutlined aria-hidden />}
            aria-label="Tải lại"
            onClick={reloadAll}
          />
        }
      />
      <Flex vertical gap="middle">
        {loadError != null && <LoadError error={loadError} onRetry={reload} />}
        {loading && loadError == null && <RegionState kind="loading" />}
        {!loading && loadError == null && pending.length === 0 && (
          <RegionState
            kind="empty"
            title="Không có yêu cầu nào chờ quyết"
            description="Yêu cầu hiện ở đây khi có người đề xuất một thay đổi cần duyệt, hoặc khi DW tới một thao tác nó không được tự làm."
          />
        )}

        {pending.map((approval) => {
          // A context with its own inbox decides there: one door per approval.
          const inbox = approvalInbox(approval);
          return (
            <Card
              key={approval.id}
              title={
                <Link href={`/approvals/${approval.id}`} data-approval-title>
                  {approvalHeadline(approval)}
                </Link>
              }
              extra={
                <Tag color={APPROVAL_STATUS[approval.status].color}>
                  {APPROVAL_STATUS[approval.status].label}
                </Tag>
              }
            >
              <Flex vertical gap="middle">
                <Flex vertical gap={2}>
                  <Typography.Text>{approval.reason}</Typography.Text>
                  <Typography.Text type="secondary">
                    {approval.requested_by_me ? "Bạn gửi" : "Gửi"} lúc{" "}
                    {formatDateTime(approval.created_at)}
                  </Typography.Text>
                </Flex>
                <ToolApprovalPayload payload={approval.payload} />
                <ApprovalHostDetail approval={approval} />
                <ApprovalHandover approval={approval} onHanded={reload} />
                {inbox?.kind === "link" && (
                  <div>
                    <Button
                      type="primary"
                      size={phone ? "large" : undefined}
                      href={inbox.href}
                      icon={<ExportOutlined aria-hidden />}
                    >
                      {inbox.label}
                    </Button>
                  </div>
                )}
                {inbox?.kind === "misconfigured" && (
                  <Typography.Text type="secondary">
                    Yêu cầu này được quyết ở nơi khác.
                  </Typography.Text>
                )}
                {inbox === null && (
                  <ApprovalDecision
                    approval={approval}
                    onDecided={decidedOne}
                  />
                )}
              </Flex>
            </Card>
          );
        })}

        {!loading && pending.length > 0 && (
          <LoadMore
            hasMore={hasMore}
            loading={loadingMore}
            onLoadMore={loadMore}
            shown={approvals.length}
            noun="yêu cầu"
          />
        )}

        {(decided.length > 0 || recent.error != null) && (
          <Card title="Quyết định gần đây">
            {recent.error != null ? (
              <LoadError error={recent.error} onRetry={reloadRecent} />
            ) : (
              <>
                <Typography.Paragraph>
                  Đã quyết; mở từng yêu cầu để xem đã duyệt gì và ai đến lượt.
                </Typography.Paragraph>
                <Table<Approval>
                  rowKey="id"
                  size="small"
                  pagination={false}
                  ref={fill.tableRef}
                  scroll={{ x: "max-content", y: fill.y }}
                  dataSource={decided}
                  columns={[
                    {
                      title: "Quyết lúc",
                      dataIndex: "decided_at",
                      render: (value: string | null) => formatDateTime(value),
                    },
                    {
                      title: "Việc",
                      key: "headline",
                      render: (_, approval) => (
                        <Link href={`/approvals/${approval.id}`}>
                          {approvalHeadline(approval)}
                        </Link>
                      ),
                    },
                    {
                      title: "Lý do",
                      dataIndex: "reason",
                      ellipsis: true,
                    },

                    {
                      title: "Kết quả",
                      dataIndex: "status",
                      render: (value: Approval["status"]) => (
                        <Tag color={APPROVAL_STATUS[value].color}>
                          {APPROVAL_STATUS[value].label}
                        </Tag>
                      ),
                    },
                  ]}
                />
                <LoadMore
                  hasMore={recent.hasMore}
                  loading={recent.loadingMore}
                  onLoadMore={recent.loadMore}
                  shown={decided.length}
                  noun="quyết định"
                />
              </>
            )}
          </Card>
        )}
      </Flex>
    </div>
  );
}
