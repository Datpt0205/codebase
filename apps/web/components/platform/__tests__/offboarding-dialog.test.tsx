import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// A company's leaving on /platform (ADR-002): progress, and the operator's
// second step only once the lane reports `completed`.

const api = vi.hoisted(() => ({
  offboardingStatus: vi.fn(),
  finalizeOffboarding: vi.fn(),
  startOffboarding: vi.fn(),
}));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import {
  OffboardingDialog,
  StartOffboardingDialog,
} from "../offboarding-dialog";

const TENANT = {
  id: "t-1",
  slug: "beta",
  name: "Công ty Beta",
  status: "offboarding",
  plan_id: "professional",
  workspace_count: 1,
  member_count: 3,
  support_access: false,
  created_at: "2026-12-01T00:00:00Z",
};

function status(value: string, error: string | null = null) {
  return {
    request_id: "r-1",
    tenant_id: "t-1",
    status: value,
    requested_by: "u-1",
    requested_at: "2026-12-02T01:00:00Z",
    export_key: value === "requested" ? null : "exports/t-1/x.zip",
    error,
    updated_at: "2026-12-02T01:05:00Z",
  };
}

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("offboarding on /platform", () => {
  it("offers no second step while the lane is still purging", async () => {
    api.offboardingStatus.mockResolvedValue(status("purging"));
    render(
      <UiProvider>
        <OffboardingDialog
          tenant={TENANT}
          onClose={() => {}}
          onFinalized={() => {}}
        />
      </UiProvider>,
    );
    expect(await screen.findByText("Xóa dữ liệu")).toBeTruthy();
    expect(screen.queryByText("Hoàn tất rời nền tảng")).toBeNull();
  });

  it("finalizes once completed, after a confirmation naming the company", async () => {
    api.offboardingStatus.mockResolvedValue(status("completed"));
    api.finalizeOffboarding.mockResolvedValue(undefined);
    const onFinalized = vi.fn();
    render(
      <UiProvider>
        <OffboardingDialog
          tenant={TENANT}
          onClose={() => {}}
          onFinalized={onFinalized}
        />
      </UiProvider>,
    );
    fireEvent.click(
      (await screen.findByText("Hoàn tất rời nền tảng")).closest("button")!,
    );
    expect(
      (await screen.findAllByText(/Hoàn tất cho “Công ty Beta” rời nền tảng/))
        .length,
    ).toBeGreaterThan(0);
    expect(api.finalizeOffboarding).not.toHaveBeenCalled();
    fireEvent.click(screen.getByText("Hoàn tất").closest("button")!);
    await waitFor(() =>
      expect(api.finalizeOffboarding).toHaveBeenCalledWith("t-1"),
    );
    await waitFor(() => expect(onFinalized).toHaveBeenCalled());
  });

  it("shows why a failed run stopped, with nothing to finalize", async () => {
    api.offboardingStatus.mockResolvedValue(status("failed", "bucket down"));
    render(
      <UiProvider>
        <OffboardingDialog
          tenant={TENANT}
          onClose={() => {}}
          onFinalized={() => {}}
        />
      </UiProvider>,
    );
    expect(await screen.findByText("bucket down")).toBeTruthy();
    expect(screen.queryByText("Hoàn tất rời nền tảng")).toBeNull();
  });

  it("starts only once the company's name is typed", async () => {
    api.startOffboarding.mockResolvedValue(status("requested"));
    const onStarted = vi.fn();
    render(
      <UiProvider>
        <StartOffboardingDialog
          tenant={{ ...TENANT, status: "active" }}
          onClose={() => {}}
          onStarted={onStarted}
        />
      </UiProvider>,
    );
    const ok = (await screen.findByText("Bắt đầu rời")).closest("button")!;
    expect(ok.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText(/Gõ tên công ty/), {
      target: { value: "Công ty Beta" },
    });
    expect(ok.disabled).toBe(false);
    fireEvent.click(ok);
    await waitFor(() =>
      expect(api.startOffboarding).toHaveBeenCalledWith("t-1"),
    );
    await waitFor(() => expect(onStarted).toHaveBeenCalled());
  });
});
