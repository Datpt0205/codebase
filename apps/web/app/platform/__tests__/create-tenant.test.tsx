import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// Which company DW serves lives on the portal, never in .env: the
// first one created is served by itself, and an operator switches it here.

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({ isPlatformOperator: true, hasScope: () => true }),
}));
vi.mock("../../../components/platform/support-console", () => ({
  SupportConsole: () => null,
}));
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/platform",
  useRouter: () => ({ replace, push: vi.fn() }),
}));
const api = vi.hoisted(() => ({
  listTenants: vi.fn(),
  listOperators: vi.fn(),
  listPlatformUsers: vi.fn(),
  createTenant: vi.fn(),
  listPlatformPlans: vi.fn(),
  getServedWorkspace: vi.fn(),
  serveTenant: vi.fn(),
}));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import PlatformPage from "../page";

const TENANT = "11111111-2222-4333-8444-555555555555";
const WORKSPACE = "66666666-7777-4888-9999-000000000000";
const OTHER = "22222222-3333-4444-8555-666666666666";

function tenant(id: string, name: string, status = "active") {
  return {
    id,
    slug: name.toLowerCase(),
    name,
    status,
    plan_id: "professional",
    workspace_count: 1,
    member_count: 1,
    support_access: false,
    created_at: "2026-12-01T00:00:00Z",
  };
}

function renderPage() {
  render(
    <UiProvider>
      <PlatformPage />
    </UiProvider>,
  );
}

describe("the company DW serves", () => {
  beforeEach(() => {
    api.listTenants.mockResolvedValue([]);
    api.listOperators.mockResolvedValue([]);
    api.listPlatformUsers.mockResolvedValue([]);
    api.getServedWorkspace.mockResolvedValue(null);
    api.listPlatformPlans.mockResolvedValue([
      { plan_id: "professional", name: "Professional", runs_per_day: 200 },
      { plan_id: "unlimited", name: "Không giới hạn", runs_per_day: null },
    ]);
    api.createTenant.mockResolvedValue({
      tenant_id: TENANT,
      workspace_id: WORKSPACE,
      slug: "acme",
      name: "Acme",
    });
    api.serveTenant.mockResolvedValue({
      tenant_id: OTHER,
      workspace_id: WORKSPACE,
    });
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("creates a company without handing any id to IT", async () => {
    renderPage();
    // "Công ty mới" opens a dialog instead of a card always on screen.
    fireEvent.click(screen.getByRole("button", { name: /Công ty mới/ }));
    fireEvent.change(await screen.findByLabelText("Tên"), {
      target: { value: "Acme" },
    });
    // The plan and its daily limit are on screen before anyone presses, and
    // another one can be picked.
    expect(
      await screen.findByText("200 lượt mỗi ngày (Professional)"),
    ).toBeTruthy();
    fireEvent.mouseDown(screen.getByLabelText(/^Gói/));
    fireEvent.click(await screen.findByTitle("Không giới hạn"));
    fireEvent.click(screen.getByRole("button", { name: "Tạo" }));

    await waitFor(() => expect(api.createTenant).toHaveBeenCalled(), {
      timeout: 10_000,
    });
    expect(api.createTenant).toHaveBeenCalledWith({
      slug: "acme",
      name: "Acme",
      planId: "unlimited",
    });
    // The list and the binding are read again: the first company is served.
    await waitFor(() =>
      expect(api.getServedWorkspace.mock.calls.length).toBeGreaterThan(1),
    );
    expect(screen.queryByText(TENANT)).toBeNull();
    expect(screen.queryByText(/DW_TENANT_ID|DW_WORKSPACE_ID|IT/)).toBeNull();
  }, 30_000);

  it("tags the served company and offers the others, confirmed by name", async () => {
    api.listTenants.mockResolvedValue([
      tenant(TENANT, "Acme"),
      tenant(OTHER, "Beta"),
    ]);
    api.getServedWorkspace.mockResolvedValue({
      tenant_id: TENANT,
      workspace_id: WORKSPACE,
    });
    renderPage();

    const served = (await screen.findByText("Acme")).closest("tr")!;
    expect(
      within(served as HTMLElement).getByText("Đang nhận thư và hồ sơ"),
    ).toBeTruthy();
    expect(
      within(served as HTMLElement).queryByRole("button", {
        name: "Phục vụ công ty này",
      }),
    ).toBeNull();

    const other = screen.getByText("Beta").closest("tr")! as HTMLElement;
    expect(within(other).queryByText("Đang nhận thư và hồ sơ")).toBeNull();
    fireEvent.click(
      within(other).getByRole("button", { name: "Phục vụ công ty này" }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getAllByText("Phục vụ công ty “Beta”?").length,
    ).toBeGreaterThan(0);
    expect(
      within(dialog).getByText(/thư và hồ sơ của máy chủ này/),
    ).toBeTruthy();
    expect(api.serveTenant).not.toHaveBeenCalled();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Phục vụ công ty này" }),
    );
    await waitFor(() => expect(api.serveTenant).toHaveBeenCalledWith(OTHER));
  }, 60_000);

  it("offers no switch to a locked company", async () => {
    api.listTenants.mockResolvedValue([tenant(OTHER, "Beta", "locked")]);
    renderPage();
    await screen.findByText("Beta");
    expect(
      screen.queryByRole("button", { name: "Phục vụ công ty này" }),
    ).toBeNull();
  }, 30_000);
});
