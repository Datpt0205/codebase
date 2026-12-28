import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@dw/api-client";
import type { Mailbox } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

// the admin's page of each mailbox, inbound and outbound.

const ADMIN = "platform.members.write";
const scopes = vi.hoisted(() => ({ held: [] as string[] }));
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    hasScope: (scope: string) => scopes.held.includes(scope),
  }),
}));

const lan: Mailbox = {
  user_id: "u-lan",
  display_name: "Nguyễn Thị Lan",
  mailbox: "lan@acme.example",
  read_by: ["sales"],
  watched_since: "2026-11-20T01:00:00Z",
  // 09:00 on the 26th in Vietnam.
  last_mail_at: "2026-11-26T02:00:00Z",
  quiet_since: "2026-11-27T05:00:00Z",
  outbox_connected: false,
  sends: [
    {
      context: "sales",
      last_sent_at: "2026-11-25T03:30:00Z",
      last_failed_at: "2026-11-27T04:00:00Z",
      last_failed: "not_connected",
    },
  ],
};
const mai: Mailbox = {
  user_id: "u-mai",
  display_name: "Trần Mai",
  mailbox: "mai@acme.example",
  read_by: ["sales"],
  watched_since: "2026-11-20T01:00:00Z",
  last_mail_at: "2026-11-27T06:15:00Z",
  quiet_since: null,
  outbox_connected: true,
  sends: [],
};
const vy: Mailbox = {
  ...mai,
  user_id: "u-vy",
  display_name: "Lê Vy",
  mailbox: "vy@acme.example",
  watched_since: null,
  last_mail_at: null,
  outbox_connected: null,
};
const api = vi.hoisted(() => ({ listAdminMailboxes: vi.fn() }));
vi.mock("../../../lib/session", () => ({ apiClient: () => api }));

import MailboxesPage from "../mailboxes/page";

function page() {
  render(
    <UiProvider>
      <MailboxesPage />
    </UiProvider>,
  );
}

async function row(name: string): Promise<HTMLElement> {
  const cell = await screen.findByText(name);
  const tr = cell.closest("tr");
  if (!tr) throw new Error(`no row for ${name}`);
  return tr;
}

beforeEach(() => {
  scopes.held = [ADMIN];
  api.listAdminMailboxes.mockResolvedValue([lan, mai, vy]);
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("mailboxes page", () => {
  it("is closed, and asks nothing, without the member-admin scope", () => {
    scopes.held = ["platform.members.read"];
    page();
    expect(screen.getByText(/Cần quyền quản trị thành viên/)).toBeTruthy();
    expect(api.listAdminMailboxes).not.toHaveBeenCalled();
  });

  it("says a quiet folder, the outbound folder not connected and the failed send, in Vietnam time", async () => {
    page();
    const r = within(await row("Nguyễn Thị Lan"));
    expect(r.getByText("lan@acme.example")).toBeTruthy();
    // The same worker reads the folder and sent from it.
    expect(r.getAllByText("sales")).toHaveLength(2);
    expect(r.getByText("Không có thư mới")).toBeTruthy();
    expect(r.getByText("Thư cuối 09:00 26/11/2026")).toBeTruthy();
    expect(r.getByText("Chưa nối")).toBeTruthy();
    expect(r.getByText("Gửi được 10:30 25/11/2026")).toBeTruthy();
    expect(
      r.getByText("Không gửi được 11:00 27/11/2026: chưa nối thư mục gửi"),
    ).toBeTruthy();
    expect(
      screen.getByRole("columnheader", { name: "Thư đến (giờ Việt Nam)" }),
    ).toBeTruthy();
    expect(screen.getByText("3 hộp thư · 1 không có thư mới")).toBeTruthy();
  });

  it("says a folder still receiving, and one not looked at yet as unknown", async () => {
    page();
    const m = within(await row("Trần Mai"));
    expect(m.getByText("Đang nhận thư")).toBeTruthy();
    expect(m.getByText("Đã nối")).toBeTruthy();
    expect(m.getByText("Chưa gửi thư nào")).toBeTruthy();
    const v = within(await row("Lê Vy"));
    expect(v.getByText("Chưa theo dõi")).toBeTruthy();
    expect(v.getByText("Chưa rõ")).toBeTruthy();
  });

  it("says a watched folder that never had mail since when", async () => {
    api.listAdminMailboxes.mockResolvedValue([
      { ...mai, last_mail_at: null, quiet_since: "2026-11-21T01:00:00Z" },
    ]);
    page();
    const m = within(await row("Trần Mai"));
    expect(m.getByText("Không có thư mới")).toBeTruthy();
    expect(m.getByText("Chưa có thư nào từ 08:00 20/11/2026")).toBeTruthy();
  });

  it("says when no DW reads anyone's mailbox here", async () => {
    api.listAdminMailboxes.mockResolvedValue([]);
    page();
    expect(
      await screen.findByText(
        "Chưa có DW nào đọc thư từ hộp thư của thành viên trong không gian làm việc này.",
      ),
    ).toBeTruthy();
  });

  it("draws the server's refusal as the region's state, with a retry for a failure", async () => {
    api.listAdminMailboxes.mockRejectedValue(
      new ApiError(500, {
        code: "internal",
        message: "Máy chủ đang bận.",
        details: {},
        request_id: "req-1",
      }),
    );
    page();
    expect(await screen.findByText(/Máy chủ đang bận/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Thử lại" })).toBeTruthy();
  });

  it("shows no subject, sender or body of any mail", async () => {
    page();
    await row("Nguyễn Thị Lan");
    expect(screen.queryByText(/Tiêu đề|Người gửi|Nội dung thư/)).toBeNull();
  });
});
