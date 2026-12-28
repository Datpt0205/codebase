import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@dw/api-client";
import { UiProvider } from "@dw/ui";

// ADR 0024, the customer's side: the org admin asks, a head grants.

const scopes = vi.hoisted(() => ({ held: ["support.grant"] as string[] }));
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    hasScope: (scope: string) => scopes.held.includes(scope),
    active: { workspaceId: "w-1" },
  }),
}));

function grant(id: string, status: string, state = status) {
  return {
    id,
    code: `SG-${id}`,
    workspace_id: "w-1",
    resource_type: "workspace",
    resource_id: null,
    resource_label: "Phòng Sales",
    scope_set_key: "sales.case_support",
    scope_set_label: "Xem hồ sơ Sales (không xem giá)",
    reason: "đơn đọc sai",
    duration_hours: 24,
    status,
    state,
    requested_by: "u-1",
    requested_at: "2026-12-02T01:00:00Z",
    granted_by: null,
    granted_at: null,
    rejected_at: null,
    reject_reason: null,
    staff_user_id: null,
    activated_at: null,
    expires_at: null,
    revoked_at: null,
  };
}

const api = vi.hoisted(() => ({
  listSupportGrants: vi.fn(),
  supportCatalog: vi.fn(),
  requestSupportGrant: vi.fn(),
  approveSupportGrant: vi.fn(),
  rejectSupportGrant: vi.fn(),
  revokeSupportGrant: vi.fn(),
}));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import SupportAccessPage from "../support-access/page";

function renderPage() {
  render(
    <UiProvider>
      <SupportAccessPage />
    </UiProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  scopes.held = ["support.grant"];
});

describe("support access, the customer's side", () => {
  it("lets a granter approve a request, keyed once", async () => {
    api.listSupportGrants.mockResolvedValue([
      grant("1", "pending_approval"),
      grant("2", "active"),
    ]);
    api.approveSupportGrant.mockResolvedValue(grant("1", "pending_assignment"));
    renderPage();

    expect(await screen.findByText("SG-1")).toBeTruthy();
    expect(screen.getByText("1 đang hiệu lực · 1 chờ duyệt")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Duyệt" }));
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getAllByText(/Duyệt yêu cầu SG-1/).length,
    ).toBeGreaterThan(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Duyệt" }));
    await waitFor(() =>
      expect(api.approveSupportGrant).toHaveBeenCalledWith(
        "1",
        expect.any(String),
      ),
    );
  });

  it("revokes an active grant after the confirmation names it", async () => {
    api.listSupportGrants.mockResolvedValue([grant("2", "active")]);
    api.revokeSupportGrant.mockResolvedValue(grant("2", "revoked"));
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Thu hồi SG-2" }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getAllByText(/Thu hồi quyền SG-2/).length,
    ).toBeGreaterThan(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "Thu hồi" }));
    await waitFor(() =>
      expect(api.revokeSupportGrant).toHaveBeenCalledWith(
        "2",
        expect.any(String),
      ),
    );
  });

  it("shows a requester the decisions as a granter's, disabled", async () => {
    scopes.held = ["support.request"];
    api.listSupportGrants.mockResolvedValue([grant("1", "pending_approval")]);
    renderPage();

    expect(await screen.findByText("SG-1")).toBeTruthy();
    expect(screen.getByText("Yêu cầu hỗ trợ").closest("button")).toBeTruthy();
    const approve = screen.getByText("Duyệt").closest("button");
    expect(approve?.disabled).toBe(true);
    const revoke = screen.getByText("Thu hồi").closest("button");
    expect(revoke?.disabled).toBe(true);
  });

  it("says the company has not switched support on", async () => {
    api.listSupportGrants.mockRejectedValue(
      new ApiError(403, {
        code: "permission_denied",
        message: "support access is not enabled",
        details: { reason_code: "support_access_not_enabled" },
      }),
    );
    renderPage();

    expect(
      await screen.findByText("Công ty chưa bật quyền hỗ trợ"),
    ).toBeTruthy();
  });

  it("is closed to someone who neither asks nor grants", () => {
    scopes.held = [];
    renderPage();
    expect(
      screen.getByText(/Cần quyền yêu cầu hoặc cấp quyền hỗ trợ/),
    ).toBeTruthy();
    expect(api.listSupportGrants).not.toHaveBeenCalled();
  });
});
