"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Flex,
  Form,
  Input,
  Select,
  Table,
  Tag,
  Typography,
} from "antd";
import type { Dayjs } from "dayjs";
import type { WorkspaceMember } from "@dw/api-client";
import type {
  AdminPermissionSet,
  MemberGrant,
  MemberGrantState,
} from "@dw/contracts";
import { InfoTip } from "@dw/ui";
import { LoadError } from "../load-error";
import { apiClient } from "../../lib/session";
import { useAuth } from "../../lib/auth/auth-context";
import {
  TIME_ZONE_LABEL,
  formatDateTime,
  fromPickerInstant,
} from "../../lib/dates";
import { errorMessage } from "../../lib/error-message";
import { useIdempotencyKeys } from "../../lib/idempotency";

// While someone is away, a member admin gives a colleague a
// permission set for a time. The server decides everything shown here (who
// may grant, the dates, separation of duties); this only asks and shows.

const STATE_LABEL: Record<MemberGrantState, string> = {
  upcoming: "Chưa bắt đầu",
  active: "Đang hiệu lực",
  ended: "Đã hết hạn",
  revoked: "Đã thu hồi",
};
const STATE_COLOR: Record<MemberGrantState, string | undefined> = {
  upcoming: "processing",
  active: "success",
  ended: undefined,
  revoked: undefined,
};
const OPEN: ReadonlySet<MemberGrantState> = new Set(["upcoming", "active"]);
const REASON_MAX = 500;

interface GrantForm {
  userId: string;
  permissionSetKey: string;
  range: [Dayjs, Dayjs];
  onBehalfOf?: string;
  reason: string;
}

export function TemporaryGrants() {
  const { principalId } = useAuth();
  const { message, modal } = App.useApp();
  const keys = useIdempotencyKeys();
  const [form] = Form.useForm<GrantForm>();
  const [grants, setGrants] = useState<MemberGrant[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [members, setMembers] = useState<WorkspaceMember[]>([]);
  const [sets, setSets] = useState<AdminPermissionSet[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoadError(null);
    apiClient()
      .listMemberGrants()
      .then(setGrants)
      .catch((e: unknown) => setLoadError(e));
  }, []);

  useEffect(() => {
    load();
    // The pickers' lists: a failure leaves them empty, and the form says so.
    apiClient()
      .listWorkspaceMembers()
      .then(setMembers)
      .catch(() => setMembers([]));
    apiClient()
      .listPermissionSets()
      .then(setSets)
      .catch(() => setSets([]));
  }, [load]);

  // Nobody grants to themselves (the server refuses it too), and a service
  // account decides nothing.
  const grantees = useMemo(
    () =>
      members
        .filter((m) => m.user_id !== principalId && !m.service)
        .map((m) => ({ value: m.user_id, label: m.display_name })),
    [members, principalId],
  );
  const people = useMemo(
    () =>
      members
        .filter((m) => !m.service)
        .map((m) => ({ value: m.user_id, label: m.display_name })),
    [members],
  );

  async function give(values: GrantForm) {
    const [start, end] = values.range;
    const validFrom = fromPickerInstant(start);
    const validUntil = fromPickerInstant(end);
    if (!validFrom || !validUntil) return;
    const input = {
      userId: values.userId,
      permissionSetKey: values.permissionSetKey,
      validFrom,
      validUntil,
      reason: values.reason.trim(),
      onBehalfOf: values.onBehalfOf ?? null,
    };
    setBusy(true);
    setError(null);
    try {
      await apiClient().grantForATime(input, keys.keyFor("grant", input));
      keys.settle("grant");
      message.success("Đã cấp quyền tạm.");
      form.resetFields();
      load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function revoke(grant: MemberGrant) {
    modal.confirm({
      title: `Thu hồi quyền tạm "${grant.permission_set_name}" của ${grant.grantee.display_name}?`,
      content: "Quyền hết hiệu lực ngay; việc đã duyệt vẫn giữ nguyên.",
      okText: "Thu hồi",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      focusable: { autoFocusButton: "cancel" },
      onOk: async () => {
        const id = `revoke:${grant.id}`;
        try {
          await apiClient().revokeMemberGrant(grant.id, keys.keyFor(id, null));
          keys.settle(id);
          setError(null);
          message.success("Đã thu hồi quyền tạm.");
          load();
        } catch (e) {
          setError(errorMessage(e));
        }
      },
    });
  }

  return (
    <Card
      title={
        <Flex align="center" gap="small">
          <span>Quyền tạm khi vắng</span>
          <InfoTip>
            Khi một người vắng, bạn cấp cho đồng nghiệp một bộ quyền trong một
            khoảng thời gian. Người nhận duyệt bằng tên của chính họ. Duyệt ghi
            vào hệ thống của công ty không bao giờ được ủy quyền: chỉ người có
            quyền đó của riêng mình mới duyệt được. Mọi lần cấp và thu hồi đều
            ghi vào nhật ký kiểm toán.
          </InfoTip>
        </Flex>
      }
    >
      <Flex vertical gap="middle">
        {error && (
          <Alert
            type="error"
            showIcon
            title={error}
            closable
            onClose={() => setError(null)}
          />
        )}
        {loadError ? (
          <LoadError error={loadError} onRetry={load} compact />
        ) : (
          <Table<MemberGrant>
            rowKey="id"
            dataSource={grants ?? []}
            loading={grants === null}
            pagination={false}
            scroll={{ x: "max-content" }}
            locale={{ emptyText: "Chưa cấp quyền tạm nào." }}
            columns={[
              {
                title: "Người nhận",
                key: "grantee",
                render: (_, row) => row.grantee.display_name,
              },
              {
                title: "Bộ quyền",
                key: "set",
                render: (_, row) => row.permission_set_name,
              },
              {
                title: "Thay cho",
                key: "away",
                render: (_, row) =>
                  row.on_behalf_of?.display_name ?? "Không ghi",
              },
              {
                title: `Từ – đến (${TIME_ZONE_LABEL})`,
                key: "window",
                render: (_, row) => (
                  <span className="whitespace-nowrap">
                    {formatDateTime(row.valid_from, { zoneLabel: false })} –{" "}
                    {formatDateTime(row.valid_until, { zoneLabel: false })}
                  </span>
                ),
              },
              {
                title: "Trạng thái",
                key: "state",
                render: (_, row) => (
                  <Tag color={STATE_COLOR[row.state]}>
                    {STATE_LABEL[row.state]}
                  </Tag>
                ),
              },
              {
                title: "Lý do",
                key: "reason",
                render: (_, row) => (
                  <Typography.Text
                    ellipsis={{ tooltip: row.reason }}
                    style={{ maxWidth: 240 }}
                  >
                    {row.reason}
                  </Typography.Text>
                ),
              },
              {
                title: "",
                key: "actions",
                fixed: "right",
                render: (_, row) =>
                  OPEN.has(row.state) ? (
                    <Button
                      danger
                      size="small"
                      onClick={() => revoke(row)}
                      aria-label={`Thu hồi quyền tạm của ${row.grantee.display_name}`}
                    >
                      Thu hồi
                    </Button>
                  ) : null,
              },
            ]}
          />
        )}

        <Form<GrantForm>
          form={form}
          layout="vertical"
          validateTrigger="onBlur"
          scrollToFirstError={{ focus: true }}
          onFinish={(values) => void give(values)}
        >
          <div className="grid gap-x-4 md:grid-cols-2">
            <Form.Item
              name="userId"
              label="Người nhận"
              rules={[{ required: true, message: "Chọn người nhận." }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                options={grantees}
                placeholder="Chọn thành viên"
                notFoundContent="Không có thành viên nào để chọn."
              />
            </Form.Item>
            <Form.Item
              name="permissionSetKey"
              label="Bộ quyền"
              rules={[{ required: true, message: "Chọn bộ quyền." }]}
            >
              <Select
                options={sets.map((s) => ({ value: s.key, label: s.name }))}
                placeholder="Chọn bộ quyền"
                notFoundContent="Chưa đọc được danh mục bộ quyền."
              />
            </Form.Item>
            <Form.Item
              name="range"
              label={`Từ – đến (${TIME_ZONE_LABEL})`}
              rules={[{ required: true, message: "Chọn thời gian." }]}
            >
              <DatePicker.RangePicker
                showTime={{ format: "HH:mm" }}
                format="HH:mm DD/MM/YYYY"
                className="w-full"
              />
            </Form.Item>
            <Form.Item name="onBehalfOf" label="Thay cho (không bắt buộc)">
              <Select
                allowClear
                showSearch
                optionFilterProp="label"
                options={people}
                placeholder="Người vắng"
              />
            </Form.Item>
          </div>
          <Form.Item
            name="reason"
            label="Lý do"
            rules={[
              {
                required: true,
                whitespace: true,
                message: "Ghi lý do cấp quyền tạm.",
              },
              { max: REASON_MAX, message: `Tối đa ${REASON_MAX} ký tự.` },
            ]}
          >
            <Input.TextArea rows={2} placeholder="Ví dụ: chị An nghỉ phép" />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={busy}>
            Cấp quyền tạm
          </Button>
        </Form>
      </Flex>
    </Card>
  );
}
