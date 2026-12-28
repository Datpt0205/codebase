"use client";

import { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  Alert,
  App,
  Badge,
  Button,
  Card,
  Flex,
  Form,
  Input,
  Modal,
  Select,
  Switch,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
  theme,
} from "antd";
import {
  BankOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  EditOutlined,
  LockOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
  UnlockOutlined,
} from "@ant-design/icons";
import type {
  PlatformOperator,
  PlatformPlan,
  PlatformTenant,
  PlatformUserRef,
  ServedWorkspace,
} from "@dw/api-client";
import { PageHeader, RegionState } from "@dw/ui";
import { apiClient } from "../../lib/session";
import { useAuth } from "../../lib/auth/auth-context";
import { errorMessage } from "../../lib/error-message";
import { formatQuantity } from "../../lib/money";
import { slugify } from "../../lib/slug";
import { tenantStatus } from "../../lib/tenant-status";
import { useLoaded } from "../../lib/use-loaded";
import { EmailPicker, type EmailOption } from "../../components/email-picker";
import { LoadError } from "../../components/load-error";
import { SupportConsole } from "../../components/platform/support-console";
import {
  OffboardingDialog,
  StartOffboardingDialog,
} from "../../components/platform/offboarding-dialog";

export default function PlatformPage() {
  const { isPlatformOperator } = useAuth();

  if (!isPlatformOperator) {
    return (
      <RegionState
        kind="forbidden"
        title="Chỉ dành cho người vận hành nền tảng"
        description="Khu vực này dành cho người vận hành nền tảng. Hãy nhờ một người vận hành thêm bạn."
      />
    );
  }
  return <PlatformConsole />;
}

/** The companies, and which one DW serves: the first one created,
 * or the one an operator switched to here. Nothing of it goes to IT or to
 * .env. Read as one: a list that cannot say which is served would offer to
 * lock it. */
async function readCompanies(): Promise<{
  tenants: PlatformTenant[];
  served: ServedWorkspace | null;
}> {
  const [tenants, served] = await Promise.all([
    apiClient().listTenants(),
    apiClient().getServedWorkspace(),
  ]);
  return { tenants, served };
}
const readOperators = () => apiClient().listOperators();

function PlatformConsole() {
  const companies = useLoaded(readCompanies);
  const operators = useLoaded(readOperators);
  const loadTenants = () => void companies.reload();
  const [users, setUsers] = useState<PlatformUserRef[]>([]);
  const emailOptions: EmailOption[] = users.map((u) => ({
    email: u.email ?? "",
    display_name: u.display_name,
  }));

  // The email pickers, read again as one opens: someone who signed in since
  // the page loaded is there. A failure keeps what was read, boxes typeable.
  const loadUsers = useCallback(() => {
    apiClient()
      .listPlatformUsers()
      .then(setUsers)
      .catch(() => {});
  }, []);
  useEffect(loadUsers, [loadUsers]);

  const [creating, setCreating] = useState(false);
  const [pending, setPending] = useState(0);
  // The tab is in the URL, so a link can name it and Back restores it.
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const tab = params.get("tab") ?? "tenants";
  const setTab = (next: string) =>
    router.replace(next === "tenants" ? pathname : `${pathname}?tab=${next}`);

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        icon={<BankOutlined />}
        title="Nền tảng"
        subtitle="Công ty, người vận hành và hỗ trợ khách. Người vận hành không đọc dữ liệu nghiệp vụ của công ty nào."
        actions={
          <Button
            type="primary"
            icon={<PlusOutlined aria-hidden />}
            onClick={() => setCreating(true)}
          >
            Công ty mới
          </Button>
        }
      />
      <CreateTenantDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={loadTenants}
      />
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: "tenants",
            label: "Công ty",
            children: (
              <TenantsCard
                tenants={companies.data?.tenants ?? null}
                loadError={companies.error}
                servedTenantId={companies.data?.served?.tenant_id ?? null}
                emailOptions={emailOptions}
                onPickEmail={loadUsers}
                onChanged={loadTenants}
              />
            ),
          },
          {
            key: "operators",
            label: "Người vận hành",
            children: (
              <OperatorsCard
                operators={operators.data}
                loadError={operators.error}
                emailOptions={emailOptions}
                onPickEmail={loadUsers}
                onChanged={() => void operators.reload()}
              />
            ),
          },
          {
            key: "support",
            label: (
              <Flex align="center" gap={6}>
                Hỗ trợ khách
                {pending > 0 && (
                  <Badge
                    count={pending}
                    aria-label={`${pending} yêu cầu chờ giao người`}
                  />
                )}
              </Flex>
            ),
            // Mounted at once, so the tab counts the waiting requests before
            // anyone opens it.
            forceRender: true,
            children: (
              <Flex vertical gap="middle">
                <SupportConsole
                  emailOptions={emailOptions}
                  onPickEmail={loadUsers}
                  onPending={setPending}
                />
              </Flex>
            ),
          },
        ]}
      />
    </div>
  );
}

const DEFAULT_PLAN = "professional";

/** A plan by what it lets the company do, its name after. */
function planLabel(plan: PlatformPlan): string {
  return plan.runs_per_day === null
    ? "Không giới hạn"
    : `${formatQuantity(plan.runs_per_day)} lượt mỗi ngày (${plan.name})`;
}

function CreateTenantDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}) {
  const { message } = App.useApp();
  const [slug, setSlug] = useState("");
  const [slugEdited, setSlugEdited] = useState(false);
  const [name, setName] = useState("");
  // The plan's daily run limit is enforced from the first run, so whoever
  // makes the company sees it and picks it (spec NT-16).
  const [plans, setPlans] = useState<PlatformPlan[] | null>(null);
  const [plansError, setPlansError] = useState<unknown>(null);
  const [planId, setPlanId] = useState(DEFAULT_PLAN);
  const loadPlans = useCallback(() => {
    apiClient()
      .listPlatformPlans()
      .then((found) => {
        setPlans(found);
        setPlansError(null);
      })
      .catch(setPlansError);
  }, []);
  useEffect(() => {
    if (open) loadPlans();
  }, [open, loadPlans]);
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setSlug("");
    setName("");
    setSlugEdited(false);
    setPlanId(DEFAULT_PLAN);
  };

  const submit = async () => {
    if (!slug.trim() || !name.trim() || plans === null) return;
    setBusy(true);
    try {
      await apiClient().createTenant({
        slug: slug.trim(),
        name: name.trim(),
        planId,
      });
      message.success(`Đã tạo công ty “${name.trim()}”.`);
      reset();
      onClose();
      onCreated();
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      title="Công ty mới"
      okText="Tạo"
      cancelText="Hủy"
      confirmLoading={busy}
      okButtonProps={{
        disabled: !slug.trim() || !name.trim() || plans === null,
      }}
      onOk={() => void submit()}
      onCancel={() => {
        reset();
        onClose();
      }}
      destroyOnHidden
    >
      <Typography.Paragraph type="secondary">
        Kèm không gian làm việc “main”. Công ty đầu tiên tự được DW phục vụ.
      </Typography.Paragraph>
      <Form layout="vertical" onFinish={() => void submit()}>
        <Form.Item label="Tên" htmlFor="tenant-name">
          <Input
            id="tenant-name"
            autoFocus
            placeholder="Công ty ABC"
            value={name}
            onChange={(e) => {
              setName(e.target.value);
              if (!slugEdited) setSlug(slugify(e.target.value));
            }}
          />
        </Form.Item>
        <Form.Item label="Mã" htmlFor="tenant-slug">
          <Input
            id="tenant-slug"
            placeholder="abc"
            value={slug}
            onChange={(e) => {
              setSlug(e.target.value);
              setSlugEdited(true);
            }}
          />
        </Form.Item>
        <Form.Item
          label="Gói: số lượt DW chạy mỗi ngày"
          htmlFor="tenant-plan"
          className="mb-0"
        >
          {plansError != null ? (
            <LoadError error={plansError} onRetry={loadPlans} compact />
          ) : (
            <Select
              id="tenant-plan"
              loading={plans === null}
              value={plans === null ? undefined : planId}
              onChange={setPlanId}
              options={(plans ?? []).map((plan) => ({
                value: plan.plan_id,
                label: planLabel(plan),
              }))}
            />
          )}
        </Form.Item>
      </Form>
    </Modal>
  );
}

const LAST_ADMIN =
  "Công ty đang hoạt động cần ít nhất một quản trị viên: giao người khác trước rồi mới gỡ người này.";

/**
 * A company's org admins: who they are, removing one (the operator's, since
 * inside the company only a Platform Admin can, and a deployment may have none), and
 * giving the role to someone who has signed in. The server refuses the last
 * admin of an active company too; the disabled button only says so first.
 */
function OrgAdminsDialog({
  tenant,
  emailOptions,
  onPickEmail,
  onClose,
  onChanged,
}: {
  tenant: PlatformTenant | null;
  emailOptions: EmailOption[];
  /** An email box opened: the accounts are read again. */
  onPickEmail: () => void;
  onClose: () => void;
  onChanged: () => void;
}) {
  const { message, modal } = App.useApp();
  const [admins, setAdmins] = useState<PlatformUserRef[] | null>(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const tenantId = tenant?.id ?? null;

  const load = useCallback(async () => {
    if (!tenantId) return;
    try {
      setAdmins(await apiClient().listOrgAdmins(tenantId));
      setLoadError(null);
    } catch (error) {
      setAdmins(null);
      setLoadError(error);
    }
  }, [tenantId]);

  useEffect(() => {
    setAdmins(null);
    setEmail("");
    void load();
  }, [load]);

  const lastOne =
    tenant?.status === "active" && admins !== null && admins.length <= 1
      ? LAST_ADMIN
      : null;

  const assign = async () => {
    if (!tenant || !email.trim()) return;
    setBusy(true);
    try {
      const ref = await apiClient().assignOrgAdmin(tenant.id, email.trim());
      message.success(`${ref.display_name} đã là quản trị viên công ty.`);
      setEmail("");
      await load();
      onChanged();
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const remove = (admin: PlatformUserRef) => {
    if (!tenant) return;
    modal.confirm({
      title: `Gỡ quyền quản trị của ${admin.display_name}?`,
      content: `${admin.display_name}${admin.email ? ` (${admin.email})` : ""} sẽ không còn quản trị “${tenant.name}”. Các vai khác của người này giữ nguyên.`,
      okText: "Gỡ quyền quản trị",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().removeOrgAdmin(tenant.id, admin.user_id);
          message.success(
            `${admin.display_name} không còn là quản trị viên công ty.`,
          );
          await load();
          onChanged();
        } catch (error) {
          message.error(errorMessage(error));
        }
      },
    });
  };

  return (
    <Modal
      open={tenant !== null}
      title={`Quản trị viên của “${tenant?.name ?? ""}”`}
      okText="Giao"
      cancelText="Đóng"
      confirmLoading={busy}
      okButtonProps={{ disabled: !email.trim() }}
      onOk={() => void assign()}
      onCancel={onClose}
      destroyOnHidden
    >
      {loadError != null ? (
        <Alert type="error" showIcon title={errorMessage(loadError)} />
      ) : admins === null ? (
        <RegionState kind="loading" compact />
      ) : admins.length === 0 ? (
        <Typography.Paragraph>
          Công ty chưa có quản trị viên.
        </Typography.Paragraph>
      ) : (
        <ul
          className="m-0 mb-4 list-none p-0"
          aria-label="Quản trị viên hiện có"
        >
          {admins.map((admin) => (
            <li key={admin.user_id} className="py-1.5">
              <Flex justify="space-between" align="center" gap="small">
                <div className="min-w-0">
                  <Typography.Text strong className="block">
                    {admin.display_name}
                  </Typography.Text>
                  <Typography.Text type="secondary" className="text-xs">
                    {admin.email ?? "—"}
                  </Typography.Text>
                </div>
                <Tooltip title={lastOne}>
                  <span className="inline-block">
                    <Button
                      size="small"
                      danger
                      icon={<DeleteOutlined aria-hidden />}
                      aria-label={`Gỡ quyền quản trị của ${admin.display_name}`}
                      disabled={lastOne !== null}
                      onClick={() => remove(admin)}
                    >
                      Gỡ
                    </Button>
                  </span>
                </Tooltip>
              </Flex>
            </li>
          ))}
        </ul>
      )}
      {lastOne && admins !== null && admins.length > 0 && (
        <Typography.Paragraph>{lastOne}</Typography.Paragraph>
      )}
      <Typography.Paragraph type="secondary">
        Giao thêm: người được giao có vai “Quản trị hệ thống” trong không gian
        làm việc “main”, và phải đã đăng nhập DW ít nhất một lần.
      </Typography.Paragraph>
      <label htmlFor="org-admin-email">Email</label>
      <EmailPicker
        id="org-admin-email"
        className="w-full"
        value={email}
        onChange={setEmail}
        options={emailOptions}
        onOpen={onPickEmail}
        placeholder="Chọn hoặc gõ email…"
      />
    </Modal>
  );
}

function TenantsCard({
  tenants,
  loadError,
  servedTenantId,
  emailOptions,
  onPickEmail,
  onChanged,
}: {
  tenants: PlatformTenant[] | null;
  loadError: unknown;
  servedTenantId: string | null;
  emailOptions: EmailOption[];
  /** An email box opened: the accounts are read again. */
  onPickEmail: () => void;
  onChanged: () => void;
}) {
  const { message, modal } = App.useApp();
  const [assignFor, setAssignFor] = useState<PlatformTenant | null>(null);
  const [renameFor, setRenameFor] = useState<PlatformTenant | null>(null);
  const [offboardFor, setOffboardFor] = useState<PlatformTenant | null>(null);
  const [leavingFor, setLeavingFor] = useState<PlatformTenant | null>(null);
  const [newName, setNewName] = useState("");
  const [busy, setBusy] = useState(false);

  const rename = async () => {
    if (!renameFor || !newName.trim()) return;
    setBusy(true);
    try {
      const t = await apiClient().renameTenant(renameFor.id, newName.trim());
      message.success(`Đã đổi tên thành “${t.name}”.`);
      setRenameFor(null);
      setNewName("");
      onChanged();
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const toggleLock = (t: PlatformTenant) => {
    const locking = t.status !== "locked";
    modal.confirm({
      title: locking ? `Khóa công ty “${t.name}”?` : `Mở khóa “${t.name}”?`,
      content: locking
        ? "Mọi thành viên của công ty sẽ không vào được tới khi mở khóa."
        : "Thành viên của công ty sẽ vào lại được.",
      okText: locking ? "Khóa" : "Mở khóa",
      okButtonProps: { danger: locking },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().setTenantLocked(t.id, locking);
          message.success(
            locking ? `Đã khóa ${t.name}.` : `Đã mở khóa ${t.name}.`,
          );
          onChanged();
        } catch (error) {
          message.error(errorMessage(error));
        }
      },
    });
  };

  const toggleSupport = (t: PlatformTenant) => {
    const on = !t.support_access;
    modal.confirm({
      title: on
        ? `Cho “${t.name}” dùng quyền hỗ trợ?`
        : `Tắt quyền hỗ trợ của “${t.name}”?`,
      content: on
        ? "Công ty tự cấp từng lần cho đội hỗ trợ. Bật ở đây chưa mở dữ liệu nào."
        : "Người hỗ trợ đang xem sẽ bị dừng ngay. Công ty không cấp thêm được cho tới khi bật lại.",
      okText: on ? "Bật" : "Tắt",
      okButtonProps: { danger: !on },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().setSupportAccess(t.id, on);
          message.success(
            on
              ? `${t.name} dùng được quyền hỗ trợ.`
              : `Đã tắt quyền hỗ trợ của ${t.name}.`,
          );
          onChanged();
        } catch (error) {
          message.error(errorMessage(error));
        }
      },
    });
  };

  const serve = (t: PlatformTenant) => {
    modal.confirm({
      title: `Phục vụ công ty “${t.name}”?`,
      content: `Từ giờ thư và hồ sơ của máy chủ này sẽ đi vào “${t.name}”, không vào công ty đang được phục vụ nữa. DW khởi động lại trong khoảng một phút.`,
      okText: "Phục vụ công ty này",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().serveTenant(t.id);
          message.success(`DW đang chuyển sang phục vụ ${t.name}.`);
          onChanged();
        } catch (error) {
          message.error(errorMessage(error));
        }
      },
    });
  };

  return (
    <Card>
      {loadError != null && (
        <LoadError error={loadError} onRetry={onChanged} compact />
      )}
      {tenants === null ? (
        loadError == null && <RegionState kind="loading" compact />
      ) : tenants.length === 0 ? (
        <RegionState
          kind="empty"
          compact
          title="Chưa có công ty nào"
          description="Bấm “Công ty mới” để tạo công ty đầu tiên."
        />
      ) : (
        <Table<PlatformTenant>
          rowKey="id"
          size="small"
          pagination={false}
          scroll={{ x: "max-content" }}
          dataSource={tenants}
          columns={[
            {
              title: "Công ty",
              key: "company",
              render: (_, t) => (
                <Flex vertical gap={4}>
                  <Flex wrap align="center" gap="small">
                    <Typography.Text strong>{t.name}</Typography.Text>
                    {t.id === servedTenantId && (
                      <Tag
                        color="success"
                        icon={<CheckCircleOutlined aria-hidden />}
                      >
                        Đang nhận thư và hồ sơ
                      </Tag>
                    )}
                  </Flex>
                  <Typography.Text type="secondary" className="text-xs">
                    {t.slug}
                  </Typography.Text>
                </Flex>
              ),
            },
            {
              title: "Không gian làm việc",
              dataIndex: "workspace_count",
              align: "right",
            },
            { title: "Thành viên", dataIndex: "member_count", align: "right" },
            {
              title: "Trạng thái",
              dataIndex: "status",
              render: (value: string) => (
                <Tag color={tenantStatus(value).color}>
                  {tenantStatus(value).label}
                </Tag>
              ),
            },
            {
              title: "Quyền hỗ trợ",
              dataIndex: "support_access",
              render: (value: boolean, t) =>
                t.status === "offboarding" ||
                t.status === "offboarded" ? null : (
                  <Switch
                    size="small"
                    checked={value}
                    aria-label={`Quyền hỗ trợ của ${t.name}`}
                    onChange={() => toggleSupport(t)}
                  />
                ),
            },
            {
              title: "Thao tác",
              key: "actions",
              align: "right",
              render: (_, t) => (
                <Flex gap="small" justify="end" wrap>
                  {t.id !== servedTenantId && t.status === "active" && (
                    <Button size="small" onClick={() => serve(t)}>
                      Phục vụ công ty này
                    </Button>
                  )}
                  <Button
                    size="small"
                    icon={<SafetyCertificateOutlined aria-hidden />}
                    onClick={() => setAssignFor(t)}
                  >
                    Quản trị viên
                  </Button>
                  <Button
                    size="small"
                    icon={<EditOutlined aria-hidden />}
                    onClick={() => {
                      setRenameFor(t);
                      setNewName(t.name);
                    }}
                  >
                    Đổi tên
                  </Button>
                  {t.status !== "offboarding" && t.status !== "offboarded" && (
                    <Button
                      size="small"
                      icon={
                        t.status === "locked" ? (
                          <UnlockOutlined aria-hidden />
                        ) : (
                          <LockOutlined aria-hidden />
                        )
                      }
                      onClick={() => toggleLock(t)}
                    >
                      {t.status === "locked" ? "Mở khóa" : "Khóa"}
                    </Button>
                  )}
                  {t.status === "offboarding" || t.status === "offboarded" ? (
                    <Button size="small" onClick={() => setLeavingFor(t)}>
                      Tiến độ rời
                    </Button>
                  ) : t.id === servedTenantId ? (
                    <Tooltip title="DW đang phục vụ công ty này: chọn công ty khác để phục vụ trước.">
                      <span>
                        <Button size="small" danger disabled>
                          Cho rời nền tảng
                        </Button>
                      </span>
                    </Tooltip>
                  ) : (
                    <Button
                      size="small"
                      danger
                      onClick={() => setOffboardFor(t)}
                    >
                      Cho rời nền tảng
                    </Button>
                  )}
                </Flex>
              ),
            },
          ]}
        />
      )}
      <StartOffboardingDialog
        tenant={offboardFor}
        onClose={() => setOffboardFor(null)}
        onStarted={(t) => {
          setOffboardFor(null);
          setLeavingFor({ ...t, status: "offboarding" });
          onChanged();
        }}
      />
      <OffboardingDialog
        tenant={leavingFor}
        onClose={() => setLeavingFor(null)}
        onFinalized={() => {
          setLeavingFor(null);
          onChanged();
        }}
      />
      <OrgAdminsDialog
        tenant={assignFor}
        emailOptions={emailOptions}
        onPickEmail={onPickEmail}
        onClose={() => setAssignFor(null)}
        onChanged={onChanged}
      />
      <Modal
        open={renameFor !== null}
        title={`Đổi tên “${renameFor?.name ?? ""}”`}
        okText="Lưu"
        cancelText="Hủy"
        confirmLoading={busy}
        okButtonProps={{ disabled: !newName.trim() }}
        onOk={() => void rename()}
        onCancel={() => setRenameFor(null)}
        destroyOnHidden
      >
        <label htmlFor="tenant-new-name">Tên mới</label>
        <Input
          id="tenant-new-name"
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
        />
      </Modal>
    </Card>
  );
}

function OperatorsCard({
  operators,
  loadError,
  emailOptions,
  onPickEmail,
  onChanged,
}: {
  operators: PlatformOperator[] | null;
  loadError: unknown;
  emailOptions: EmailOption[];
  /** An email box opened: the accounts are read again. */
  onPickEmail: () => void;
  onChanged: () => void;
}) {
  const { principalId } = useAuth();
  const { message, modal } = App.useApp();
  const { token } = theme.useToken();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);

  const add = async () => {
    if (!email.trim()) return;
    setBusy(true);
    try {
      const ref = await apiClient().addOperator(email.trim());
      message.success(`${ref.display_name} đã là người vận hành nền tảng.`);
      setEmail("");
      onChanged();
    } catch (error) {
      message.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const remove = (operator: PlatformOperator) => {
    modal.confirm({
      title: `Gỡ ${operator.display_name} khỏi người vận hành?`,
      okText: "Gỡ",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().removeOperator(operator.user_id);
          message.success("Đã gỡ người vận hành.");
          onChanged();
        } catch (error) {
          message.error(errorMessage(error));
        }
      },
    });
  };

  return (
    <Card>
      <Flex vertical gap="middle">
        <Typography.Text type="secondary">
          Người quản lý cả nền tảng: tạo công ty, giao quản trị viên công ty,
          điều phối hỗ trợ. Quản trị viên của một công ty được giao ở tab “Công
          ty”.
        </Typography.Text>
        <Flex wrap align="end" gap="small">
          <Flex vertical gap={4}>
            <label htmlFor="operator-email">Email</label>
            <EmailPicker
              id="operator-email"
              className="w-64"
              value={email}
              onChange={setEmail}
              options={emailOptions}
              onOpen={onPickEmail}
              placeholder="Chọn hoặc gõ email…"
            />
          </Flex>
          <Button
            type="primary"
            icon={<PlusOutlined aria-hidden />}
            loading={busy}
            disabled={!email.trim()}
            onClick={() => void add()}
          >
            Thêm người vận hành
          </Button>
        </Flex>
        {loadError != null && (
          <LoadError error={loadError} onRetry={onChanged} compact />
        )}
        {operators === null ? (
          loadError == null && <RegionState kind="loading" compact />
        ) : operators.length === 0 ? (
          <RegionState kind="empty" compact title="Chưa có người vận hành" />
        ) : (
          <ul className="m-0 list-none p-0">
            {operators.map((o) => (
              <li
                key={o.user_id}
                className="py-2"
                style={{
                  borderBottom: `1px solid ${token.colorBorderSecondary}`,
                }}
              >
                <Flex justify="space-between" align="center" gap="small">
                  <div className="min-w-0">
                    <Typography.Text strong ellipsis className="block">
                      {o.display_name}
                    </Typography.Text>
                    <Typography.Text type="secondary" className="text-xs">
                      {o.email ?? o.user_id}
                    </Typography.Text>
                  </div>
                  {/* An operator cannot remove themselves: the last one would
                      lock everybody out of provisioning. */}
                  {o.user_id !== principalId && (
                    <Button
                      type="text"
                      danger
                      icon={<DeleteOutlined aria-hidden />}
                      aria-label={`Gỡ ${o.display_name}`}
                      onClick={() => remove(o)}
                    />
                  )}
                </Flex>
              </li>
            ))}
          </ul>
        )}
      </Flex>
    </Card>
  );
}
