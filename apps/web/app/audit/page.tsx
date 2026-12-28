"use client";

import { Suspense, useCallback, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  Button,
  Card,
  Flex,
  Input,
  Skeleton,
  Table,
  Tag,
  Typography,
} from "antd";
import {
  AuditOutlined,
  ReloadOutlined,
  SearchOutlined,
} from "@ant-design/icons";
import type { AuditEvent } from "@dw/contracts";
import { PageHeader, RegionState } from "@dw/ui";
import { LoadError } from "../../components/load-error";
import { LoadMore } from "../../components/load-more";
import { formatDateTime, TIME_ZONE_LABEL } from "../../lib/dates";
import { apiClient } from "../../lib/session";
import { useCachedPages } from "../../lib/use-cached-pages";
import { useFillHeight } from "../../lib/use-fill-height";

const ACTIONS: Record<string, { label: string; color: string }> = {
  "run.started": { label: "Bắt đầu lượt chạy", color: "processing" },
  "run.waiting_approval": { label: "Chờ duyệt", color: "warning" },
  "run.resumed": { label: "Chạy tiếp", color: "processing" },
  "run.completed": { label: "Xong lượt chạy", color: "success" },
  "approval.decided": { label: "Đã quyết yêu cầu", color: "success" },
  // A pending approval handed to a colleague.
  "approval.nominated": { label: "Chuyển yêu cầu duyệt", color: "default" },
  "tool.executed": { label: "Đã chạy công cụ", color: "default" },
  "run.failed": { label: "Lượt chạy lỗi", color: "error" },
  // The platform's mail-folder watch.
  "platform.mail_folder.quiet": {
    label: "Báo hộp thư không có thư mới",
    color: "warning",
  },
  "platform.mail_folder.back": {
    label: "Báo hộp thư đã có thư lại",
    color: "success",
  },
  // The platform's reminders of pending approvals.
  "platform.approval.reminded": {
    label: "Nhắc người quyết yêu cầu",
    color: "warning",
  },
  "platform.approval.escalated": {
    label: "Báo lên yêu cầu chờ lâu",
    color: "warning",
  },
  // Runs and approvals settled some other way.
  "run.withdrawn": { label: "Rút lượt chạy", color: "warning" },
  "run.cancelled": { label: "Hủy lượt chạy", color: "warning" },
  "run.abandoned": { label: "Lượt chạy bị bỏ dở", color: "error" },
  "run.resume_recovered": {
    label: "Chạy tiếp lượt đã duyệt bị ngắt",
    color: "processing",
  },
  "run.context_compacted": {
    label: "Rút gọn nội dung lượt chạy dài",
    color: "default",
  },
  "approval.withdrawn": { label: "Rút yêu cầu duyệt", color: "warning" },
  "sandbox.execute": { label: "Chạy mã trong hộp cách ly", color: "default" },
  // Members, roles and sign-in accounts.
  "platform.member.invited": { label: "Mời thành viên", color: "default" },
  "platform.membership.grant": {
    label: "Giao vai cho thành viên",
    color: "default",
  },
  "platform.membership.revoke": {
    label: "Gỡ vai của thành viên",
    color: "warning",
  },
  "platform.member.permission_sets": {
    label: "Đổi bộ quyền của thành viên",
    color: "default",
  },
  "platform.membership_grant.granted": {
    label: "Giao quyền có thời hạn",
    color: "default",
  },
  "platform.membership_grant.revoked": {
    label: "Thu hồi quyền có thời hạn",
    color: "warning",
  },
  "platform.org_admin.assign": {
    label: "Giao quản trị viên công ty",
    color: "default",
  },
  "platform.org_admin.remove": {
    label: "Gỡ quản trị viên công ty",
    color: "warning",
  },
  "platform.login_account.password_reset": {
    label: "Đặt lại mật khẩu đăng nhập",
    color: "warning",
  },
  "platform.login_account.locked": {
    label: "Khóa tài khoản đăng nhập",
    color: "warning",
  },
  "platform.login_account.unlocked": {
    label: "Mở khóa tài khoản đăng nhập",
    color: "default",
  },
  "platform.hierarchy.set_manager": {
    label: "Đổi người quản lý trực tiếp",
    color: "default",
  },
  "platform.sod.waive": {
    label: "Miễn quy tắc tách nhiệm vụ",
    color: "warning",
  },
  "platform.sod.waiver_confirm": {
    label: "Xác nhận lại miễn tách nhiệm vụ",
    color: "default",
  },
  "platform.sod.waiver_revoke": {
    label: "Bỏ miễn tách nhiệm vụ",
    color: "default",
  },
  // The company itself, its workspaces and who runs the platform.
  "platform.tenant.create": { label: "Tạo công ty", color: "success" },
  "platform.tenant.rename": { label: "Đổi tên công ty", color: "default" },
  "platform.tenant.status": {
    label: "Khóa hoặc mở khóa công ty",
    color: "warning",
  },
  "platform.tenant.support_access": {
    label: "Bật hoặc tắt quyền hỗ trợ của công ty",
    color: "warning",
  },
  "platform.tenant.settings.update": {
    label: "Đổi cài đặt công ty",
    color: "default",
  },
  "platform.tenant.offboarding_initiate": {
    label: "Bắt đầu cho công ty rời hệ thống",
    color: "warning",
  },
  "platform.tenant.offboarding_finalize": {
    label: "Chốt xóa dữ liệu công ty",
    color: "error",
  },
  "tenant.offboarding.purged": {
    label: "Đã xóa dữ liệu công ty",
    color: "error",
  },
  "tenant.offboarding.export_deleted": {
    label: "Đã xóa tệp xuất dữ liệu công ty",
    color: "default",
  },
  "platform.workspace.create": {
    label: "Tạo không gian làm việc",
    color: "success",
  },
  "platform.workspace.rename": {
    label: "Đổi tên không gian làm việc",
    color: "default",
  },
  "platform.workspace.restore": {
    label: "Mở lại không gian làm việc",
    color: "success",
  },
  "platform.workspace.archive": {
    label: "Lưu trữ không gian làm việc",
    color: "warning",
  },
  "platform.served_workspace.set": {
    label: "Chọn không gian làm việc DW phục vụ",
    color: "default",
  },
  "platform.operator.add": {
    label: "Thêm người vận hành nền tảng",
    color: "default",
  },
  "platform.operator.remove": {
    label: "Gỡ người vận hành nền tảng",
    color: "warning",
  },
  "platform.operator.first_claim": {
    label: "Nhận quyền vận hành lần đầu",
    color: "default",
  },
  "platform.setup.first_account": {
    label: "Tạo tài khoản đầu tiên",
    color: "default",
  },
  // The support team's access (ADR 0024).
  "support.grant.requested": { label: "Xin quyền hỗ trợ", color: "processing" },
  "support.grant.approved": { label: "Đồng ý cho hỗ trợ", color: "success" },
  "support.grant.rejected": { label: "Từ chối cho hỗ trợ", color: "warning" },
  "support.grant.assigned": { label: "Giao người hỗ trợ", color: "default" },
  "support.grant.revoked": { label: "Thu hồi quyền hỗ trợ", color: "warning" },
  "support.access": { label: "Người hỗ trợ xem dữ liệu", color: "warning" },
  "platform.support_grant.assign": {
    label: "Giao người hỗ trợ",
    color: "default",
  },
  "platform.support_staff.add": {
    label: "Thêm người vào đội hỗ trợ",
    color: "default",
  },
  "platform.support_staff.remove": {
    label: "Gỡ người khỏi đội hỗ trợ",
    color: "warning",
  },
  // Background work, knowledge and memory.
  "platform.outbox.requeued": {
    label: "Chạy lại việc nền bị lỗi",
    color: "processing",
  },
  "knowledge.document.purged": {
    label: "Xóa hẳn tài liệu đã gỡ",
    color: "default",
  },
  "knowledge.document.version_purged": {
    label: "Xóa bản cũ của tài liệu",
    color: "default",
  },
  "memory.item_written": { label: "Ghi nhớ một điều", color: "default" },
  "memory.write_held_for_review": {
    label: "Giữ điều cần nhớ chờ duyệt",
    color: "warning",
  },
  "memory.write_rejected": { label: "Không ghi nhớ", color: "default" },
  "memory.written_after_review": {
    label: "Ghi nhớ sau khi duyệt",
    color: "success",
  },
  "memory.review_rejected": { label: "Từ chối ghi nhớ", color: "warning" },
  "memory.review_failed": {
    label: "Không ghi được điều đã duyệt",
    color: "error",
  },
  "memory.item.expired": { label: "Xóa điều đã hết hạn lưu", color: "default" },
};

/** The background lanes that audit as themselves, by worker
 * registry name, as `details.actor` names them: `system:<lane>`. */
const LANES: Record<string, string> = {
  mail_folder_watch: "Theo dõi thư mục thư",
  approval_followups: "Nhắc yêu cầu duyệt",
};
const OTHER_ACTION = { label: "Hoạt động hệ thống", color: "default" };

/** The key a support grant's events carry their grant under (ADR 0024). */
const GRANT_DETAIL = "support_grant_id";

function detailText(event: AuditEvent, key: string): string | null {
  const value = event.details[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/** Who did it, as the server names them today; a background lane by what
 * it does (its `system:<lane>` actor), and anyone else with no name by a
 * short id. */
function actorName(event: AuditEvent): string {
  if (event.actor_display_name) return event.actor_display_name;
  const actor = detailText(event, "actor");
  if (actor?.startsWith("system:")) {
    const lane = actor.slice("system:".length);
    return LANES[lane] ?? `Tác vụ nền (${lane})`;
  }
  return `${event.actor_id.slice(0, 8)}…`;
}

/** A long record id (a stored mail's 68-character hash) shortened for the
 * row; the whole id stays copyable and searchable. */
function shortId(id: string): string {
  return id.length > 24 ? `${id.slice(0, 16)}…` : id;
}

/** A detail the server writes as a code, in words: a file read without a
 * malware scan (ADR 0010-document-intake-at-real-size-and-format decision 6
 * addendum), the deployment's decision or a developer's machine. */
const DETAIL_WORDS: Record<string, Record<string, string>> = {
  malware_scan: {
    off: "Không quét virus (tắt theo cấu hình)",
    skip: "Không quét virus (máy phát triển)",
  },
};

/** The details as "key: value", or in words where the code has them,
 * without what the row already shows (the actor) and without empty values. */
function detailsText(details: AuditEvent["details"]): string {
  const parts = Object.entries(details)
    .filter(([key, value]) => key !== "actor" && value !== null && value !== "")
    .map(
      ([key, value]) =>
        DETAIL_WORDS[key]?.[String(value)] ??
        `${key}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`,
    );
  return parts.length > 0 ? parts.join(" · ") : "—";
}

/** All a row shows, and the codes behind it, in one text: what a person
 * types from the screen finds the row it is on. */
function searchText(event: AuditEvent): string {
  return [
    formatDateTime(event.occurred_at, { zoneLabel: false }),
    actorName(event),
    event.actor_kind === "support" ? "Đội hỗ trợ" : "",
    (ACTIONS[event.action] ?? OTHER_ACTION).label,
    event.action,
    event.resource_type,
    event.resource_id,
    event.policy_decision ?? "",
    event.trace_id ?? "",
    detailsText(event.details),
  ]
    .join("\n")
    .toLowerCase();
}

function grantHref(grantId: string): string {
  return `/audit?${GRANT_DETAIL}=${encodeURIComponent(grantId)}`;
}

export default function AuditPage() {
  // `useSearchParams` needs a Suspense boundary above the component calling it.
  return (
    <Suspense fallback={<Skeleton active paragraph={{ rows: 6 }} />}>
      <AuditTrail />
    </Suspense>
  );
}

function AuditTrail() {
  const fill = useFillHeight();
  // One grant's trail has its own URL, so it can be sent to a colleague.
  const grantId = useSearchParams().get(GRANT_DETAIL);
  const [filter, setFilter] = useState("");

  const { items, loading, loadingMore, error, hasMore, loadMore, reload } =
    useCachedPages(
      `audit:events:${grantId ?? "all"}`,
      useCallback(
        (cursor: string | null) =>
          apiClient().listAuditEvents({
            cursor,
            supportGrantId: grantId ?? undefined,
          }),
        [grantId],
      ),
    );

  const wanted = filter.trim().toLowerCase();
  const visible = items.filter((event) => searchText(event).includes(wanted));
  // The grant's own code, as the customer knows it, once a row has shown it.
  const grantCode =
    grantId == null
      ? null
      : (items.map((event) => detailText(event, "code")).find(Boolean) ??
        `${grantId.slice(0, 8)}…`);

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        icon={<AuditOutlined />}
        title="Nhật ký kiểm toán"
        subtitle="Lịch sử được ghi liên tục và không ai sửa được, kể cả quản trị viên."
        actions={
          <>
            <Input
              allowClear
              prefix={<SearchOutlined aria-hidden />}
              className="w-56"
              aria-label="Tìm trong nhật ký"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder="Tìm thao tác hoặc bản ghi…"
            />
            <Button
              icon={<ReloadOutlined aria-hidden />}
              aria-label="Tải lại"
              onClick={reload}
            />
          </>
        }
      />
      <Flex vertical gap="middle">
        {grantCode != null && (
          <Flex wrap gap="small" align="center">
            <Typography.Text>Đang lọc:</Typography.Text>
            <Tag>Quyền hỗ trợ {grantCode}</Tag>
            <Link href="/audit">Xóa bộ lọc</Link>
          </Flex>
        )}
        {error != null && <LoadError error={error} onRetry={reload} />}
        {loading && error == null && <RegionState kind="loading" />}
        {!loading && error == null && visible.length === 0 && (
          <RegionState
            kind="empty"
            title={
              grantCode != null
                ? `Quyền hỗ trợ ${grantCode} chưa có sự kiện nào khớp`
                : "Không có sự kiện nào khớp"
            }
          />
        )}
        {visible.length > 0 && (
          <Card>
            <Table<AuditEvent>
              rowKey={(event, index) =>
                `${event.occurred_at}-${event.action}-${index}`
              }
              size="small"
              pagination={false}
              ref={fill.tableRef}
              scroll={{ x: "max-content", y: fill.y }}
              dataSource={visible}
              columns={[
                {
                  title: `Lúc (${TIME_ZONE_LABEL})`,
                  dataIndex: "occurred_at",
                  render: (value: string) =>
                    formatDateTime(value, { zoneLabel: false }),
                },
                {
                  title: "Ai",
                  key: "actor",
                  // Support staff are no member of the customer's, so the
                  // name alone would not say the support team acted.
                  render: (_, event) => (
                    <Flex wrap gap="small" align="center">
                      <span>{actorName(event)}</span>
                      {event.actor_kind === "support" && <Tag>Đội hỗ trợ</Tag>}
                    </Flex>
                  ),
                },
                {
                  title: "Thao tác",
                  dataIndex: "action",
                  render: (value: string) => {
                    const action = ACTIONS[value] ?? OTHER_ACTION;
                    return <Tag color={action.color}>{action.label}</Tag>;
                  },
                },
                {
                  title: "Bản ghi",
                  key: "resource",
                  render: (_, event) => {
                    const grant = detailText(event, GRANT_DETAIL);
                    return (
                      <Flex vertical>
                        <Typography.Text type="secondary" className="text-xs">
                          {event.resource_type}
                        </Typography.Text>
                        <Typography.Text
                          code
                          copyable={{ text: event.resource_id }}
                          title={event.resource_id}
                        >
                          {shortId(event.resource_id)}
                        </Typography.Text>
                        {grantId == null && grant != null && (
                          <Link href={grantHref(grant)}>
                            Chỉ xem quyền hỗ trợ này
                          </Link>
                        )}
                      </Flex>
                    );
                  },
                },
                {
                  title: "Quyết định chính sách",
                  dataIndex: "policy_decision",
                  render: (value: string | null) => value ?? "—",
                },
                {
                  title: "Mã truy vết",
                  dataIndex: "trace_id",
                  render: (value: string | null) =>
                    value ? (
                      <Typography.Text code>{value}</Typography.Text>
                    ) : (
                      "—"
                    ),
                },
                {
                  title: "Chi tiết",
                  dataIndex: "details",
                  ellipsis: true,
                  width: 260,
                  render: (value: AuditEvent["details"]) => detailsText(value),
                },
              ]}
            />
          </Card>
        )}
        {!loading && error == null && (
          <LoadMore
            hasMore={hasMore}
            loading={loadingMore}
            onLoadMore={loadMore}
            shown={items.length}
            noun="sự kiện"
            filtered={filter.length > 0}
          />
        )}
      </Flex>
    </div>
  );
}
