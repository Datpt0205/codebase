"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  App,
  Button,
  Flex,
  Input,
  Modal,
  Steps,
  Typography,
} from "antd";
import type { OffboardingStatus, PlatformTenant } from "@dw/api-client";
import { RegionState } from "@dw/ui";
import { LoadError } from "../load-error";
import { formatDateTime } from "../../lib/dates";
import { errorMessage } from "../../lib/error-message";
import { apiClient } from "../../lib/session";

// The worker's lane moves requested -> exporting -> purging -> completed, or
// to failed from any of the first three (`OffboardingStatus` in dw_platform).
const STEPS = ["requested", "exporting", "purging", "completed"] as const;
const STEP_LABEL: Record<(typeof STEPS)[number], string> = {
  requested: "Đã yêu cầu",
  exporting: "Xuất dữ liệu",
  purging: "Xóa dữ liệu",
  completed: "Xong",
};
const POLL_MS = 5_000;

/**
 * Start a company's leaving, typed by name: the lane exports then purges every
 * row and file of it, and nothing brings them back but the export.
 */
export function StartOffboardingDialog({
  tenant,
  onClose,
  onStarted,
}: {
  tenant: PlatformTenant | null;
  onClose: () => void;
  onStarted: (tenant: PlatformTenant) => void;
}) {
  const { message } = App.useApp();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const matches = tenant !== null && typed.trim() === tenant.name;

  const start = async () => {
    if (!tenant || !matches) return;
    setBusy(true);
    setError(null);
    try {
      await apiClient().startOffboarding(tenant.id);
      message.success(`${tenant.name} bắt đầu rời nền tảng.`);
      setTyped("");
      onStarted(tenant);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={tenant !== null}
      title={`Cho “${tenant?.name ?? ""}” rời nền tảng?`}
      okText="Bắt đầu rời"
      okButtonProps={{ danger: true, disabled: !matches }}
      cancelText="Hủy"
      confirmLoading={busy}
      onOk={() => void start()}
      onCancel={() => {
        if (!busy) {
          setTyped("");
          setError(null);
          onClose();
        }
      }}
      destroyOnHidden
    >
      <Flex vertical gap="small">
        <Typography.Paragraph>
          Công ty bị khóa ngay. Toàn bộ dữ liệu và tệp được xuất thành một gói,
          rồi xóa khỏi nền tảng; chỉ gói xuất còn lại.
        </Typography.Paragraph>
        <label htmlFor="offboard-confirm-name">
          Gõ tên công ty để xác nhận: <strong>{tenant?.name}</strong>
        </label>
        <Input
          id="offboard-confirm-name"
          value={typed}
          autoComplete="off"
          onChange={(e) => setTyped(e.target.value)}
        />
        {error && <Alert type="error" showIcon title={error} />}
      </Flex>
    </Modal>
  );
}

/**
 * Where a company's leaving stands, read again every few seconds while the
 * lane works, and the operator's second step once it reads `completed`.
 */
export function OffboardingDialog({
  tenant,
  onClose,
  onFinalized,
}: {
  tenant: PlatformTenant | null;
  onClose: () => void;
  onFinalized: () => void;
}) {
  const { message, modal } = App.useApp();
  const [status, setStatus] = useState<OffboardingStatus | null>(null);
  const [error, setError] = useState<unknown>(null);
  const tenantId = tenant?.id ?? null;

  const load = useCallback(async () => {
    if (!tenantId) return;
    try {
      setStatus(await apiClient().offboardingStatus(tenantId));
      setError(null);
    } catch (e) {
      setError(e);
    }
  }, [tenantId]);

  useEffect(() => {
    setStatus(null);
    setError(null);
    void load();
  }, [load]);

  const working =
    status !== null &&
    status.status !== "completed" &&
    status.status !== "failed";
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(timer);
  }, [working, load]);

  const finalize = () => {
    if (!tenant) return;
    modal.confirm({
      title: `Hoàn tất cho “${tenant.name}” rời nền tảng?`,
      content:
        "Dữ liệu đã xóa xong. Công ty chuyển sang “Đã rời nền tảng” và không mở lại được.",
      okText: "Hoàn tất",
      okButtonProps: { danger: true },
      cancelText: "Hủy",
      autoFocusButton: "cancel",
      onOk: async () => {
        try {
          await apiClient().finalizeOffboarding(tenant.id);
          message.success(`${tenant.name} đã rời nền tảng.`);
          onFinalized();
        } catch (e) {
          message.error(errorMessage(e));
        }
      },
    });
  };

  const failed = status?.status === "failed";
  const current = status
    ? STEPS.indexOf(status.status as (typeof STEPS)[number])
    : -1;
  const canFinalize =
    status?.status === "completed" && tenant?.status === "offboarding";

  return (
    <Modal
      open={tenant !== null}
      title={`Rời nền tảng: ${tenant?.name ?? ""}`}
      onCancel={onClose}
      footer={
        <Flex justify="end" gap="small">
          <Button onClick={onClose}>Đóng</Button>
          {canFinalize && (
            <Button type="primary" danger onClick={finalize}>
              Hoàn tất rời nền tảng
            </Button>
          )}
        </Flex>
      }
      destroyOnHidden
    >
      {error ? (
        <LoadError error={error} onRetry={() => void load()} compact />
      ) : status === null ? (
        <RegionState kind="loading" compact />
      ) : (
        <Flex vertical gap="middle">
          {/* A failure does not say which step it stopped at. */}
          {!failed && (
            <Steps
              direction="vertical"
              size="small"
              current={current}
              status={current === STEPS.length - 1 ? "finish" : "process"}
              items={STEPS.map((step) => ({ title: STEP_LABEL[step] }))}
            />
          )}
          {failed && (
            <Alert
              type="error"
              showIcon
              title="Lần rời này dừng vì lỗi"
              description={status.error ?? undefined}
            />
          )}
          <div role="status">
            <Typography.Text>
              Yêu cầu lúc {formatDateTime(status.requested_at)} · cập nhật{" "}
              {formatDateTime(status.updated_at)}
            </Typography.Text>
            {status.export_key && (
              <Typography.Paragraph>
                Gói xuất:{" "}
                <Typography.Text code>{status.export_key}</Typography.Text>
              </Typography.Paragraph>
            )}
            {tenant?.status === "offboarded" && (
              <Typography.Paragraph>
                Công ty đã rời nền tảng.
              </Typography.Paragraph>
            )}
          </div>
        </Flex>
      )}
    </Modal>
  );
}
