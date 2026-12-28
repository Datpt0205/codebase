"use client";

import { useCallback, useState, type ReactNode } from "react";
import {
  Alert,
  App,
  Button,
  Flex,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { CustomerServiceOutlined, PlusOutlined } from "@ant-design/icons";
import {
  ApiError,
  type SupportGrant,
  type SupportScopeSet,
} from "@dw/api-client";
import { PageHeader, RegionState } from "@dw/ui";
import { LoadError } from "../../../components/load-error";
import { useAuth } from "../../../lib/auth/auth-context";
import { formatDateTime, TIME_ZONE_LABEL } from "../../../lib/dates";
import { errorMessage } from "../../../lib/error-message";
import { useIdempotencyKeys } from "../../../lib/idempotency";
import { apiClient } from "../../../lib/session";
import { useCachedResource } from "../../../lib/use-cached-resource";

// The server's names for the two sides (ADR 0024); it checks both again.
const REQUEST = "support.request";
const GRANT = "support.grant";
// The service's bounds (`support_access.MAX_DURATION_HOURS`, `MAX_REASON_LENGTH`).
const MAX_HOURS = 336;
const MAX_REASON = 300;
const NOT_ENABLED = "support_access_not_enabled";

/** A grant's state as the server derives it; one label each. */
const STATE: Record<string, { label: string; color: string }> = {
  pending_approval: { label: "Chờ duyệt", color: "processing" },
  pending_assignment: { label: "Chờ đội hỗ trợ nhận", color: "processing" },
  active: { label: "Đang hiệu lực", color: "success" },
  expired: { label: "Đã hết hạn", color: "default" },
  ineffective: { label: "Mất hiệu lực", color: "warning" },
  rejected: { label: "Đã từ chối", color: "default" },
  revoked: { label: "Đã thu hồi", color: "default" },
};
// What a granter may still revoke: the stored statuses the service calls open.
const OPEN = new Set(["pending_approval", "pending_assignment", "active"]);
const GRANTER_ONLY = "Chỉ người giữ quyền cấp hỗ trợ làm được việc này.";

function notEnabled(error: unknown): boolean {
  return (
    error instanceof ApiError && error.body.details?.reason_code === NOT_ENABLED
  );
}

/**
 * "Cấp quyền hỗ trợ" (ADR 0024, the customer's side): the support grants on
 * this workspace. A holder of `support.request` (the org admin) asks and sees
 * their own requests; a holder of `support.grant` (a head) sees every grant,
 * grants directly, approves or rejects a request and revokes. The operators
 * pick the staff member; nobody here names one.
 */
export default function SupportAccessPage() {
  const { hasScope } = useAuth();
  const canGrant = hasScope(GRANT);
  if (!canGrant && !hasScope(REQUEST)) {
    return (
      <RegionState
        kind="forbidden"
        description="Cần quyền yêu cầu hoặc cấp quyền hỗ trợ để xem trang này."
      />
    );
  }
  return <Grants canGrant={canGrant} />;
}

function Grants({ canGrant }: { canGrant: boolean }) {
  const { message, modal } = App.useApp();
  const keys = useIdempotencyKeys();
  const grants = useCachedResource<SupportGrant[]>(
    "support/grants",
    useCallback(() => apiClient().listSupportGrants(), []),
  );
  const [asking, setAsking] = useState(false);
  const [rejecting, setRejecting] = useState<SupportGrant | null>(null);

  const act = async (
    grant: SupportGrant,
    action: "approve" | "revoke",
    done: string,
  ) => {
    const id = `${action}:${grant.id}`;
    try {
      const key = keys.keyFor(id, null);
      if (action === "approve")
        await apiClient().approveSupportGrant(grant.id, key);
      else await apiClient().revokeSupportGrant(grant.id, key);
      keys.settle(id);
      message.success(done);
      grants.reload();
    } catch (error) {
      message.error(errorMessage(error));
    }
  };

  const approve = (grant: SupportGrant) =>
    modal.confirm({
      title: `Duyệt yêu cầu ${grant.code}?`,
      content: `${grant.scope_set_label} · ${grant.resource_label} · ${grant.duration_hours} giờ, tính từ lúc đội hỗ trợ nhận. Lý do: ${grant.reason}`,
      okText: "Duyệt",
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: () => act(grant, "approve", `Đã duyệt ${grant.code}.`),
    });

  const revoke = (grant: SupportGrant) =>
    modal.confirm({
      title: `Thu hồi quyền ${grant.code}?`,
      content:
        "Đội hỗ trợ mất quyền xem từ yêu cầu kế tiếp. Muốn hỗ trợ lại phải yêu cầu mới.",
      okText: "Thu hồi",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: () => act(grant, "revoke", `Đã thu hồi ${grant.code}.`),
    });

  if (grants.error && notEnabled(grants.error)) {
    return (
      <div className="mx-auto max-w-5xl">
        <Header canGrant={canGrant} />
        <RegionState
          kind="entitlement"
          title="Công ty chưa bật quyền hỗ trợ"
          description="Nhờ người vận hành nền tảng bật tính năng hỗ trợ cho công ty."
        />
      </div>
    );
  }

  const list = grants.data ?? [];
  const waiting = list.filter((g) => g.state === "pending_approval").length;
  const active = list.filter((g) => g.state === "active").length;

  return (
    <div className="mx-auto max-w-5xl">
      <Header
        canGrant={canGrant}
        subtitle={
          grants.data
            ? `${active} đang hiệu lực · ${waiting} chờ duyệt`
            : undefined
        }
        onAsk={() => setAsking(true)}
      />
      {grants.error ? (
        <LoadError error={grants.error} onRetry={grants.reload} />
      ) : (
        <Table<SupportGrant>
          rowKey="id"
          size="small"
          loading={grants.loading}
          dataSource={list}
          pagination={false}
          scroll={{ x: "max-content" }}
          locale={{
            emptyText: grants.loading ? (
              " "
            ) : (
              <RegionState
                kind="empty"
                compact
                title="Chưa có quyền hỗ trợ nào"
                description={
                  canGrant
                    ? "Khi cần đội hỗ trợ xem dữ liệu, bấm “Cấp quyền hỗ trợ”."
                    : "Khi cần đội hỗ trợ xem dữ liệu, bấm “Yêu cầu hỗ trợ”."
                }
              />
            ),
          }}
          expandable={{
            expandedRowRender: (grant) => (
              <Flex vertical gap={4}>
                <Typography.Text>Lý do: {grant.reason}</Typography.Text>
                {grant.reject_reason && (
                  <Typography.Text>
                    Lý do từ chối: {grant.reject_reason}
                  </Typography.Text>
                )}
                <Typography.Text>
                  Yêu cầu lúc {formatDateTime(grant.requested_at)}
                </Typography.Text>
              </Flex>
            ),
          }}
          columns={[
            {
              title: "Mã",
              dataIndex: "code",
              render: (code: string) => (
                <Typography.Text code>{code}</Typography.Text>
              ),
            },
            {
              title: "Được xem",
              key: "scope",
              render: (_, grant) =>
                `${grant.scope_set_label} · ${grant.resource_label}`,
            },
            {
              title: "Thời hạn",
              dataIndex: "duration_hours",
              align: "right",
              render: (hours: number) => `${hours} giờ`,
            },
            {
              title: "Trạng thái",
              dataIndex: "state",
              render: (state: string) => {
                const shown = STATE[state] ?? {
                  label: state,
                  color: "default",
                };
                return <Tag color={shown.color}>{shown.label}</Tag>;
              },
            },
            {
              title: `Hết hạn (${TIME_ZONE_LABEL})`,
              dataIndex: "expires_at",
              render: (value: string | null) =>
                value
                  ? formatDateTime(value, { zoneLabel: false })
                  : "Chưa bắt đầu",
            },
            {
              title: "Thao tác",
              key: "actions",
              fixed: "right",
              render: (_, grant) => (
                <Flex gap="small" wrap>
                  {grant.status === "pending_approval" && (
                    <>
                      <Granter canGrant={canGrant}>
                        <Button
                          size="small"
                          type="primary"
                          disabled={!canGrant}
                          onClick={() => approve(grant)}
                        >
                          Duyệt
                        </Button>
                      </Granter>
                      <Granter canGrant={canGrant}>
                        <Button
                          size="small"
                          disabled={!canGrant}
                          onClick={() => setRejecting(grant)}
                        >
                          Từ chối
                        </Button>
                      </Granter>
                    </>
                  )}
                  {OPEN.has(grant.status) && (
                    <Granter canGrant={canGrant}>
                      <Button
                        size="small"
                        danger
                        disabled={!canGrant}
                        aria-label={`Thu hồi ${grant.code}`}
                        onClick={() => revoke(grant)}
                      >
                        Thu hồi
                      </Button>
                    </Granter>
                  )}
                </Flex>
              ),
            },
          ]}
        />
      )}
      {/* Mounted when opened, so the catalogue is asked for when needed. */}
      {asking && (
        <AskDialog
          canGrant={canGrant}
          onClose={() => setAsking(false)}
          onDone={() => {
            setAsking(false);
            grants.reload();
          }}
        />
      )}
      <RejectDialog
        grant={rejecting}
        onClose={() => setRejecting(null)}
        onDone={() => {
          setRejecting(null);
          grants.reload();
        }}
      />
    </div>
  );
}

function Header({
  canGrant,
  subtitle,
  onAsk,
}: {
  canGrant: boolean;
  subtitle?: string;
  onAsk?: () => void;
}) {
  return (
    <PageHeader
      icon={<CustomerServiceOutlined />}
      title="Cấp quyền hỗ trợ"
      subtitle={subtitle}
      help="Đội hỗ trợ chỉ xem được dữ liệu của công ty qua một quyền do công ty cấp: phạm vi xem, thời hạn và lý do. Người vận hành chọn nhân viên hỗ trợ; công ty không chọn người. Mọi lượt xem ghi vào nhật ký kiểm toán với mã quyền, và quyền mất hiệu lực ngay khi thu hồi."
      actions={
        onAsk && (
          <Button
            type="primary"
            icon={<PlusOutlined aria-hidden />}
            onClick={onAsk}
          >
            {canGrant ? "Cấp quyền hỗ trợ" : "Yêu cầu hỗ trợ"}
          </Button>
        )
      }
    />
  );
}

/** A granter's action: offered to everyone, disabled with the reason otherwise. */
function Granter({
  canGrant,
  children,
}: {
  canGrant: boolean;
  children: ReactNode;
}) {
  if (canGrant) return <>{children}</>;
  return (
    <Tooltip title={GRANTER_ONLY}>
      <span>{children}</span>
    </Tooltip>
  );
}

interface AskValues {
  scope_set_key: string;
  duration_hours: number;
  reason: string;
}

function AskDialog({
  canGrant,
  onClose,
  onDone,
}: {
  canGrant: boolean;
  onClose: () => void;
  onDone: () => void;
}) {
  const { message } = App.useApp();
  const keys = useIdempotencyKeys();
  const [form] = Form.useForm<AskValues>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const catalog = useCachedResource<SupportScopeSet[]>(
    "support/catalog",
    useCallback(() => apiClient().supportCatalog(), []),
  );

  const submit = async (values: AskValues) => {
    const set = catalog.data?.find((s) => s.key === values.scope_set_key);
    // A set names the resources it is offered for; the workspace is the one
    // every set registered today carries (ADR 0024, decision 9: the platform does not know a context's resources).
    const resourceType = set?.resource_types.includes("workspace")
      ? "workspace"
      : set?.resource_types[0];
    if (!set || !resourceType) return;
    const body = {
      scope_set_key: set.key,
      resource_type: resourceType,
      reason: values.reason.trim(),
      duration_hours: values.duration_hours,
    };
    setBusy(true);
    setError(null);
    try {
      const grant = await apiClient().requestSupportGrant(
        body,
        keys.keyFor("ask", body),
      );
      keys.settle("ask");
      form.resetFields();
      message.success(
        canGrant
          ? `Đã cấp ${grant.code}; chờ đội hỗ trợ nhận.`
          : `Đã gửi ${grant.code}; chờ người có quyền duyệt.`,
      );
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      title={canGrant ? "Cấp quyền hỗ trợ" : "Yêu cầu hỗ trợ"}
      okText={canGrant ? "Cấp quyền" : "Gửi yêu cầu"}
      cancelText="Hủy"
      confirmLoading={busy}
      onOk={() => form.submit()}
      onCancel={() => {
        if (!busy) onClose();
      }}
      destroyOnHidden
    >
      <Form<AskValues>
        form={form}
        layout="vertical"
        validateTrigger="onBlur"
        initialValues={{ duration_hours: 24 }}
        onFinish={(values) => void submit(values)}
      >
        {catalog.error ? (
          <LoadError error={catalog.error} onRetry={catalog.reload} compact />
        ) : (
          <Form.Item
            name="scope_set_key"
            label="Đội hỗ trợ được xem"
            rules={[{ required: true, message: "Chọn phạm vi xem" }]}
          >
            <Select
              loading={catalog.loading}
              options={(catalog.data ?? []).map((s) => ({
                value: s.key,
                label: s.label,
              }))}
              notFoundContent="Chưa có phạm vi nào được mở cho hỗ trợ"
            />
          </Form.Item>
        )}
        <Form.Item
          name="duration_hours"
          label="Thời hạn (giờ)"
          extra={`Từ 1 đến ${MAX_HOURS} giờ, tính từ lúc đội hỗ trợ nhận.`}
          rules={[{ required: true, message: "Nhập thời hạn" }]}
        >
          <InputNumber min={1} max={MAX_HOURS} precision={0} />
        </Form.Item>
        <Form.Item
          name="reason"
          label="Lý do"
          rules={[
            { required: true, whitespace: true, message: "Nhập lý do" },
            { max: MAX_REASON, message: `Tối đa ${MAX_REASON} ký tự` },
          ]}
        >
          <Input.TextArea
            rows={3}
            maxLength={MAX_REASON}
            showCount
            placeholder="Ví dụ: đơn PO-123 đọc sai số lượng"
          />
        </Form.Item>
        {error && <Alert type="error" showIcon title={error} />}
      </Form>
    </Modal>
  );
}

function RejectDialog({
  grant,
  onClose,
  onDone,
}: {
  grant: SupportGrant | null;
  onClose: () => void;
  onDone: () => void;
}) {
  const { message } = App.useApp();
  const keys = useIdempotencyKeys();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const reject = async () => {
    if (!grant || !reason.trim()) return;
    const id = `reject:${grant.id}`;
    setBusy(true);
    setError(null);
    try {
      await apiClient().rejectSupportGrant(
        grant.id,
        reason.trim(),
        keys.keyFor(id, reason.trim()),
      );
      keys.settle(id);
      setReason("");
      message.success(`Đã từ chối ${grant.code}.`);
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={grant !== null}
      title={`Từ chối yêu cầu ${grant?.code ?? ""}`}
      okText="Từ chối"
      okButtonProps={{ danger: true, disabled: !reason.trim() }}
      cancelText="Hủy"
      confirmLoading={busy}
      onOk={() => void reject()}
      onCancel={() => {
        if (!busy) onClose();
      }}
      destroyOnHidden
    >
      <Flex vertical gap="small">
        <label htmlFor="support-reject-reason">Lý do từ chối</label>
        <Input.TextArea
          id="support-reject-reason"
          rows={3}
          maxLength={MAX_REASON}
          showCount
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        {error && <Alert type="error" showIcon title={error} />}
      </Flex>
    </Modal>
  );
}
