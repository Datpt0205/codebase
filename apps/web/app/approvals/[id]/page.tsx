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
import type { Approval } from "@dw/contracts";
import {
  ToolApprovalPayload,
  approvalTitle,
} from "../../../components/tool-approval";
import { APPROVAL_STATUS } from "../../../lib/approvals/status";
import { useAuth } from "../../../lib/auth/auth-context";
import { formatDateTime } from "../../../lib/dates";
import { errorMessage } from "../../../lib/error-message";
import { apiClient } from "../../../lib/session";

const BREADCRUMB = [{ title: <Link href="/approvals">Duyệt</Link> }];

function Header({ approval }: { approval?: Approval }) {
  const title = approval
    ? approvalTitle(approval.approval_type)
    : "Yêu cầu duyệt";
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
 * One approval, the page a notification links to
 * (`/approvals/<id>?workspace=<id>`): what is being approved, and the way to
 * the inbox where it is decided.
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
          title="Yêu cầu không thuộc workspace nào của bạn."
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
                  key: "type",
                  label: "Loại",
                  children: (
                    <Typography.Text code className="break-all">
                      {approval.approval_type}
                    </Typography.Text>
                  ),
                },
                {
                  key: "created",
                  label: "Tạo lúc",
                  children: formatDateTime(approval.created_at),
                },
              ]}
            />
            <ToolApprovalPayload payload={approval.payload} />
          </Flex>
        </Card>
        <Typography.Text>
          Quyết trên web: <Link href="/approvals">mở trang Duyệt</Link>.
        </Typography.Text>
      </Flex>
    </div>
  );
}
