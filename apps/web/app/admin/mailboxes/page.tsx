"use client";

import { useCallback, useEffect, useState } from "react";
import { Card, Flex, Table, Tag, Typography } from "antd";
import { MailOutlined } from "@ant-design/icons";
import type { Mailbox, MailboxSend } from "@dw/contracts";
import { PageHeader, RegionState, StatusTag, type StatusTone } from "@dw/ui";
import { apiClient } from "../../../lib/session";
import { useAuth } from "../../../lib/auth/auth-context";
import { formatDateTime, TIME_ZONE_LABEL } from "../../../lib/dates";
import { workSource } from "../../../lib/my-work/registry";
import { LoadError } from "../../../components/load-error";

/** The scope the API reads the page under: who is told of a quiet folder. */
const ADMIN_SCOPE = "platform.members.write";

/** Why the mailbox's flow did not send a mail, by the server's code. */
const FAILED: Record<NonNullable<MailboxSend["last_failed"]>, string> = {
  not_connected: "chưa nối thư mục gửi",
  write_failed: "không ghi được thư vào thư mục gửi",
  flow_failed: "luồng gửi thư báo lỗi",
  no_receipt: "không có xác nhận đã gửi",
  withdrawn: "luồng gửi không lấy thư, đã rút lại",
};

const at = (value: string) => formatDateTime(value, { zoneLabel: false });

/** The inbound folder as the watch lane last saw it. */
function inbound(row: Mailbox): {
  label: string;
  tone: StatusTone;
  detail: string | null;
} {
  if (row.watched_since === null) {
    // The lane has not looked at this folder yet: unknown, not empty.
    return { label: "Chưa theo dõi", tone: "unk", detail: null };
  }
  const last = row.last_mail_at
    ? `Thư cuối ${at(row.last_mail_at)}`
    : `Chưa có thư nào từ ${at(row.watched_since)}`;
  if (row.quiet_since !== null) {
    return { label: "Không có thư mới", tone: "warn", detail: last };
  }
  return row.last_mail_at
    ? { label: "Đang nhận thư", tone: "ok", detail: last }
    : { label: "Chưa có thư", tone: "gray", detail: last };
}

/** The outbound folder: unknown where the worker has no outbox share. */
const OUTBOX: Record<
  "true" | "false" | "null",
  { label: string; tone: StatusTone }
> = {
  true: { label: "Đã nối", tone: "ok" },
  false: { label: "Chưa nối", tone: "warn" },
  null: { label: "Chưa rõ", tone: "unk" },
};

/**
 * Each mailbox a DW reads: whether mail still arrives in
 * the person's folder, whether their outbound folder is connected, and each
 * DW's last sent and failed mail. Addresses and times only: no subject,
 * sender or body of any mail reaches this page.
 */
export default function MailboxesPage() {
  const { hasScope } = useAuth();
  if (!hasScope(ADMIN_SCOPE)) {
    return (
      <RegionState
        kind="forbidden"
        description="Cần quyền quản trị thành viên để xem trang này."
      />
    );
  }
  return <Mailboxes />;
}

function Mailboxes() {
  const [rows, setRows] = useState<Mailbox[] | null>(null);
  const [error, setError] = useState<unknown>(null);

  const load = useCallback(() => {
    setError(null);
    apiClient()
      .listAdminMailboxes()
      .then(setRows)
      .catch((e: unknown) => setError(e));
  }, []);
  useEffect(load, [load]);

  const quiet = rows?.filter((row) => row.quiet_since !== null).length ?? 0;

  return (
    <div className="mx-auto max-w-6xl">
      <PageHeader
        icon={<MailOutlined />}
        title="Hộp thư"
        subtitle={
          rows
            ? `${rows.length} hộp thư · ${quiet} không có thư mới`
            : undefined
        }
        help="Mỗi người có một luồng Power Automate chép thư đến vào thư mục của họ và gửi thư từ thư mục gửi. DW kiểm tra mỗi 15 phút: thư mục không có thư mới quá số giờ làm việc của công ty thì người quản trị thành viên được báo. Trang này chỉ hiện địa chỉ hộp thư và thời gian, không hiện nội dung thư."
      />
      <Card>
        {error ? (
          <LoadError error={error} onRetry={load} compact />
        ) : (
          <Table<Mailbox>
            rowKey="user_id"
            dataSource={rows ?? []}
            loading={rows === null}
            pagination={false}
            scroll={{ x: "max-content" }}
            locale={{
              emptyText:
                "Chưa có DW nào đọc thư từ hộp thư của thành viên trong không gian làm việc này.",
            }}
            columns={[
              {
                title: "Người",
                key: "person",
                render: (_, row) => (
                  <Flex vertical gap={2}>
                    <span>{row.display_name}</span>
                    <Typography.Text>{row.mailbox}</Typography.Text>
                  </Flex>
                ),
              },
              {
                title: "DW đọc",
                key: "read_by",
                render: (_, row) => (
                  <Flex wrap gap={4}>
                    {row.read_by.map((key) => (
                      <Tag key={key}>{workSource(key).label}</Tag>
                    ))}
                  </Flex>
                ),
              },
              {
                title: `Thư đến (${TIME_ZONE_LABEL})`,
                key: "inbound",
                render: (_, row) => {
                  const state = inbound(row);
                  return (
                    <Flex vertical gap={2} align="start">
                      <StatusTag tone={state.tone}>{state.label}</StatusTag>
                      {state.detail && <span>{state.detail}</span>}
                    </Flex>
                  );
                },
              },
              {
                title: "Thư mục gửi",
                key: "outbox",
                render: (_, row) => {
                  const state =
                    OUTBOX[
                      String(row.outbox_connected) as "true" | "false" | "null"
                    ];
                  return <StatusTag tone={state.tone}>{state.label}</StatusTag>;
                },
              },
              {
                title: `Thư đã gửi (${TIME_ZONE_LABEL})`,
                key: "sends",
                render: (_, row) =>
                  row.sends.length === 0 ? (
                    "Chưa gửi thư nào"
                  ) : (
                    <Flex vertical gap={4}>
                      {row.sends.map((send) => (
                        <Sent key={send.context} send={send} />
                      ))}
                    </Flex>
                  ),
              },
            ]}
          />
        )}
      </Card>
    </div>
  );
}

function Sent({ send }: { send: MailboxSend }) {
  return (
    <Flex vertical gap={2}>
      <Typography.Text strong>{workSource(send.context).label}</Typography.Text>
      {send.last_sent_at && <span>Gửi được {at(send.last_sent_at)}</span>}
      {send.last_failed_at && send.last_failed && (
        <span>
          Không gửi được {at(send.last_failed_at)}: {FAILED[send.last_failed]}
        </span>
      )}
    </Flex>
  );
}
