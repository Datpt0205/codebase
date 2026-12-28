import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@dw/api-client";
import { UiProvider } from "@dw/ui";

const setupStatus = vi.fn();
const setupAccount = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ setupStatus, setupAccount }),
}));

const login = vi.fn(async () => undefined);
const initKeycloak = vi.fn<(options: unknown) => Promise<boolean>>(
  async () => false,
);
vi.mock("../../../lib/auth/keycloak", () => ({
  initKeycloak: (options: unknown) => initKeycloak(options),
  getKeycloak: () => ({ login }),
}));
vi.mock("../../../lib/auth/config", () => ({ AUTH_MODE: "oidc" }));

import SetupPage from "../page";

const CODE = "abcd-efgh-jkmn";

function renderPage() {
  return render(
    <UiProvider>
      <SetupPage />
    </UiProvider>,
  );
}

async function fill(values: Partial<Record<string, string>>) {
  const all = {
    "Mã thiết lập": CODE,
    "Họ và tên": "Phạm Thị Lan",
    Email: "it.head@factory.example",
    "Mật khẩu": "Chosen-Pw-123",
    "Nhập lại mật khẩu": "Chosen-Pw-123",
    ...values,
  };
  for (const [label, value] of Object.entries(all)) {
    const field = await screen.findByLabelText(label);
    fireEvent.change(field, { target: { value } });
  }
  fireEvent.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
}

afterEach(() => {
  cleanup();
  setupStatus.mockReset();
  setupAccount.mockReset();
  login.mockClear();
  initKeycloak.mockClear();
  window.sessionStorage.clear();
});

describe("the public first-setup page", () => {
  it("makes the account, keeps the code in this tab and signs in as that email", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    setupAccount.mockResolvedValue(undefined);
    renderPage();

    await fill({});

    await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
    expect(setupAccount).toHaveBeenCalledWith({
      code: CODE,
      display_name: "Phạm Thị Lan",
      email: "it.head@factory.example",
      password: "Chosen-Pw-123",
    });
    expect(window.sessionStorage.getItem("dw.setup.code")).toBe(CODE);
    // The company, guessed from the email's domain, kept for the claim.
    expect(window.sessionStorage.getItem("dw.setup.company")).toBe("Factory");
    // keycloak-js refuses `login` before `init`; no `onLoad`, so no redirect
    // of its own.
    expect(initKeycloak).toHaveBeenCalledTimes(1);
    expect(initKeycloak.mock.calls[0]![0]).not.toHaveProperty("onLoad");
    expect(login).toHaveBeenCalledWith({
      loginHint: "it.head@factory.example",
      redirectUri: `${window.location.origin}/`,
    });
  });

  it("prefills the company from the email and keeps the one typed instead", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    setupAccount.mockResolvedValue(undefined);
    renderPage();

    const email = await screen.findByLabelText("Email");
    fireEvent.change(email, { target: { value: "trang@acme.com" } });
    const company = screen.getByLabelText("Tên công ty") as HTMLInputElement;
    expect(company.value).toBe("Acme");

    await fill({
      Email: "trang@acme.com",
      "Tên công ty": "Acme Việt Nam",
    });

    await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
    expect(window.sessionStorage.getItem("dw.setup.company")).toBe(
      "Acme Việt Nam",
    );
  });

  it("sends nothing without a company name", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderPage();

    await fill({ Email: "trang@localhost", "Tên công ty": "  " });

    expect(await screen.findByText("Tên công ty là bắt buộc")).toBeTruthy();
    expect(setupAccount).not.toHaveBeenCalled();
    expect(window.sessionStorage.getItem("dw.setup.code")).toBeNull();
  });

  it("sends nothing while the two passwords differ", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderPage();

    await fill({ "Nhập lại mật khẩu": "Other-Pw-456" });

    expect(await screen.findByText("Hai mật khẩu chưa khớp")).toBeTruthy();
    expect(screen.getByText("Còn 1 trường cần sửa")).toBeTruthy();
    expect(setupAccount).not.toHaveBeenCalled();
    expect(login).not.toHaveBeenCalled();
  });

  it("shows the server's sentence on a refusal and keeps no code", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    setupAccount.mockRejectedValue(
      new ApiError(409, {
        code: "conflict",
        message: "Mã thiết lập không đúng hoặc không còn hiệu lực.",
        details: {},
      }),
    );
    renderPage();

    await fill({});

    expect(
      await screen.findByText(
        "Mã thiết lập không đúng hoặc không còn hiệu lực.",
      ),
    ).toBeTruthy();
    expect(window.sessionStorage.getItem("dw.setup.code")).toBeNull();
    expect(login).not.toHaveBeenCalled();
    expect(
      (screen.getByLabelText("Mã thiết lập") as HTMLInputElement).value,
    ).toBe(CODE);
  });

  it("fills the code the install's link carries and takes it out of the address bar", async () => {
    window.history.replaceState(null, "", `/setup#ma=${CODE}`);
    setupStatus.mockResolvedValue({ needs_setup: true });
    setupAccount.mockResolvedValue(undefined);
    renderPage();

    const field = (await screen.findByLabelText(
      "Mã thiết lập",
    )) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe(CODE));
    expect(window.location.hash).toBe("");
    expect(window.location.pathname).toBe("/setup");

    // Nothing retyped: the rest of the form makes the account with it.
    for (const [label, value] of Object.entries({
      "Họ và tên": "Phạm Thị Lan",
      Email: "it.head@factory.example",
      "Mật khẩu": "Chosen-Pw-123",
      "Nhập lại mật khẩu": "Chosen-Pw-123",
    })) {
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(screen.getByRole("button", { name: "Tạo tài khoản" }));
    await waitFor(() =>
      expect(setupAccount).toHaveBeenCalledWith(
        expect.objectContaining({ code: CODE }),
      ),
    );
  });

  it("ignores a link fragment that is not a code", async () => {
    window.history.replaceState(null, "", "/setup#ma=<script>");
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderPage();

    const field = (await screen.findByLabelText(
      "Mã thiết lập",
    )) as HTMLInputElement;
    expect(field.value).toBe("");
    window.history.replaceState(null, "", "/setup");
  });

  it("carries the linked code to the sign-in of an existing account", async () => {
    window.history.replaceState(null, "", `/setup#ma=${CODE}`);
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderPage();

    const field = (await screen.findByLabelText(
      "Mã thiết lập",
    )) as HTMLInputElement;
    await waitFor(() => expect(field.value).toBe(CODE));
    fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));

    await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
    expect(window.sessionStorage.getItem("dw.setup.code")).toBe(CODE);
    // No company typed: "Thiết lập lần đầu" asks it before claiming.
    expect(window.sessionStorage.getItem("dw.setup.company")).toBe("");
  });

  it("says DW is set up, and offers only to sign in, once it is", async () => {
    setupStatus.mockResolvedValue({ needs_setup: false });
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "DW đã được thiết lập." }),
    ).toBeTruthy();
    expect(screen.queryByLabelText("Mã thiết lập")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Đăng nhập" }));
    await waitFor(() => expect(login).toHaveBeenCalledTimes(1));
  });
});
