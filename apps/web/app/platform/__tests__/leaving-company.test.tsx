import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// A company leaving or gone is neither locked nor unlocked (spec NT-02): the
// server refuses both, so its row offers neither.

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
const tenant = (id: string, name: string, status: string) => ({
  id,
  slug: id,
  name,
  status,
  plan_id: "professional",
  workspace_count: 1,
  member_count: 3,
  support_access: false,
  created_at: "2026-12-01T00:00:00Z",
});
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({
    listTenants: () =>
      Promise.resolve([
        tenant("t-1", "Đang làm", "active"),
        tenant("t-2", "Đang rời", "offboarding"),
        tenant("t-3", "Đã rời", "offboarded"),
        tenant("t-4", "Bị khóa", "locked"),
      ]),
    listOperators: () => Promise.resolve([]),
    listPlatformUsers: () => Promise.resolve([]),
    getServedWorkspace: () => Promise.resolve(null),
  }),
}));

import PlatformPage from "../page";

afterEach(cleanup);

it("offers no lock on a company that is leaving or has left", async () => {
  render(
    <UiProvider>
      <PlatformPage />
    </UiProvider>,
  );
  const row = async (name: string) =>
    within(
      (await screen.findByText(name, {}, { timeout: 10_000 })).closest(
        "tr",
      ) as HTMLElement,
    );
  expect((await row("Đang làm")).getByText("Khóa")).toBeTruthy();
  expect((await row("Bị khóa")).getByText("Mở khóa")).toBeTruthy();
  for (const name of ["Đang rời", "Đã rời"]) {
    expect((await row(name)).queryByText("Khóa")).toBeNull();
    expect((await row(name)).queryByText("Mở khóa")).toBeNull();
    expect((await row(name)).getByText("Tiến độ rời")).toBeTruthy();
  }
}, 30_000);
