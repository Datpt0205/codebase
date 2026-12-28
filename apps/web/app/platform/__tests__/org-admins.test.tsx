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

// A company's org admins on /platform (the 2026-12-01 audit, row 15): the
// operator sees who they are and removes one, after a confirmation naming the
// person; the last admin of an active company is not removable, and says so.

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({ isPlatformOperator: true, hasScope: () => true }),
}));
vi.mock("../../../components/platform/support-console", () => ({
  SupportConsole: () => null,
}));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/platform",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
const api = vi.hoisted(() => ({
  listTenants: vi.fn(),
  listOperators: vi.fn(),
  listPlatformUsers: vi.fn(),
  getServedWorkspace: vi.fn(),
  listOrgAdmins: vi.fn(),
  removeOrgAdmin: vi.fn(),
  assignOrgAdmin: vi.fn(),
}));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import PlatformPage from "../page";

const TENANT = "11111111-2222-4333-8444-555555555555";
const LAN = { user_id: "u-lan", email: "lan@x.vn", display_name: "Lan Phạm" };
const HUNG = { user_id: "u-hung", email: "hung@x.vn", display_name: "Hùng IT" };

function renderPage() {
  render(
    <UiProvider>
      <PlatformPage />
    </UiProvider>,
  );
}

async function openAdmins(): Promise<HTMLElement> {
  // The page reads its tables in jsdom slowly; a text query is cheaper.
  const label = await screen.findByText(
    "Quản trị viên",
    {},
    { timeout: 10_000 },
  );
  fireEvent.click(label.closest("button") as HTMLElement);
  return screen.findByRole("dialog");
}

describe("a company's org admins", () => {
  beforeEach(() => {
    api.listTenants.mockResolvedValue([
      {
        id: TENANT,
        slug: "acme",
        name: "Acme",
        status: "active",
        plan_id: "professional",
        workspace_count: 1,
        member_count: 3,
        support_access: false,
        created_at: "2026-12-01T00:00:00Z",
      },
    ]);
    api.listOperators.mockResolvedValue([]);
    api.listPlatformUsers.mockResolvedValue([]);
    api.getServedWorkspace.mockResolvedValue(null);
    api.removeOrgAdmin.mockResolvedValue(undefined);
  });
  afterEach(() => {
    cleanup();
    vi.clearAllMocks();
  });

  it("lists them and removes one after a confirmation naming the person", async () => {
    api.listOrgAdmins
      .mockResolvedValueOnce([HUNG, LAN])
      .mockResolvedValue([LAN]);
    renderPage();
    const dialog = await openAdmins();
    expect(await within(dialog).findByText("Hùng IT")).toBeTruthy();
    expect(within(dialog).getByText("Lan Phạm")).toBeTruthy();
    expect(api.listOrgAdmins).toHaveBeenCalledWith(TENANT);

    fireEvent.click(
      within(dialog).getByRole("button", {
        name: "Gỡ quyền quản trị của Hùng IT",
      }),
    );
    const [confirm] = await screen.findAllByText(
      "Gỡ quyền quản trị của Hùng IT?",
    );
    expect(
      screen.getByText(/Hùng IT \(hung@x\.vn\) sẽ không còn quản trị/),
    ).toBeTruthy();
    expect(api.removeOrgAdmin).not.toHaveBeenCalled();
    const confirmDialog = confirm!.closest(".ant-modal") as HTMLElement;
    fireEvent.click(
      within(confirmDialog).getByRole("button", { name: "Gỡ quyền quản trị" }),
    );

    await waitFor(() =>
      expect(api.removeOrgAdmin).toHaveBeenCalledWith(TENANT, "u-hung"),
    );
    // Read again from the server, not edited in place.
    await waitFor(() =>
      expect(within(dialog).queryByText("Hùng IT")).toBeNull(),
    );
  }, 30_000);

  it("does not offer to remove the last admin of an active company, and says why", async () => {
    api.listOrgAdmins.mockResolvedValue([LAN]);
    renderPage();
    const dialog = await openAdmins();
    await within(dialog).findByText("Lan Phạm");
    const remove = within(dialog).getByRole("button", {
      name: "Gỡ quyền quản trị của Lan Phạm",
    }) as HTMLButtonElement;
    expect(remove.disabled).toBe(true);
    expect(
      within(dialog).getByText(/cần ít nhất một quản trị viên/),
    ).toBeTruthy();
  }, 30_000);
});
