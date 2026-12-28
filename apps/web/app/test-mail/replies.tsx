"use client";

import { Button, Flex, Select } from "antd";
import { ReloadOutlined } from "@ant-design/icons";
import type { SandboxMail } from "@dw/contracts";
import { formatDateTime } from "../../lib/dates";

/** The held mails a tester may answer, read once and on demand. */
export type Replies = {
  mails: SandboxMail[] | null;
  loading: boolean;
  failure: string | null;
  reload: () => void;
};

/** What a reply to a held mail fills in. */
export type Reply = {
  from_address: string;
  to: string;
  subject: string;
  in_reply_to: string;
};

/**
 * Who answers whom (replying was the hard part). A mail a
 * DW user sent is answered by the customer it went to, back to that user;
 * a customer's mail is followed up by the same customer, to the user it
 * reached (a reminder, a change of mind, a second mail in the thread).
 * None where the mail names no customer or no DW user.
 */
export function replyTo(
  mail: SandboxMail,
  members: readonly string[],
): Reply | null {
  const ours = new Set(members.map((m) => m.toLowerCase()));
  const sender = mail.sender.toLowerCase();
  const to = mail.to.map((a) => a.toLowerCase());
  const [customer, member] = ours.has(sender)
    ? [to.find((a) => !ours.has(a)), sender]
    : [sender, to.find((a) => ours.has(a))];
  if (!customer || !member) return null;
  const subject = /^re:/i.test(mail.subject.trim())
    ? mail.subject
    : `Re: ${mail.subject}`;
  return {
    from_address: customer,
    to: member,
    subject,
    in_reply_to: mail.message_id,
  };
}

/** The held mails to pick one to answer: searchable by subject and address. */
export function ReplyPicker({
  label,
  replies,
  loading,
  value,
  onChange,
  onReload,
}: {
  label: string;
  replies: SandboxMail[] | null;
  loading: boolean;
  value?: string;
  onChange: (mail: SandboxMail | null) => void;
  onReload: () => void;
}) {
  return (
    <Flex gap={8} wrap>
      <Select
        aria-label={label}
        className="min-w-72 flex-1"
        showSearch
        allowClear
        loading={loading}
        optionFilterProp="label"
        placeholder={
          replies != null && !replies.length
            ? "Chưa có thư nào trong hộp thư thử"
            : "Chọn thư cần trả lời (gõ tiêu đề hoặc email để tìm)"
        }
        value={value}
        onChange={(id?: string) =>
          onChange(replies?.find((m) => m.message_id === id) ?? null)
        }
        options={(replies ?? []).map((m) => ({
          value: m.message_id,
          label: `${m.subject || "(không tiêu đề)"} · ${m.sender} → ${m.to.join(", ")} · ${formatDateTime(m.sent_at)}`,
        }))}
      />
      <Button
        icon={<ReloadOutlined aria-hidden />}
        loading={loading}
        onClick={onReload}
      >
        Tải lại danh sách thư
      </Button>
    </Flex>
  );
}
