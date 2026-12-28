import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MemberGrant } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

// the members page's permission sets for a time.

const SLOW = 30_000;

vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({ principalId: "u-admin" }),
}));

const api = vi.hoisted(() => ({
  listMemberGrants: vi.fn(),
  listWorkspaceMembers: vi.fn(),
  listPermissionSets: vi.fn(),
  grantForATime: vi.fn(),
  revokeMemberGrant: vi.fn(),
}));
vi.mock("../../lib/session", () => ({ apiClient: () => api }));

import { TemporaryGrants } from "../admin/temporary-grants";

function grant(overrides: Partial<MemberGrant>): MemberGrant {
  return {
    id: "g-1",
    grantee: { user_id: "u-binh", display_name: "Lê Văn Bình" },
    permission_set_key: "quote_approver",
    permission_set_name: "Duyệt báo giá",
    valid_from: "2026-12-01T01:00:00Z",
    valid_until: "2026-12-05T10:00:00Z",
    on_behalf_of: { user_id: "u-an", display_name: "Trần An" },
    reason: "Chị An nghỉ phép",
    granted_by: { user_id: "u-admin", display_name: "Quản trị" },
    created_at: "2026-11-30T03:00:00Z",
    revoked_at: null,
    state: "active",
    ...overrides,
  };
}

function member(id: string, name: string, service = false) {
  return {
    user_id: id,
    display_name: name,
    email: null,
    role_keys: ["member"],
    department: "general",
    permission_set_keys: [],
    service,
  };
}

beforeEach(() => {
  api.listMemberGrants.mockResolvedValue([
    grant({}),
    grant({ id: "g-2", state: "revoked", revoked_at: "2026-11-30T05:00:00Z" }),
  ]);
  api.listWorkspaceMembers.mockResolvedValue([
    member("u-admin", "Quản trị"),
    member("u-binh", "Lê Văn Bình"),
    member("u-svc", "DWA (tài khoản dịch vụ)", true),
  ]);
  api.listPermissionSets.mockResolvedValue([
    {
      key: "quote_approver",
      name: "Duyệt báo giá",
      scopes: ["sales.quote.approve"],
    },
  ]);
  api.revokeMemberGrant.mockResolvedValue(undefined);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function show() {
  render(
    <UiProvider>
      <TemporaryGrants />
    </UiProvider>,
  );
}

describe("permission sets for a time", () => {
  it(
    "lists each grant with its dates in Vietnam and its state in words",
    async () => {
      show();
      const table = await screen.findByRole("table");
      await within(table).findAllByText("Trần An");
      const text = table.textContent ?? "";
      expect(text).toContain("Từ – đến (giờ Việt Nam)");
      expect(text).toContain("08:00 01/12/2026 – 17:00 05/12/2026");
      expect(text).toContain("Đang hiệu lực");
      expect(text).toContain("Đã thu hồi");
      // Only the open grant can be revoked.
      expect(
        within(table).getAllByRole("button", { name: /^Thu hồi quyền tạm/ }),
      ).toHaveLength(1);
    },
    SLOW,
  );

  it(
    "revokes after a confirmation naming the grant",
    async () => {
      show();
      fireEvent.click(
        await screen.findByRole("button", {
          name: "Thu hồi quyền tạm của Lê Văn Bình",
        }),
      );
      const dialog = await screen.findByRole("dialog");
      expect(dialog.textContent).toContain(
        'Thu hồi quyền tạm "Duyệt báo giá" của Lê Văn Bình?',
      );
      fireEvent.click(within(dialog).getByRole("button", { name: "Thu hồi" }));
      await waitFor(() =>
        expect(api.revokeMemberGrant).toHaveBeenCalledWith(
          "g-1",
          expect.any(String),
        ),
      );
    },
    SLOW,
  );

  it(
    "says when nothing was granted yet, and never offers the admin to themselves",
    async () => {
      api.listMemberGrants.mockResolvedValue([]);
      show();
      expect(await screen.findByText("Chưa cấp quyền tạm nào.")).toBeTruthy();
      fireEvent.mouseDown(screen.getByRole("combobox", { name: "Người nhận" }));
      await screen.findByTitle("Lê Văn Bình");
      expect(screen.queryByTitle("Quản trị")).toBeNull();
      expect(screen.queryByTitle("DWA (tài khoản dịch vụ)")).toBeNull();
    },
    SLOW,
  );
});
