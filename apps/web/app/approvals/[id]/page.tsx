"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import {
  Alert,
  Breadcrumb,
  Button,
  Card,
  Descriptions,
  Flex,
  Skeleton,
  Tag,
  Typography,
} from "antd";
import { ExportOutlined } from "@ant-design/icons";
import type { Approval } from "@dw/contracts";
import { ToolApprovalPayload } from "../../../components/tool-approval";
import { ApprovalDecision } from "../../../components/approval-decision";
import {
  approvalHeadline,
  approvalInbox,
} from "../../../lib/approvals/registry";
import { ApprovalHostDetail } from "../../../components/approval-host-detail";
import { ApprovalNotices } from "../../../components/approval-notices";
import { ApprovalHandover } from "../../../components/approval-handover";
import { APPROVAL_STATUS } from "../../../lib/approvals/status";
import { useAuth } from "../../../lib/auth/auth-context";
import { formatDateTime } from "../../../lib/dates";
import { errorMessage } from "../../../lib/error-message";
import { apiClient } from "../../../lib/session";

const BREADCRUMB = [{ title: <Link href="/approvals">Duyệt</Link> }];

function Header({ approval }: { approval?: Approval }) {
  const title = approval ? approvalHeadline(approval) : "Yêu cầu duyệt";
  return (
    <Flex vertical gap="small" className="mb-4">
      <Breadcrumb items={approval ? [...BREADCRUMB, { title }] : BREADCRUMB} />
      <Flex wrap gap="small" align="center">
        <Typography.Title level={3} className="!mb-0">
          {title}
        </Typography.Title>
        {approval && (
          <Tag color={APPROVAL_STATUS[approval.status].color}>
            {APPROVAL_STATUS[approval.status].label}
          </Tag>
        )}
      </Flex>
    </Flex>
  );
}

type Load =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; approval: Approval };

/**
 * One approval, the page a notification and its push link to
 * (`/approvals/<id>?workspace=<id>`): what is being approved, whose turn it is
 * and who was told, and the decision itself (the approved prototype,
 * 2026-12-08: decided on the page a notification opens), then the next
 * request waiting.
 */
export default function ApprovalPage() {
  // `useSearchParams` needs a Suspense boundary above the component calling it.
  return (
    <Suspense fallback={<Skeleton active paragraph={{ rows: 6 }} />}>
      <ApprovalDetail />
    </Suspense>
  );
}

function ApprovalDetail() {
  const { id } = useParams<{ id: string }>();
  const wanted = useSearchParams().get("workspace");
  const { active, memberships, selectWorkspace } = useAuth();
  const member =
    wanted == null || memberships.some((m) => m.workspaceId === wanted);
  const switching = wanted != null && member && active?.workspaceId !== wanted;

  // The link names the approval's workspace; the API answers only within the
  // active one, so switch to it when the viewer belongs to it.
  useEffect(() => {
    if (switching && wanted) selectWorkspace(wanted);
  }, [switching, wanted, selectWorkspace]);

  const [state, setState] = useState<Load>({ kind: "loading" });
  // Decided on this page: say so and offer the next request waiting.
  const [decided, setDecided] = useState(false);
  const workspaceId = active?.workspaceId ?? null;

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const approval = await apiClient().getApproval(id);
      setState({ kind: "ready", approval });
    } catch (error) {
      setState({ kind: "error", message: errorMessage(error) });
    }
  }, [id]);

  useEffect(() => {
    if (switching || !member || workspaceId == null) return;
    void load();
  }, [load, switching, member, workspaceId]);

  if (!member) {
    return (
      <div className="mx-auto max-w-3xl">
        <Header />
        <Alert
          type="error"
          showIcon
          title="Yêu cầu không thuộc không gian làm việc nào của bạn."
        />
      </div>
    );
  }

  if (state.kind !== "ready") {
    return (
      <div className="mx-auto max-w-3xl">
        <Header />
        {state.kind === "loading" ? (
          <Skeleton active paragraph={{ rows: 6 }} />
        ) : (
          <Alert
            type="error"
            showIcon
            title={state.message}
            action={
              <Button size="small" onClick={() => void load()}>
                Thử lại
              </Button>
            }
          />
        )}
      </div>
    );
  }

  const { approval } = state;
  return (
    <div className="mx-auto max-w-3xl">
      <Header approval={approval} />
      <Flex vertical gap="middle">
        <Card size="small" title="Đang duyệt gì">
          <Flex vertical gap="small">
            <Typography.Text>{approval.reason}</Typography.Text>
            <Descriptions
              size="small"
              column={1}
              items={[
                {
                  key: "created",
                  label: approval.requested_by_me ? "Bạn gửi lúc" : "Gửi lúc",
                  children: formatDateTime(approval.created_at),
                },
                ...(approval.decided_at
                  ? [
                      {
                        key: "decided",
                        label: "Quyết lúc",
                        children: formatDateTime(approval.decided_at),
                      },
                    ]
                  : []),
              ]}
            />
            <ToolApprovalPayload payload={approval.payload} />
            <ApprovalHostDetail approval={approval} />
          </Flex>
        </Card>
        {approval.status === "pending" && (
          <Card size="small" title="Đến lượt ai">
            <ApprovalHandover
              approval={approval}
              onHanded={(handed) =>
                setState({ kind: "ready", approval: handed })
              }
            />
          </Card>
        )}
        {approval.status === "pending" ? (
          <Card size="small" title="Quyết định">
            <DecideHere
              approval={approval}
              onDecided={() => {
                setDecided(true);
                void load();
              }}
            />
          </Card>
        ) : decided ? (
          <NextRequest after={approval.id} />
        ) : null}
        <ApprovalNotices approvalId={approval.id} />
      </Flex>
    </div>
  );
}

/**
 * Where this approval is decided: its context's own page when it has one
 * (a case's version-checked decision), else here, with the same controls,
 * locks and reasons as on the "Duyệt" list.
 */
function DecideHere({
  approval,
  onDecided,
}: {
  approval: Approval;
  onDecided: () => void;
}) {
  const inbox = approvalInbox(approval);
  if (inbox?.kind === "link")
    return (
      <Button
        type="primary"
        href={inbox.href}
        icon={<ExportOutlined aria-hidden />}
      >
        {inbox.label}
      </Button>
    );
  if (inbox?.kind === "misconfigured")
    return (
      <Typography.Text>Yêu cầu này được quyết ở nơi khác.</Typography.Text>
    );
  return <ApprovalDecision approval={approval} onDecided={onDecided} />;
}

/** After a decision here: it is recorded, and the next request waiting. */
function NextRequest({ after }: { after: string }) {
  const [next, setNext] = useState<Approval | null | undefined>(undefined);
  useEffect(() => {
    let live = true;
    apiClient()
      .listApprovals({ cursor: null })
      .then((page) => {
        if (!live) return;
        setNext(
          page.items.find((a) => a.status === "pending" && a.id !== after) ??
            null,
        );
      })
      .catch(() => live && setNext(null));
    return () => {
      live = false;
    };
  }, [after]);
  return (
    <Alert
      type="success"
      showIcon
      role="status"
      title="Đã ghi quyết định."
      action={
        next ? (
          <Link href={`/approvals/${next.id}`}>Mở yêu cầu kế tiếp</Link>
        ) : next === null ? (
          <Link href="/approvals">Về trang Duyệt</Link>
        ) : null
      }
    />
  );
}
