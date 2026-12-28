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

const replace = vi.fn();
let pathname = "/";
vi.mock("next/navigation", () => ({
  usePathname: () => pathname,
  useRouter: () => ({ replace, push: vi.fn() }),
}));

const setupStatus = vi.fn();
const claimSetup = vi.fn();
vi.mock("../../lib/session", () => ({
  apiClient: () => ({
    setupStatus,
    claimSetup,
    listNotifications: vi.fn().mockResolvedValue({ items: [], unread: 0 }),
  }),
}));

const reloadBootstrap = vi.fn();
const auth: Record<string, unknown> = {
  status: "no-workspace",
  error: null,
  displayName: "Người thiết lập",
  email: "it@factory.local",
  active: null,
  memberships: [],
  roles: [],
  scopes: [],
  isPlatformOperator: false,
  isSupportStaff: false,
  hasScope: () => false,
  hasRole: () => false,
  logout: vi.fn(),
  selectWorkspace: vi.fn(),
  reloadBootstrap,
};
vi.mock("../../lib/auth/auth-context", () => ({ useAuth: () => auth }));

vi.mock("../../app/sales/_lib/api", () => ({
  salesApi: () => ({ myWork: vi.fn(), inbox: vi.fn() }),
}));

import { AppFrame } from "../app-frame";

function renderFrame() {
  return render(
    <UiProvider>
      <AppFrame>
        <p>Nội dung trang</p>
      </AppFrame>
    </UiProvider>,
  );
}

async function typeCode(code: string) {
  const field = await screen.findByLabelText("Mã thiết lập");
  fireEvent.change(field, { target: { value: code } });
  fireEvent.click(screen.getByRole("button", { name: "Xác nhận" }));
  return field;
}

afterEach(() => {
  cleanup();
  setupStatus.mockReset();
  claimSetup.mockReset();
  reloadBootstrap.mockReset();
  replace.mockReset();
  window.sessionStorage.clear();
  pathname = "/";
  auth.status = "no-workspace";
});

describe("first setup, for a signed-in person with no workspace", () => {
  it("asks for the setup code while the deployment waits for its first operator", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderFrame();

    expect(
      await screen.findByRole("heading", { name: "Thiết lập lần đầu" }),
    ).toBeTruthy();
    expect(
      screen.getByLabelText("Mã thiết lập").getAttribute("placeholder"),
    ).toBe("XXXX-XXXX-XXXX");
    expect(
      screen.queryByText("Bạn chưa thuộc không gian làm việc nào"),
    ).toBeNull();
  });

  it("posts the code, reads who they are again and opens /platform", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    claimSetup.mockResolvedValue(undefined);
    reloadBootstrap.mockResolvedValue(undefined);
    renderFrame();

    await typeCode("abcd-efgh-jkmn");

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/platform"));
    // The company, guessed from the signed-in email (it@factory.local).
    expect(claimSetup).toHaveBeenCalledWith({
      code: "abcd-efgh-jkmn",
      company_name: "Factory",
    });
    expect(reloadBootstrap).toHaveBeenCalledTimes(1);
  });

  it("sends the company name as typed, and nothing without one", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    claimSetup.mockResolvedValue(undefined);
    reloadBootstrap.mockResolvedValue(undefined);
    renderFrame();

    const company = await screen.findByLabelText("Tên công ty");
    fireEvent.change(company, { target: { value: " " } });
    await typeCode("abcd-efgh-jkmn");
    expect(await screen.findByText("Tên công ty là bắt buộc")).toBeTruthy();
    expect(claimSetup).not.toHaveBeenCalled();

    fireEvent.change(company, { target: { value: " Acme " } });
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận" }));
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/platform"));
    expect(claimSetup).toHaveBeenCalledWith({
      code: "abcd-efgh-jkmn",
      company_name: "Acme",
    });
  });

  it("shows the server's sentence on a refusal and keeps what was typed", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    claimSetup.mockRejectedValue(
      new ApiError(409, {
        code: "conflict",
        message: "Mã thiết lập không đúng hoặc không còn hiệu lực.",
        details: {},
      }),
    );
    renderFrame();

    const field = await typeCode("AAAA-AAAA-AAAA");

    expect(
      await screen.findByText(
        "Mã thiết lập không đúng hoặc không còn hiệu lực.",
      ),
    ).toBeTruthy();
    expect((field as HTMLInputElement).value).toBe("AAAA-AAAA-AAAA");
    expect(reloadBootstrap).not.toHaveBeenCalled();
    expect(replace).not.toHaveBeenCalled();
  });

  it("asks for nothing with an empty field", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderFrame();

    await typeCode("");

    expect(await screen.findByText("Mã thiết lập là bắt buộc")).toBeTruthy();
    expect(claimSetup).not.toHaveBeenCalled();
  });

  it("is the 'no workspace' card once the deployment is set up", async () => {
    setupStatus.mockResolvedValue({ needs_setup: false });
    renderFrame();

    expect(
      await screen.findByRole("heading", {
        name: "Bạn chưa thuộc không gian làm việc nào",
      }),
    ).toBeTruthy();
    expect(screen.queryByText("Thiết lập lần đầu")).toBeNull();
  });

  it("is the 'no workspace' card when the status cannot be read", async () => {
    setupStatus.mockRejectedValue(new Error("Not Found"));
    renderFrame();

    expect(
      await screen.findByRole("heading", {
        name: "Bạn chưa thuộc không gian làm việc nào",
      }),
    ).toBeTruthy();
    expect(screen.queryByText("Thiết lập lần đầu")).toBeNull();
  });
});

describe("after making the account on /setup", () => {
  it("claims the code and company kept in the tab once, without asking, and forgets them", async () => {
    window.sessionStorage.setItem("dw.setup.code", "abcd-efgh-jkmn");
    window.sessionStorage.setItem("dw.setup.company", "Acme");
    setupStatus.mockResolvedValue({ needs_setup: true });
    claimSetup.mockResolvedValue(undefined);
    reloadBootstrap.mockResolvedValue(undefined);
    renderFrame();

    await waitFor(() => expect(replace).toHaveBeenCalledWith("/platform"));
    expect(claimSetup).toHaveBeenCalledTimes(1);
    expect(claimSetup).toHaveBeenCalledWith({
      code: "abcd-efgh-jkmn",
      company_name: "Acme",
    });
    expect(window.sessionStorage.getItem("dw.setup.code")).toBeNull();
    expect(window.sessionStorage.getItem("dw.setup.company")).toBeNull();
  });

  it("fills a code kept without a company, and waits for the person", async () => {
    window.sessionStorage.setItem("dw.setup.code", "abcd-efgh-jkmn");
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderFrame();

    const field = await screen.findByLabelText("Mã thiết lập");
    await waitFor(() =>
      expect((field as HTMLInputElement).value).toBe("abcd-efgh-jkmn"),
    );
    expect(claimSetup).not.toHaveBeenCalled();
    expect(window.sessionStorage.getItem("dw.setup.code")).toBeNull();
  });

  it("forgets a refused code too, and leaves it in the field to correct", async () => {
    window.sessionStorage.setItem("dw.setup.code", "AAAA-AAAA-AAAA");
    window.sessionStorage.setItem("dw.setup.company", "Acme");
    setupStatus.mockResolvedValue({ needs_setup: true });
    claimSetup.mockRejectedValue(
      new ApiError(409, {
        code: "conflict",
        message: "Mã thiết lập không đúng hoặc không còn hiệu lực.",
        details: {},
      }),
    );
    renderFrame();

    expect(
      await screen.findByText(
        "Mã thiết lập không đúng hoặc không còn hiệu lực.",
      ),
    ).toBeTruthy();
    expect(claimSetup).toHaveBeenCalledTimes(1);
    expect(window.sessionStorage.getItem("dw.setup.code")).toBeNull();
    expect(
      (screen.getByLabelText("Mã thiết lập") as HTMLInputElement).value,
    ).toBe("AAAA-AAAA-AAAA");
  });

  it("asks for the code when none was kept", async () => {
    setupStatus.mockResolvedValue({ needs_setup: true });
    renderFrame();

    await screen.findByRole("heading", { name: "Thiết lập lần đầu" });
    expect(claimSetup).not.toHaveBeenCalled();
  });
});

describe("the public /setup page in the frame", () => {
  it("renders without the shell or the sign-in screen", () => {
    pathname = "/setup";
    auth.status = "unauthenticated";
    renderFrame();

    expect(screen.getByText("Nội dung trang")).toBeTruthy();
    expect(setupStatus).not.toHaveBeenCalled();
  });
});
