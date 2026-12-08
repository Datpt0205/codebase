import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { Approval } from "@dw/contracts";

const APPROVAL_ID = "8d6c1f8e-0000-4000-8000-000000000001";
const HOME = "11111111-1111-4111-8111-111111111111";
const OTHER = "22222222-2222-4222-8222-222222222222";

let search = new URLSearchParams();
let active = HOME;
const selectWorkspace = vi.fn((workspaceId: string) => {
  active = workspaceId;
});
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: APPROVAL_ID }),
  useSearchParams: () => search,
}));
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    active: { workspaceId: active },
    memberships: [{ workspaceId: HOME }, { workspaceId: OTHER }],
    selectWorkspace,
  }),
}));

const getApproval = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ getApproval }),
}));

import ApprovalPage from "../[id]/page";

beforeAll(() => {
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      // A 320 px phone: every max-width query matches.
      matches: query.includes("max-width"),
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  });
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  cleanup();
  getApproval.mockReset();
  selectWorkspace.mockClear();
  search = new URLSearchParams();
  active = HOME;
});

function approval(overrides: Partial<Approval> = {}): Approval {
  return {
    id: APPROVAL_ID,
    approval_type: "purchasing.order.release",
    reason: "Phát hành đơn 007 cho nhà cung cấp",
    status: "pending",
    run_id: null,
    payload: {},
    created_at: "2026-10-07T02:00:00Z",
    decided_at: null,
    requires_comment: true,
    required_scope: "purchasing.approve",
    can_decide: true,
    requested_by_me: false,
    ...overrides,
  };
}

describe("an approval's page", () => {
  it("shows what is being approved and leads to the inbox that decides it", async () => {
    getApproval.mockResolvedValue(approval());
    render(<ApprovalPage />);

    expect(
      await screen.findByText("Phát hành đơn 007 cho nhà cung cấp"),
    ).toBeTruthy();
    expect(getApproval).toHaveBeenCalledWith(APPROVAL_ID);
    expect(
      screen.getByRole("link", { name: "mở trang Duyệt" }).getAttribute("href"),
    ).toBe("/approvals");
  });

  it("switches to the approval's workspace from the link before loading", async () => {
    search = new URLSearchParams({ workspace: OTHER });
    getApproval.mockResolvedValue(approval());
    const { rerender } = render(<ApprovalPage />);

    expect(selectWorkspace).toHaveBeenCalledWith(OTHER);
    expect(getApproval).not.toHaveBeenCalled();
    await act(async () => rerender(<ApprovalPage />));
    await waitFor(() => expect(getApproval).toHaveBeenCalledWith(APPROVAL_ID));
  });

  it("does not load an approval of a workspace the viewer is not in", async () => {
    search = new URLSearchParams({
      workspace: "33333333-3333-4333-8333-333333333333",
    });
    render(<ApprovalPage />);

    expect(
      await screen.findByText(
        /không thuộc workspace nào của bạn|Không tìm thấy/,
      ),
    ).toBeTruthy();
    expect(getApproval).not.toHaveBeenCalled();
  });
});
