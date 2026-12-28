"use client";

import { useCallback, useEffect, useState } from "react";
import { Card, Flex, Skeleton, Typography } from "antd";
import type { ApprovalNotice } from "@dw/contracts";
import { formatDateTime } from "../lib/dates";
import { apiClient } from "../lib/session";
import { LoadError } from "./load-error";

const STAGE: Record<ApprovalNotice["stage"], string> = {
  remind: "Đã nhắc",
  escalate: "Đã báo lên",
};

type Load =
  | { kind: "loading" }
  | { kind: "error"; error: unknown }
  | { kind: "ready"; notices: ApprovalNotice[] };

/** One line per stage and moment: who was told together reads together. */
function grouped(notices: ApprovalNotice[]) {
  const lines: {
    key: string;
    stage: ApprovalNotice["stage"];
    at: string;
    names: string[];
  }[] = [];
  for (const notice of notices) {
    const last = lines.at(-1);
    if (last && last.stage === notice.stage && last.at === notice.told_at)
      last.names.push(notice.recipient_name);
    else
      lines.push({
        key: `${notice.stage}:${notice.told_at}`,
        stage: notice.stage,
        at: notice.told_at,
        names: [notice.recipient_name],
      });
  }
  return lines;
}

/**
 * Who the reminders lane told of this approval, and when: reminded as people who may decide it, or told as the ones above
 * them. The server lists them oldest first, by name.
 */
export function ApprovalNotices({ approvalId }: { approvalId: string }) {
  const [state, setState] = useState<Load>({ kind: "loading" });

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const notices = await apiClient().listApprovalNotices(approvalId);
      setState({ kind: "ready", notices });
    } catch (error) {
      setState({ kind: "error", error });
    }
  }, [approvalId]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <Card size="small" title="Đã nhắc ai">
      {state.kind === "loading" ? (
        <Skeleton active paragraph={{ rows: 1 }} title={false} />
      ) : state.kind === "error" ? (
        <LoadError compact error={state.error} onRetry={() => void load()} />
      ) : state.notices.length === 0 ? (
        <Typography.Text>Chưa nhắc ai.</Typography.Text>
      ) : (
        <Flex vertical gap={4}>
          {grouped(state.notices).map((line) => (
            <Typography.Text key={line.key}>
              {STAGE[line.stage]}: {line.names.join(", ")} lúc{" "}
              {formatDateTime(line.at)}.
            </Typography.Text>
          ))}
        </Flex>
      )}
    </Card>
  );
}
