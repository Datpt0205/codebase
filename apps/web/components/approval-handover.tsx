"use client";

import { useState } from "react";
import { Alert, App, Button, Flex, Select, Tooltip, Typography } from "antd";
import { SwapOutlined } from "@ant-design/icons";
import type { Approval, ApprovalCandidate } from "@dw/contracts";
import { OFFLINE_REASON, useOnline } from "@dw/ui";
import { errorMessage } from "../lib/error-message";
import { apiClient } from "../lib/session";

type Refusal = NonNullable<Approval["hand_over_refusal"]>;

/** Why the viewer may not hand this approval over, one sentence per reason the server gives. */
export const HAND_OVER_REFUSAL: Record<Refusal, string> = {
  decided: "Yêu cầu này đã được quyết hoặc đã hủy.",
  maker:
    "Bạn tạo yêu cầu này hoặc đã làm việc cần quyết, nên không chọn người quyết được (tách nhiệm).",
  not_a_decider:
    "Chuyển được khi bạn có quyền quyết yêu cầu này, hoặc khi yêu cầu đang được chuyển cho bạn.",
  type_not_handed_over:
    "Loại yêu cầu này chỉ đúng người được phép mới quyết được, nên chưa chuyển cho người khác được.",
};

/**
 * Whose turn it is, and "Chuyển cho…": hand a pending
 * approval to a colleague who may decide it too. Handing over names whose
 * turn it is; anyone with the right may still decide. The server says
 * whether the viewer may (`hand_over_refusal`) and enforces it; the
 * candidates are its answer too.
 */
export function ApprovalHandover({
  approval,
  onHanded,
}: {
  approval: Approval;
  onHanded: (approval: Approval) => void;
}) {
  const { message } = App.useApp();
  const online = useOnline();
  const [open, setOpen] = useState(false);
  const [candidates, setCandidates] = useState<ApprovalCandidate[] | null>(
    null,
  );
  const [chosen, setChosen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refusal = approval.hand_over_refusal;
  const reason = refusal
    ? HAND_OVER_REFUSAL[refusal]
    : online
      ? null
      : OFFLINE_REASON;
  const selectId = `handover-${approval.id}`;

  async function start() {
    setOpen(true);
    setError(null);
    try {
      setCandidates(await apiClient().listApprovalCandidates(approval.id));
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function hand() {
    if (!chosen) return;
    setBusy(true);
    try {
      const handed = await apiClient().nominateApproval(approval.id, chosen);
      setOpen(false);
      setChosen(null);
      setError(null);
      message.success(
        `Đã chuyển cho ${handed.nominee_name ?? "người được chọn"}.`,
      );
      onHanded(handed);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const turn = approval.nominated_to_me
    ? "Đã chuyển cho bạn quyết."
    : approval.nominee_name
      ? `Đến lượt ${approval.nominee_name} quyết. Người khác có quyền vẫn quyết được.`
      : null;
  const trigger = (
    <Button
      icon={<SwapOutlined aria-hidden />}
      disabled={reason !== null}
      onClick={() => void start()}
    >
      Chuyển cho…
    </Button>
  );

  return (
    <Flex vertical gap="small">
      {turn && <Typography.Text>{turn}</Typography.Text>}
      {/* The reason sits in the tooltip only: a hand-over is not deadline
          work, and the inbox repeats this control on every card. */}
      {!open &&
        (reason !== null ? (
          <Tooltip title={reason}>
            <span className="inline-flex self-start">{trigger}</span>
          </Tooltip>
        ) : (
          <div>{trigger}</div>
        ))}
      {open && (
        <Flex wrap gap="small" align="center">
          <label htmlFor={selectId}>
            <Typography.Text strong>Chuyển cho</Typography.Text>
          </label>
          <Select<string>
            id={selectId}
            className="min-w-56"
            placeholder="Chọn người có quyền quyết"
            loading={candidates === null && error === null}
            value={chosen ?? undefined}
            onChange={setChosen}
            options={(candidates ?? []).map((c) => ({
              value: c.user_id,
              label: c.name,
            }))}
            notFoundContent="Không có ai khác có quyền quyết yêu cầu này."
            showSearch
            optionFilterProp="label"
          />
          <Button
            type="primary"
            loading={busy}
            disabled={!chosen || !online}
            onClick={() => void hand()}
          >
            Chuyển
          </Button>
          <Button onClick={() => setOpen(false)} disabled={busy}>
            Thôi
          </Button>
        </Flex>
      )}
      {error !== null && <Alert type="error" showIcon title={error} />}
    </Flex>
  );
}
