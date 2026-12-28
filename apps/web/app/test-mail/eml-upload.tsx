"use client";

import { useState } from "react";
import {
  App,
  Button,
  Card,
  Checkbox,
  Flex,
  List,
  Select,
  Tooltip,
  Typography,
  Upload,
} from "antd";
import { DeleteOutlined, InboxOutlined } from "@ant-design/icons";
import type { MailSandbox, SandboxMail } from "@dw/contracts";
import { InfoTip } from "@dw/ui";
import { errorMessage } from "../../lib/error-message";
import { apiClient } from "../../lib/session";
import { ReplyPicker, replyTo, type Replies } from "./replies";

/** "invalid" is refused here and cannot be sent; "failed" was refused by
 * the server and is sent again once the BA changes what it said. */
type Row = {
  uid: string;
  file: File;
  to?: string;
  /** "Gửi lại như thư mới": a new Message-ID, its thread kept. */
  asNew: boolean;
  /** The held mail it answers, if any. */
  inReplyTo?: string;
  state: "ready" | "sending" | "sent" | "failed" | "invalid";
  reason?: string;
};

const MB = 1024 * 1024;

/**
 * "Tải thư .eml" (the BA's request): a real mail saved as
 * `.eml` goes into the sandbox as it was written, its sender, subject, date,
 * thread and files kept, to the DW mailbox picked for it. One request per
 * file, so each says on its own row whether it went in, or why not.
 */
export function EmlUpload({
  sandbox,
  replies,
}: {
  sandbox: MailSandbox;
  replies: Replies;
}) {
  const { message } = App.useApp();
  const [rows, setRows] = useState<Row[]>([]);
  const [sending, setSending] = useState(false);
  const onlyOne =
    sandbox.recipients.length === 1 ? sandbox.recipients[0]?.email : undefined;

  const patch = (uid: string, change: Partial<Row>) =>
    setRows((all) => all.map((r) => (r.uid === uid ? { ...r, ...change } : r)));

  const add = (file: File & { uid: string }, picked: File[]) => {
    const position = rows.length + picked.indexOf(file);
    if (position >= sandbox.max_files) {
      if (position === sandbox.max_files)
        message.warning(`Tối đa ${sandbox.max_files} thư mỗi lần gửi.`);
      return;
    }
    const reason = !file.name.toLowerCase().endsWith(".eml")
      ? "Chỉ nhận tệp .eml."
      : file.size > sandbox.max_bytes
        ? `Tệp lớn hơn ${Math.round(sandbox.max_bytes / MB)} MB.`
        : undefined;
    setRows((all) => [
      ...all,
      {
        uid: file.uid,
        file,
        to: all.at(-1)?.to ?? onlyOne,
        asNew: false,
        state: reason ? "invalid" : "ready",
        reason,
      },
    ]);
  };

  const sendAll = async () => {
    setSending(true);
    let sent = 0;
    for (const row of rows) {
      if (row.state !== "ready" && row.state !== "failed") continue;
      if (!row.to) {
        patch(row.uid, {
          state: "failed",
          reason: "Chọn người nhận cho thư này.",
        });
        continue;
      }
      patch(row.uid, { state: "sending", reason: undefined });
      try {
        await apiClient().sendTestEml(
          row.to,
          row.file,
          row.asNew,
          row.inReplyTo,
        );
        patch(row.uid, { state: "sent" });
        sent += 1;
      } catch (failed) {
        patch(row.uid, { state: "failed", reason: errorMessage(failed) });
      }
    }
    setSending(false);
    if (sent) replies.reload();
    if (sent)
      message.success(
        `Đã gửi ${sent} thư. Khoảng 1 phút sau thư hiện trong Hộp thư của người nhận.`,
      );
  };

  const waiting = rows.some((r) => r.state === "ready" || r.state === "failed");

  return (
    <Card>
      <Upload.Dragger
        multiple
        accept=".eml,message/rfc822"
        showUploadList={false}
        beforeUpload={(file, picked) => {
          add(file, picked);
          return Upload.LIST_IGNORE;
        }}
      >
        <p className="ant-upload-drag-icon">
          <InboxOutlined aria-hidden />
        </p>
        <p className="ant-upload-text">Thả tệp .eml vào đây hoặc bấm để chọn</p>
        <p className="ant-upload-hint">
          Thư khách đã lưu thành tệp .eml, tối đa {sandbox.max_files} thư, mỗi
          thư {Math.round(sandbox.max_bytes / MB)} MB. Thư giữ nguyên người gửi,
          tiêu đề, ngày, chuỗi thư và tệp đính kèm; chỉ đổi người nhận.
        </p>
      </Upload.Dragger>

      {rows.length ? (
        <List
          className="mt-4"
          dataSource={rows}
          rowKey="uid"
          renderItem={(row) => (
            <List.Item
              actions={[
                <Button
                  key="remove"
                  type="text"
                  icon={<DeleteOutlined aria-hidden />}
                  aria-label={`Bỏ ${row.file.name}`}
                  disabled={row.state === "sending"}
                  onClick={() =>
                    setRows((all) => all.filter((r) => r.uid !== row.uid))
                  }
                />,
              ]}
            >
              <Flex vertical gap={4} className="w-full">
                <Typography.Text strong>
                  {row.file.name}{" "}
                  <Typography.Text type="secondary">
                    ({Math.max(1, Math.round(row.file.size / 1024))} KB)
                  </Typography.Text>
                </Typography.Text>
                {row.state === "invalid" ? null : (
                  <Select
                    aria-label={`Người nhận thư ${row.file.name}`}
                    showSearch
                    optionFilterProp="label"
                    placeholder="Chọn người dùng DW nhận thư"
                    value={row.to}
                    disabled={row.state === "sending" || row.state === "sent"}
                    onChange={(to: string) =>
                      patch(row.uid, {
                        to,
                        state: "ready",
                        reason: undefined,
                      })
                    }
                    options={sandbox.recipients.map((r) => ({
                      value: r.email,
                      label: `${r.display_name} (${r.email})`,
                    }))}
                  />
                )}
                {row.state === "invalid" ? null : (
                  <ReplyPicker
                    label={`Thư cần trả lời cho ${row.file.name}`}
                    replies={replies.mails}
                    loading={replies.loading}
                    value={row.inReplyTo}
                    onReload={replies.reload}
                    onChange={(mail: SandboxMail | null) => {
                      // The DW user the answered mail involves receives it,
                      // unless one is already picked.
                      const reply = mail
                        ? replyTo(
                            mail,
                            sandbox.recipients.map((r) => r.email),
                          )
                        : null;
                      patch(row.uid, {
                        inReplyTo: mail?.message_id,
                        to: row.to ?? reply?.to,
                        state: "ready",
                        reason: undefined,
                      });
                    }}
                  />
                )}
                {row.state === "invalid" ? null : (
                  <Flex align="center" gap={4}>
                    <Checkbox
                      checked={row.asNew}
                      disabled={row.state === "sending" || row.state === "sent"}
                      onChange={(e) =>
                        patch(row.uid, {
                          asNew: e.target.checked,
                          state: "ready",
                          reason: undefined,
                        })
                      }
                    >
                      Gửi lại như thư mới
                    </Checkbox>
                    <InfoTip label="Gửi lại như thư mới là gì">
                      Thư được đặt mã thư mới nên DW xử lý như một thư mới, vẫn
                      nằm trong chuỗi thư cũ. Dùng khi gửi lại cùng một tệp .eml
                      đã gửi trước đó.
                    </InfoTip>
                  </Flex>
                )}
                <div role="status">
                  {row.state === "sent" ? (
                    <Typography.Text type="success">Đã gửi</Typography.Text>
                  ) : row.reason ? (
                    <Typography.Text type="danger">
                      {row.reason}
                    </Typography.Text>
                  ) : null}
                </div>
              </Flex>
            </List.Item>
          )}
        />
      ) : null}

      <Tooltip
        title={waiting ? undefined : "Chọn ít nhất một tệp .eml để gửi."}
      >
        <Button
          className="mt-4"
          type="primary"
          loading={sending}
          disabled={!waiting}
          onClick={() => void sendAll()}
        >
          Gửi các thư
        </Button>
      </Tooltip>
    </Card>
  );
}
