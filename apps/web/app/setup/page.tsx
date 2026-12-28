"use client";

import { useEffect, useState } from "react";
import { Alert, Button, Card, Flex, Form, Input, Typography } from "antd";
import { LoginOutlined } from "@ant-design/icons";
import { AUTH_MODE } from "../../lib/auth/config";
import { getKeycloak, initKeycloak } from "../../lib/auth/keycloak";
import { apiClient } from "../../lib/session";
import {
  dropSetupLink,
  keepSetupCode,
  setupCodeFromLink,
} from "../../lib/setup-code";
import { companyNameFromEmail } from "../../lib/company-name";
import { errorMessage, toRegionError } from "../../lib/error-message";

const OFFLINE = "Không kết nối được máy chủ. Kiểm tra mạng rồi thử lại.";

interface Fields {
  code: string;
  display_name: string;
  email: string;
  company_name: string;
  password: string;
  confirm: string;
}

/**
 * Off to Keycloak's sign-in, back to the portal's front page. Nothing on this
 * page started keycloak-js (AuthProvider skips a sign-in-free page), and its
 * `login` needs `init` first: without it there is no adapter to call
 * (keycloak-js 26.2.4, `#adapter` is set in `init`). `init` with no `onLoad`
 * only reads the configuration; it neither redirects nor checks a session.
 */
async function signIn(loginHint?: string) {
  if (AUTH_MODE === "dev") {
    window.location.assign("/dev-login");
    return;
  }
  await initKeycloak({ pkceMethod: "S256", checkLoginIframe: false });
  await getKeycloak().login({
    loginHint,
    redirectUri: `${window.location.origin}/`,
  });
}

/**
 * The first administrator's way in, without signing in (no account exists
 * yet when there is no AD): the setup code IT printed on the host, a name, an
 * email and a password make the account; the code and the company's name
 * (prefilled from the email's domain) are kept in this tab and the person
 * signs in, then "Thiết lập lần đầu" claims them: they become the first
 * operator and the company is made, so /platform opens with it.
 */
export default function SetupPage() {
  const [open, setOpen] = useState<boolean | "error" | null>(null);

  useEffect(() => {
    let live = true;
    apiClient()
      .setupStatus()
      .then((s) => live && setOpen(s.needs_setup))
      .catch(() => live && setOpen("error"));
    return () => {
      live = false;
    };
  }, []);

  return (
    <Flex align="center" justify="center" className="min-h-screen p-6">
      <Card className="w-full max-w-md">
        {open === null ? (
          <Typography.Paragraph role="status">Đang tải…</Typography.Paragraph>
        ) : open === "error" ? (
          <>
            <Typography.Title level={4}>
              Không kết nối được máy chủ
            </Typography.Title>
            <Typography.Paragraph>{OFFLINE}</Typography.Paragraph>
            <Button type="primary" onClick={() => window.location.reload()}>
              Thử lại
            </Button>
          </>
        ) : open ? (
          <FirstAccountForm />
        ) : (
          <>
            <Typography.Title level={4}>DW đã được thiết lập.</Typography.Title>
            <Button
              type="primary"
              icon={<LoginOutlined aria-hidden />}
              onClick={() => void signIn()}
            >
              Đăng nhập
            </Button>
          </>
        )}
      </Card>
    </Flex>
  );
}

function FirstAccountForm() {
  const [form] = Form.useForm<Fields>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  // The link the install printed carries the code (`#ma=…`): filled in, and
  // taken out of the address bar so it stays in neither the bar nor history.
  useEffect(() => {
    const code = setupCodeFromLink(window.location.hash);
    if (!code) return;
    form.setFieldsValue({ code });
    dropSetupLink();
  }, [form]);

  // Signing in with an account that already exists (AD) carries the code
  // typed or linked here to "Thiết lập lần đầu", which then asks the company.
  const signInWithCode = () => {
    const code = form.getFieldValue("code");
    if (typeof code === "string" && code.trim()) {
      keepSetupCode(code.trim(), "");
    }
    void signIn();
  };

  const submit = async (fields: Fields) => {
    setBusy(true);
    setProblem(null);
    const email = fields.email.trim();
    try {
      await apiClient().setupAccount({
        code: fields.code,
        display_name: fields.display_name.trim(),
        email,
        password: fields.password,
      });
    } catch (e) {
      // What was typed stays, to correct.
      setProblem(toRegionError(e) === "offline" ? OFFLINE : errorMessage(e));
      setBusy(false);
      return;
    }
    keepSetupCode(fields.code, fields.company_name.trim());
    try {
      await signIn(email);
    } catch {
      setProblem(
        "Đã tạo tài khoản nhưng chưa mở được trang đăng nhập. Bấm “Đăng nhập” để thử lại.",
      );
      setBusy(false);
    }
  };

  return (
    <>
      <Typography.Title level={4}>Thiết lập lần đầu</Typography.Title>
      <Typography.Paragraph>
        Nhập mã thiết lập bộ phận IT nhận được khi cài DW và tạo tài khoản của
        bạn. Sau khi đăng nhập, bạn là quản trị viên nền tảng đầu tiên và công
        ty được tạo sẵn.
      </Typography.Paragraph>
      {problem && (
        <Alert type="error" showIcon title={problem} className="mb-4" />
      )}
      <Form<Fields>
        form={form}
        layout="vertical"
        validateTrigger="onBlur"
        scrollToFirstError={{ focus: true }}
        onValuesChange={(changed: Partial<Fields>) => {
          // The company follows the email until the person types one.
          if (
            changed.email !== undefined &&
            !form.isFieldTouched("company_name")
          ) {
            form.setFieldsValue({
              company_name: companyNameFromEmail(changed.email),
            });
          }
        }}
        onFinish={(fields) => void submit(fields)}
        onFinishFailed={({ errorFields }) =>
          setProblem(`Còn ${errorFields.length} trường cần sửa`)
        }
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
          name="display_name"
          label="Họ và tên"
          rules={[
            {
              required: true,
              whitespace: true,
              message: "Họ và tên là bắt buộc",
              validateTrigger: "onSubmit",
            },
            { max: 200, message: "Họ và tên dài tối đa 200 ký tự" },
          ]}
        >
          <Input autoComplete="name" />
        </Form.Item>
        <Form.Item
          name="email"
          label="Email"
          rules={[
            {
              required: true,
              whitespace: true,
              message: "Email là bắt buộc",
              validateTrigger: "onSubmit",
            },
            {
              type: "email",
              message: "Email chưa đúng dạng, ví dụ ten@congty.vn",
            },
            { max: 254, message: "Email dài tối đa 254 ký tự" },
          ]}
        >
          <Input autoComplete="email" spellCheck={false} />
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
        <Form.Item
          name="password"
          label="Mật khẩu"
          rules={[
            {
              required: true,
              message: "Mật khẩu là bắt buộc",
              validateTrigger: "onSubmit",
            },
            { max: 256, message: "Mật khẩu dài tối đa 256 ký tự" },
          ]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Form.Item
          name="confirm"
          label="Nhập lại mật khẩu"
          dependencies={["password"]}
          rules={[
            {
              required: true,
              message: "Nhập lại mật khẩu là bắt buộc",
              validateTrigger: "onSubmit",
            },
            ({ getFieldValue }) => ({
              validator: (_, value) =>
                !value || value === getFieldValue("password")
                  ? Promise.resolve()
                  : Promise.reject(new Error("Hai mật khẩu chưa khớp")),
            }),
          ]}
        >
          <Input.Password autoComplete="new-password" />
        </Form.Item>
        <Flex gap="small" justify="space-between" wrap>
          <Button icon={<LoginOutlined aria-hidden />} onClick={signInWithCode}>
            Đăng nhập
          </Button>
          <Button type="primary" htmlType="submit" loading={busy}>
            Tạo tài khoản
          </Button>
        </Flex>
        <Typography.Paragraph className="mt-4 mb-0">
          Đã có tài khoản (ví dụ tài khoản Windows qua AD)? Đăng nhập rồi nhập
          mã ở màn hình “Thiết lập lần đầu”.
        </Typography.Paragraph>
      </Form>
    </>
  );
}
