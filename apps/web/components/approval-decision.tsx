"use client";

import { useState, type ReactNode } from "react";
import { Alert, Button, Flex, Input, Tooltip, Typography } from "antd";
import { CheckOutlined, CloseOutlined } from "@ant-design/icons";
import type { Approval } from "@dw/contracts";
import { OFFLINE_REASON, useOnline } from "@dw/ui";
import { approvalClient } from "../lib/approvals/registry";
import { useAuth } from "../lib/auth/auth-context";
import { errorMessage } from "../lib/error-message";
import { useIdempotencyKeys } from "../lib/idempotency";
import { scopeLabel } from "../lib/nav/scopes";
import { useIsPhone } from "../lib/use-is-phone";

/**
 * Why the viewer may decide neither way, when the server says it refuses a
 * maker of this approval (`refused_as_maker`, separation of duties).
 */
function makerReason(approval: Approval): string | null {
  if (!approval.refused_as_maker) return null;
  return approval.requested_by_me
    ? "Bạn đã tạo yêu cầu này nên không tự quyết được (tách nhiệm)."
    : "Bạn đã làm phần việc cần quyết nên không tự quyết được (tách nhiệm).";
}

/**
 * The platform's decision on one approval decided where it is shown: the
 * comment, "Duyệt" and "Từ chối", each locked with its reason in words, and
 * the server's refusal under them. One owner for `/approvals` and every page
 * that decides an approval in place (its own "Việc cần làm"),
 * so the locks, the Idempotency-Key and the client a type is decided through
 * are the same wherever a person decides.
 *
 * Every lock is the server's answer, never the session's: `can_decide` (the
 * scope stamped on the approval, ADR 0004)
 * and `refused_as_maker`. The server refuses whatever is not locked here.
 * A page may bind the decision to the case version the person was shown
 * (`subjectVersion`).
 */
export function ApprovalDecision({
  approval,
  subjectVersion,
  what,
  end = false,
  onDecided,
}: {
  approval: Approval;
  /** The subject's version the person was shown; a moved subject is refused. */
  subjectVersion?: number;
  /** What is decided, carried in the buttons' accessible names. */
  what?: string;
  /** The buttons at the bottom right, approve last, as a case page's cards. */
  end?: boolean;
  onDecided: () => void;
}) {
  // On a phone (below `md`) both decisions are large touch targets
  // (ui-quality.md section 12).
  const phone = useIsPhone();
  const { hasScope } = useAuth();
  const keys = useIdempotencyKeys();
  // The shell draws the offline banner; a decision waits for the network.
  const online = useOnline();
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!hasScope("approvals.decide"))
    return (
      <Typography.Text type="secondary">
        Vai của bạn không có quyền quyết yêu cầu, nên bạn chỉ xem được.
      </Typography.Text>
    );

  const lacking = approval.can_decide ? null : approval.required_scope;
  const scopeReason =
    lacking === null
      ? null
      : `Chỉ người có quyền "${scopeLabel(lacking)}" được quyết yêu cầu này`;
  const maker = makerReason(approval);
  // Withdrawing your own request is not deciding it: the server lets the
  // requester reject without the stamped scope, so the page does too, except
  // where the type's separation of duties refuses its makers both decisions.
  const approveLocked = lacking !== null || maker !== null || !online;
  const rejectLocked =
    (lacking !== null && !approval.requested_by_me) ||
    maker !== null ||
    !online;
  const lockReason = online ? (maker ?? scopeReason) : OFFLINE_REASON;
  // A strict approval type refuses a blank comment server-side; say so here.
  const missingComment = approval.requires_comment && !comment.trim();
  // A disabled button takes no pointer events, so the tooltip hangs on a
  // wrapper; the same sentence also sits beside the buttons as text. The
  // wrapper stays when the lock lifts, so typing the comment does not
  // remount the button under the person's pointer or focus.
  const withLock = (locked: boolean, button: ReactNode) => (
    <Tooltip
      title={
        locked
          ? lockReason
          : missingComment
            ? "Ghi nhận xét trước khi quyết định."
            : null
      }
    >
      <span className="inline-flex">{button}</span>
    </Tooltip>
  );

  // The decision resumes a checkpointed run, and graphs are registered per
  // process, so the client is picked from the approval's own type, never
  // assumed to be the platform API.
  async function decide(approve: boolean) {
    setBusy(true);
    const decision =
      subjectVersion === undefined
        ? { approve, comment }
        : { approve, comment, subject_version: subjectVersion };
    try {
      // A retry of this decision reuses its key, so a decision that reached
      // the server before the answer was lost is not sent as a second one.
      await approvalClient(approval.approval_type).decideApproval(
        approval.id,
        decision,
        keys.keyFor(approval.id, decision),
      );
      keys.settle(approval.id);
      setComment("");
      setError(null);
      onDecided();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const id = `comment-${approval.id}`;
  const approve = withLock(
    approveLocked,
    <Button
      type="primary"
      aria-label={what ? `Duyệt ${what}` : undefined}
      size={phone ? "large" : undefined}
      icon={<CheckOutlined aria-hidden />}
      onClick={() => void decide(true)}
      loading={busy}
      disabled={approveLocked || missingComment}
    >
      Duyệt
    </Button>,
  );
  const reject = withLock(
    rejectLocked,
    <Button
      danger
      aria-label={what ? `Từ chối ${what}` : undefined}
      size={phone ? "large" : undefined}
      icon={<CloseOutlined aria-hidden />}
      onClick={() => void decide(false)}
      disabled={rejectLocked || busy || missingComment}
    >
      Từ chối
    </Button>,
  );

  return (
    <Flex vertical gap="small">
      <label htmlFor={id}>
        <Typography.Text strong>
          {approval.requires_comment
            ? "Nhận xét (bắt buộc)"
            : "Nhận xét (không bắt buộc)"}
        </Typography.Text>
      </label>
      <Input.TextArea
        id={id}
        rows={2}
        value={comment}
        onChange={(event) => setComment(event.target.value)}
        placeholder="Lý do của quyết định"
      />
      <Flex wrap gap="small" align="center" justify={end ? "end" : undefined}>
        {end ? reject : approve}
        {end ? approve : reject}
        {(maker ?? scopeReason) !== null && (
          <Typography.Text type="secondary">
            {maker ?? scopeReason}
            {maker === null &&
              approval.requested_by_me &&
              ". Bạn vẫn rút được yêu cầu của mình."}
          </Typography.Text>
        )}
      </Flex>
      {error !== null && <Alert type="error" showIcon title={error} />}
    </Flex>
  );
}
