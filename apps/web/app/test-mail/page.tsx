"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  App,
  Button,
  Card,
  Form,
  Input,
  Result,
  Select,
  Tabs,
  Typography,
  Upload,
} from "antd";
import type { UploadFile } from "antd";
import { MailOutlined, PaperClipOutlined } from "@ant-design/icons";
import type { MailSandbox, SandboxMail } from "@dw/contracts";
import { PageHeader, RegionState } from "@dw/ui";
import { LoadError } from "../../components/load-error";
import { errorMessage } from "../../lib/error-message";
import { apiClient } from "../../lib/session";
import { EmlUpload } from "./eml-upload";
import { ReplyPicker, replyTo, type Replies } from "./replies";

type Values = {
  from_address: string;
  from_name?: string;
  to: string;
  in_reply_to?: string;
  subject: string;
  body?: string;
};

/**
 * "Gửi thư thử": a tester plays a customer and writes to a
 * DW user's mailbox through the team's mail sandbox, from the browser, with
 * no mail client. Only on the team's dev and staging stacks: where the API
 * says there is no sandbox (the site), the page says so and offers nothing.
 * The mail reaches DW as the site's flow 1 brings one; nothing leaves the
 * machine.
 */
export default function TestMailPage() {
  const [sandbox, setSandbox] = useState<MailSandbox | null>(null);
  const [error, setError] = useState<unknown>(null);
  const load = () => {
    setError(null);
    apiClient()
      .mailSandbox()
      .then(setSandbox)
      .catch((failure: unknown) => setError(failure));
  };
  useEffect(load, []);
  const replies = useReplies(sandbox?.enabled === true);

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader
        icon={<MailOutlined />}
        title="Gửi thư thử"
        subtitle="Đóng vai khách, gửi thư vào hộp thư của một người dùng DW trên máy thử."
        help="Thư chỉ đi trong máy thử (Mailpit), không ra Internet. Khoảng 1 phút sau, thư hiện trong Hộp thư của người nhận và DW xử lý như thư thật. Nhà máy không có trang này: ở đó thư đi qua luồng Power Automate."
      />
      {error != null ? (
        <LoadError error={error} onRetry={load} />
      ) : sandbox == null ? (
        <RegionState kind="loading" />
      ) : !sandbox.enabled ? (
        <Result
          status="404"
          title="Máy này không có hộp thư thử"
          subTitle="Trang này chỉ có trên máy thử của đội."
        />
      ) : (
        <Tabs
          items={[
            {
              key: "write",
              label: "Viết thư",
              children: <TestMailForm sandbox={sandbox} replies={replies} />,
            },
            {
              key: "eml",
              label: "Tải thư .eml",
              children: <EmlUpload sandbox={sandbox} replies={replies} />,
            },
          ]}
        />
      )}
    </div>
  );
}

function useReplies(enabled: boolean): Replies {
  const [mails, setMails] = useState<SandboxMail[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const reload = useCallback(() => {
    setLoading(true);
    setFailure(null);
    apiClient()
      .mailSandboxReplies()
      .then(setMails)
      .catch((failed: unknown) => setFailure(errorMessage(failed)))
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    if (enabled) reload();
  }, [enabled, reload]);
  return { mails, loading, failure, reload };
}

function TestMailForm({
  sandbox,
  replies,
}: {
  sandbox: MailSandbox;
  replies: Replies;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm<Values>();
  const [files, setFiles] = useState<UploadFile[]>([]);
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const answering = Form.useWatch("in_reply_to", form);

  // Picking a held mail fills the reply: who writes, to whom, the subject
  // and the thread; every field stays editable.
  const pickReply = (mail: SandboxMail | null) => {
    if (!mail) {
      form.setFieldsValue({ in_reply_to: undefined });
      return;
    }
    const reply = replyTo(
      mail,
      sandbox.recipients.map((r) => r.email),
    );
    if (!reply) {
      setFailure(
        "Thư này không có khách hoặc người dùng DW để trả lời: chọn thư khác.",
      );
      return;
    }
    setFailure(null);
    form.setFieldsValue(reply);
  };

  const send = async (values: Values) => {
    setSending(true);
    setFailure(null);
    try {
      await apiClient().sendTestMail({
        from_address: values.from_address.trim(),
        from_name: values.from_name?.trim() ?? "",
        to: values.to,
        subject: values.subject,
        body: values.body ?? "",
        in_reply_to: values.in_reply_to ?? null,
        files: files.flatMap((f) => (f.originFileObj ? [f.originFileObj] : [])),
      });
      const who =
        sandbox.recipients.find((r) => r.email === values.to)?.display_name ??
        values.to;
      message.success(
        `Đã gửi. Khoảng 1 phút sau thư hiện trong Hộp thư của ${who}.`,
      );
      form.resetFields(["subject", "body", "in_reply_to"]);
      setFiles([]);
      replies.reload();
    } catch (failed) {
      setFailure(errorMessage(failed));
    } finally {
      setSending(false);
    }
  };

  return (
    <Card>
      <Form<Values>
        form={form}
        layout="vertical"
        validateTrigger="onBlur"
        scrollToFirstError={{ focus: true }}
        onFinish={(values) => void send(values)}
      >
        <Typography.Title level={5}>
          Trả lời thư có sẵn (không bắt buộc)
        </Typography.Title>
        <Form.Item extra="Chọn một thư trong hộp thư thử: email khách, người nhận, tiêu đề và chuỗi thư được điền sẵn, sửa được. Bỏ trống để viết thư mới.">
          <ReplyPicker
            label="Thư cần trả lời"
            replies={replies.mails}
            loading={replies.loading}
            value={answering}
            onChange={pickReply}
            onReload={replies.reload}
          />
        </Form.Item>
        {replies.failure ? (
          <Alert
            type="warning"
            showIcon
            title={replies.failure}
            className="mb-4"
          />
        ) : null}
        <Form.Item name="in_reply_to" hidden>
          <Input />
        </Form.Item>

        <Typography.Title level={5}>Bạn đóng vai khách</Typography.Title>
        <Form.Item
          name="from_address"
          label="Email của khách"
          extra="Dùng email có trong cột E-mail liên hệ của danh mục khách để DW nhận ra khách. Không dùng email của người dùng DW."
          rules={[
            { required: true, message: "Nhập email của khách" },
            { type: "email", message: "Email chưa đúng dạng" },
          ]}
        >
          <Input placeholder="vd. longdb8@fpt.com" autoComplete="off" />
        </Form.Item>
        <Form.Item name="from_name" label="Tên người gửi (không bắt buộc)">
          <Input placeholder="vd. Anh Long (FPT)" />
        </Form.Item>

        <Typography.Title level={5}>Gửi tới</Typography.Title>
        <Form.Item
          name="to"
          label="Người dùng DW nhận thư"
          rules={[{ required: true, message: "Chọn người nhận" }]}
        >
          <Select
            showSearch
            optionFilterProp="label"
            placeholder="Chọn người phụ trách nhận thư"
            options={sandbox.recipients.map((r) => ({
              value: r.email,
              label: `${r.display_name} (${r.email})`,
            }))}
          />
        </Form.Item>

        <Typography.Title level={5}>Nội dung thư</Typography.Title>
        <Form.Item
          name="subject"
          label="Tiêu đề"
          rules={[{ required: true, message: "Nhập tiêu đề" }]}
        >
          <Input placeholder="vd. Hỏi giá dây điện 0.5 mm2" />
        </Form.Item>
        <Form.Item
          name="body"
          label="Nội dung"
          extra="Viết như khách thật: có thể vòng vo, hỏi thăm, nhắc chuyện cũ, đổi ý giữa thư."
        >
          <Input.TextArea autoSize={{ minRows: 6, maxRows: 16 }} />
        </Form.Item>
        <Form.Item
          label={`Tệp đính kèm (tối đa ${sandbox.max_files} tệp, tổng ${Math.round(sandbox.max_bytes / 1048576)} MB)`}
        >
          <Upload
            multiple
            fileList={files}
            maxCount={sandbox.max_files}
            beforeUpload={() => false}
            onChange={({ fileList }) => setFiles(fileList)}
          >
            <Button icon={<PaperClipOutlined aria-hidden />}>
              Chọn tệp (PO, yêu cầu báo giá…)
            </Button>
          </Upload>
        </Form.Item>

        {failure ? (
          <Alert type="error" showIcon title={failure} className="mb-4" />
        ) : null}
        <Button type="primary" htmlType="submit" loading={sending}>
          Gửi thư
        </Button>
      </Form>
    </Card>
  );
}
