"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { Alert, App, Button, Card, Flex, Form, Input, Typography } from "antd";
import { LogoutOutlined } from "@ant-design/icons";
import { apiClient } from "../lib/session";
import { useAuth } from "../lib/auth/auth-context";
import { errorMessage, toRegionError } from "../lib/error-message";
import { takeSetupCode } from "../lib/setup-code";
import { companyNameFromEmail } from "../lib/company-name";

const OFFLINE = "Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.";

/**
 * A signed-in person with no workspace: while the deployment waits for its
 * first operator (no operator yet, and a setup code printed on the host by
 * `make onprem-setup-code`), the "Thiết lập lần đầu" screen; otherwise
 * `fallback`, the "no workspace" card. A status call that fails (the route is
 * not mounted, the network) shows the fallback: the code is a way in, never
 * the only screen a person can reach. The claim makes the first company too,
 * named here (prefilled from the person's email), so /platform opens with it.
 */
export function FirstSetupGate({
  fallback,
  checking,
}: {
  fallback: ReactNode;
  checking: ReactNode;
}) {
  const [needsSetup, setNeedsSetup] = useState<boolean | null>(null);

  useEffect(() => {
    let live = true;
    apiClient()
      .setupStatus()
      .then((s) => live && setNeedsSetup(s.needs_setup))
      .catch(() => live && setNeedsSetup(false));
    return () => {
      live = false;
    };
  }, []);

  if (needsSetup === null) return <>{checking}</>;
  return needsSetup ? <FirstSetup /> : <>{fallback}</>;
}

interface ClaimFields {
  code: string;
  company_name: string;
}

function FirstSetup() {
  const { reloadBootstrap, logout, email } = useAuth();
  const { message } = App.useApp();
  const router = useRouter();
  const [form] = Form.useForm<ClaimFields>();
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const keptTried = useRef(false);

  const submit = async ({ code, company_name }: ClaimFields) => {
    setBusy(true);
    setRefusal(null);
    try {
      await apiClient().claimSetup({
        code,
        company_name: company_name.trim(),
      });
    } catch (e) {
      // What was typed stays in the field, to correct.
      setRefusal(toRegionError(e) === "offline" ? OFFLINE : errorMessage(e));
      setBusy(false);
      return;
    }
    message.success("Bạn đã là quản trị viên nền tảng.");
    try {
      await reloadBootstrap();
      router.replace("/platform");
    } catch {
      // The claim stands; a fresh page load reads who they are now.
      window.location.assign("/platform");
    }
  };

  // The code and the company typed on /setup before this sign-in: claimed
  // once without asking again, and gone from the tab whatever the answer (a
  // refusal shows its sentence and the person corrects the fields).
  useEffect(() => {
    if (keptTried.current) return;
    keptTried.current = true;
    const kept = takeSetupCode();
    if (!kept) return;
    form.setFieldsValue({ code: kept.code });
    if (!kept.companyName) return;
    form.setFieldsValue({ company_name: kept.companyName });
    void submit({ code: kept.code, company_name: kept.companyName });
    // Once per mount, by design; `submit` is recreated each render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Flex align="center" justify="center" className="min-h-screen p-6">
      <Card className="w-full max-w-md">
        <Typography.Title level={4}>Thiết lập lần đầu</Typography.Title>
        <Typography.Paragraph>
          Nhập mã thiết lập bộ phận IT nhận được khi cài DW. Người nhập đúng mã
          trở thành quản trị viên nền tảng đầu tiên, và công ty được tạo sẵn.
        </Typography.Paragraph>
        <Typography.Paragraph>
          Bạn đăng nhập bằng tài khoản có sẵn (ví dụ tài khoản Windows qua AD)?
          Chỉ cần nhập mã và tên công ty ở đây.
        </Typography.Paragraph>
        <Form
          form={form}
          layout="vertical"
          validateTrigger="onBlur"
          scrollToFirstError={{ focus: true }}
          initialValues={{ company_name: companyNameFromEmail(email ?? "") }}
          onFinish={(values) => void submit(values)}
        >
          <Form.Item
            name="code"
            label="Mã thiết lập"
            rules={[
              {
                required: true,
                whitespace: true,
                message: "Mã thiết lập là bắt buộc",
                validateTrigger: "onSubmit",
              },
              { max: 64, message: "Mã thiết lập có 12 ký tự" },
            ]}
          >
            <Input
              autoFocus
              autoComplete="off"
              spellCheck={false}
              placeholder="XXXX-XXXX-XXXX"
            />
          </Form.Item>
          <Form.Item
            name="company_name"
            label="Tên công ty"
            rules={[
              {
                required: true,
                whitespace: true,
                message: "Tên công ty là bắt buộc",
                validateTrigger: "onSubmit",
              },
              { max: 200, message: "Tên công ty dài tối đa 200 ký tự" },
            ]}
          >
            <Input autoComplete="organization" />
          </Form.Item>
          {refusal && (
            <Alert type="error" showIcon title={refusal} className="mb-4" />
          )}
          <Flex gap="small" justify="space-between">
            <Button icon={<LogoutOutlined aria-hidden />} onClick={logout}>
              Đăng xuất
            </Button>
            <Button type="primary" htmlType="submit" loading={busy}>
              Xác nhận
            </Button>
          </Flex>
        </Form>
      </Card>
    </Flex>
  );
}
