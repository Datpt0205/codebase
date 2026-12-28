import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// A workspace archived by mistake is brought back on the page (spec NT-02).

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({ hasScope: () => true, active: { workspaceId: "w-1" } }),
}));
const { restoreWorkspace, held } = vi.hoisted(() => ({
  restoreWorkspace: vi.fn(),
  held: { archived: true },
}));
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({
    listAdminWorkspaces: () =>
      Promise.resolve([
        {
          workspace_id: "w-1",
          slug: "main",
          name: "Chính",
          member_count: 2,
          archived: false,
        },
        {
          workspace_id: "w-2",
          slug: "tam",
          name: "Tạm",
          member_count: 3,
          archived: held.archived,
        },
      ]),
    restoreWorkspace,
  }),
}));

import WorkspacesPage from "../workspaces/page";

afterEach(cleanup);

it("brings an archived workspace back, and offers it on no other", async () => {
  restoreWorkspace.mockImplementation(() => {
    held.archived = false;
    return Promise.resolve();
  });
  render(
    <UiProvider>
      <WorkspacesPage />
    </UiProvider>,
  );
  await screen.findByText("Đã lưu trữ", {}, { timeout: 10_000 });
  const back = screen.getAllByRole("button", { name: "Mở lại" });
  expect(back).toHaveLength(1);
  fireEvent.click(back[0]!);
  await waitFor(() => expect(restoreWorkspace).toHaveBeenCalledWith("w-2"));
  await waitFor(() => expect(screen.queryByText("Đã lưu trữ")).toBeNull());
  expect(screen.queryByRole("button", { name: "Mở lại" })).toBeNull();
}, 30_000);
