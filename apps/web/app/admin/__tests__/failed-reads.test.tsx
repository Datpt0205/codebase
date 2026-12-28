import type { ReactElement } from "react";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { UiProvider } from "@dw/ui";

// A list that could not be read is never drawn as an empty one (specs NT-01): "chưa có ai" would be read as the truth. Each page
// says the read failed and offers it again; the second read fills the list.

vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    isPlatformOperator: true,
    principalId: "u-0",
    roles: [],
    hasScope: () => true,
    hasRole: () => false,
    active: { workspaceId: "w-1" },
  }),
}));
const tab = vi.hoisted(() => ({ query: "" }));
vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(tab.query),
  usePathname: () => "/platform",
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
}));
const reads = vi.hoisted(() => ({}) as Record<string, () => Promise<unknown>>);
vi.mock("../../../lib/session", () => ({
  apiClient: () =>
    new Proxy(
      {},
      { get: (_, name: string) => reads[name] ?? (() => Promise.resolve([])) },
    ),
}));

import BackgroundFailuresPage from "../background-failures/page";
import HierarchyPage from "../hierarchy/page";
import WorkspacesPage from "../workspaces/page";
import PlatformPage from "../../platform/page";
import { MembersManager } from "../../../components/admin/members-manager";

afterEach(() => {
  cleanup();
  for (const name of Object.keys(reads)) delete reads[name];
  tab.query = "";
});

const CASES: [
  read: string,
  page: ReactElement,
  empty: string,
  row: object,
  shown: string,
  query?: string,
][] = [
  [
    "listAdminWorkspaces",
    <WorkspacesPage key="w" />,
    "Chưa có không gian làm việc nào",
    {
      workspace_id: "w-2",
      name: "Vận hành",
      slug: "van-hanh",
      member_count: 1,
      archived: false,
    },
    "Vận hành",
  ],
  [
    "listHierarchy",
    <HierarchyPage key="h" />,
    "Chưa có thành viên",
    {
      user_id: "u-1",
      display_name: "Lan Phạm",
      role_keys: [],
      manager_user_id: null,
    },
    "Lan Phạm",
  ],
  [
    "listWorkspaceMembers",
    <MembersManager key="m" />,
    "Chưa có thành viên",
    {
      user_id: "u-1",
      display_name: "Lan Phạm",
      email: "lan@x.vn",
      role_keys: [],
      permission_set_keys: [],
    },
    "Lan Phạm",
  ],
  [
    "listBackgroundFailures",
    <BackgroundFailuresPage key="b" />,
    "Không có việc nền nào đang dừng.",
    {
      id: "e-1",
      event_type: "sales.catalog.imported",
      occurred_at: "2026-10-29T02:00:00Z",
      attempts: 5,
      error_kind: "X",
    },
    "sales.catalog.imported",
  ],
  [
    "listTenants",
    <PlatformPage key="p" />,
    "Chưa có công ty nào",
    {
      id: "t-1",
      slug: "alpha",
      name: "Alpha",
      status: "active",
      plan_id: "basic",
      workspace_count: 1,
      member_count: 1,
      created_at: "2026-12-01T00:00:00Z",
    },
    "Alpha",
  ],
  [
    "listOperators",
    <PlatformPage key="o" />,
    "Chưa có người vận hành",
    {
      user_id: "u-9",
      email: "minh@x.vn",
      display_name: "Minh Vận Hành",
      note: null,
      created_at: "2026-12-01T00:00:00Z",
    },
    "Minh Vận Hành",
    "tab=operators",
  ],
];

it.each(CASES)(
  "%s: a failed read is an error with a retry, never an empty list",
  async (read, page, empty, row, shown, query = "") => {
    tab.query = query;
    reads.getServedWorkspace = () => Promise.resolve(null);
    const answer = vi
      .fn()
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValue([row]);
    reads[read] = answer;
    render(<UiProvider>{page}</UiProvider>);
    const [retry] = await screen.findAllByText("Thử lại");
    expect(screen.queryByText(empty)).toBeNull();

    fireEvent.click(retry!.closest("button")!);
    await waitFor(() => expect(answer).toHaveBeenCalledTimes(2));
    expect((await screen.findAllByText(shown)).length).toBeGreaterThan(0);
    expect(screen.queryByText("Thử lại")).toBeNull();
  },
  30_000,
);
