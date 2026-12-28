import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// The switch an operator turns for one company (spec NT-16): before it, only
// a hand on the database could, and the customer's page told them to ask.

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
const { setSupportAccess, held } = vi.hoisted(() => ({
  setSupportAccess: vi.fn(),
  held: { on: false },
}));
const company = (id: string, name: string, status: string, on: boolean) => ({
  id,
  slug: id,
  name,
  status,
  plan_id: "professional",
  workspace_count: 1,
  member_count: 3,
  created_at: "2026-12-01T00:00:00Z",
  support_access: on,
});
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({
    listTenants: () =>
      Promise.resolve([
        company("t-1", "Cáp Mẫu", "active", held.on),
        company("t-2", "Đang rời", "offboarding", false),
      ]),
    listOperators: () => Promise.resolve([]),
    listPlatformUsers: () => Promise.resolve([]),
    getServedWorkspace: () => Promise.resolve(null),
    setSupportAccess,
  }),
}));

import PlatformPage from "../page";

afterEach(cleanup);

it("turns support on for one company once the operator confirms", async () => {
  setSupportAccess.mockImplementation((_id: string, on: boolean) => {
    held.on = on;
    return Promise.resolve();
  });
  render(
    <UiProvider>
      <PlatformPage />
    </UiProvider>,
  );
  const row = "Quyền hỗ trợ của Cáp Mẫu";
  const toggle = await screen.findByRole(
    "switch",
    { name: row },
    { timeout: 10_000 },
  );
  expect(toggle.getAttribute("aria-checked")).toBe("false");
  expect(
    screen.queryByRole("switch", { name: "Quyền hỗ trợ của Đang rời" }),
  ).toBeNull();

  fireEvent.click(toggle);
  expect(setSupportAccess).not.toHaveBeenCalled();
  fireEvent.click(await screen.findByRole("button", { name: "Bật" }));
  await waitFor(() =>
    expect(setSupportAccess).toHaveBeenCalledWith("t-1", true),
  );
  await waitFor(() =>
    expect(
      screen.getByRole("switch", { name: row }).getAttribute("aria-checked"),
    ).toBe("true"),
  );
}, 30_000);
