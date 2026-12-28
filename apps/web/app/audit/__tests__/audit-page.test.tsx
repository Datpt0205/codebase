import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { App } from "antd";
import type { AuditEvent } from "@dw/contracts";

let search = new URLSearchParams();
vi.mock("next/navigation", () => ({
  useSearchParams: () => search,
}));

// The cache behind the list is keyed by workspace, so each test gets its own.
let workspace = 0;
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({ active: { workspaceId: `ws-${workspace}` } }),
}));

const listAuditEvents = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ listAuditEvents }),
}));

import AuditPage from "../page";

const GRANT = "5b0e6c2a-0000-4000-8000-0000000000aa";

beforeAll(() => {
  // antd's responsive helpers ask for media queries jsdom does not implement.
  Object.defineProperty(window, "matchMedia", {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  });
});

afterEach(() => {
  cleanup();
  listAuditEvents.mockReset();
  search = new URLSearchParams();
});

function event(overrides: Partial<AuditEvent>): AuditEvent {
  return {
    actor_id: "11111111-0000-4000-8000-000000000001",
    actor_display_name: "Lan Phạm",
    actor_kind: "user",
    action: "approval.decided",
    resource_type: "approval",
    resource_id: "r-1",
    policy_decision: null,
    trace_id: null,
    occurred_at: "2026-10-12T03:00:00Z",
    details: {},
    ...overrides,
  };
}

function renderPage() {
  workspace += 1;
  return render(
    <App>
      <AuditPage />
    </App>,
  );
}

describe("the /audit page", () => {
  it("names the actor the server names, and marks the support team", async () => {
    listAuditEvents.mockResolvedValue({
      items: [
        event({}),
        event({
          actor_id: "22222222-0000-4000-8000-000000000002",
          actor_display_name: "Minh Hỗ Trợ",
          actor_kind: "support",
          action: "support.access",
          resource_id: GRANT,
          details: { support_grant_id: GRANT, code: "HT-7Q2K" },
        }),
      ],
      next_cursor: null,
    });
    renderPage();

    const support = (await screen.findByText("Minh Hỗ Trợ")).closest("tr");
    expect(support).not.toBeNull();
    expect(within(support!).getByText("Đội hỗ trợ")).toBeTruthy();
    const customer = screen.getByText("Lan Phạm").closest("tr");
    expect(within(customer!).queryByText("Đội hỗ trợ")).toBeNull();
    // The whole trail is asked for, with no grant filter.
    expect(listAuditEvents).toHaveBeenCalledWith({
      cursor: null,
      supportGrantId: undefined,
    });
    // A grant's row links to that grant's own trail.
    const link = within(support!).getByRole("link", {
      name: "Chỉ xem quyền hỗ trợ này",
    });
    expect(link.getAttribute("href")).toBe(`/audit?support_grant_id=${GRANT}`);
  });

  it("an actor with no name (a lane) shows its short id, not a blank", async () => {
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          actor_id: "99999999-aaaa-4000-8000-000000000009",
          actor_display_name: null,
        }),
      ],
      next_cursor: null,
    });
    renderPage();
    expect(await screen.findByText("99999999…")).toBeTruthy();
  });

  it("reads one grant's trail from the URL and names the filter", async () => {
    search = new URLSearchParams({ support_grant_id: GRANT });
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          actor_kind: "support",
          action: "support.access",
          details: { support_grant_id: GRANT, code: "HT-7Q2K" },
        }),
      ],
      next_cursor: null,
    });
    renderPage();

    expect(await screen.findByText("Quyền hỗ trợ HT-7Q2K")).toBeTruthy();
    expect(listAuditEvents).toHaveBeenCalledWith({
      cursor: null,
      supportGrantId: GRANT,
    });
    expect(
      screen.getByRole("link", { name: "Xóa bộ lọc" }).getAttribute("href"),
    ).toBe("/audit");
    // Inside the grant's own trail, no row offers the same filter again.
    expect(
      screen.queryByRole("link", { name: "Chỉ xem quyền hỗ trợ này" }),
    ).toBeNull();
  });
});

describe("finding a row by what the screen says", () => {
  const TYPED: [string, string][] = [
    ["the action's own words", "khóa tài khoản"],
    ["whoever did it", "LAN PHẠM"],
    ["the details", "vì lý do nghỉ"],
    ["the moment", "12/10/2026"],
  ];
  it.each(TYPED)("%s", async (_, typed) => {
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          action: "platform.login_account.locked",
          resource_id: "found",
          details: { reason: "Vì lý do nghỉ việc" },
        }),
        event({
          actor_display_name: "Minh Trần",
          occurred_at: "2026-10-20T03:00:00Z",
          resource_id: "other",
        }),
      ],
      next_cursor: null,
    });
    renderPage();
    expect(await screen.findByText("other")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Tìm trong nhật ký"), {
      target: { value: typed },
    });

    expect(screen.getByText("found")).toBeTruthy();
    expect(screen.queryByText("other")).toBeNull();
  });
});

describe("the /audit page reads background lanes and long ids", () => {
  it("names a lane the page does not know by its code, shortens a long id and drops empty details", async () => {
    const id = `eml-${"4e77a96d".repeat(8)}`;
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          actor_id: "12b9c363-0000-5000-8000-000000000003",
          actor_display_name: null,
          actor_kind: "user",
          action: "sales.mail.stored",
          resource_type: "sales.message",
          resource_id: id,
          details: {
            actor: "system:sales_mail_drop",
            source: "a.eml",
            model: null,
          },
        }),
        event({
          actor_id: "99999999-0000-5000-8000-000000000009",
          actor_display_name: null,
          actor_kind: "user",
          details: { actor: "system:some_new_lane" },
        }),
      ],
      next_cursor: null,
    });
    renderPage();

    expect(await screen.findByText("Tác vụ nền (some_new_lane)")).toBeTruthy();
    expect(screen.getByText(`${id.slice(0, 16)}…`)).toBeTruthy();
    expect(screen.queryByText(id)).toBeNull();
    expect(screen.getByText("source: a.eml")).toBeTruthy();
    expect(screen.queryByText(/null/)).toBeNull();
  });

  it("names the mail-folder watch and what it told, not the fallbacks", async () => {
    listAuditEvents.mockResolvedValue({
      items: ["quiet", "back"].map((told) =>
        event({
          actor_id: "99999999-0000-5000-8000-000000000010",
          actor_display_name: null,
          actor_kind: "user",
          action: `platform.mail_folder.${told}`,
          resource_type: "mail_folder",
          resource_id: "lan@a.example",
          details: { actor: "system:mail_folder_watch" },
        }),
      ),
      next_cursor: null,
    });
    renderPage();

    expect(
      await screen.findByText("Báo hộp thư không có thư mới"),
    ).toBeTruthy();
    expect(screen.getByText("Báo hộp thư đã có thư lại")).toBeTruthy();
    expect(screen.getAllByText("Theo dõi thư mục thư")).toHaveLength(2);
    expect(screen.queryByText(/Tác vụ nền/)).toBeNull();
    expect(screen.queryByText("Hoạt động hệ thống")).toBeNull();
  });

  it("names the approval reminders and what they did, not the fallbacks", async () => {
    listAuditEvents.mockResolvedValue({
      items: ["reminded", "escalated"].map((told) =>
        event({
          actor_id: "99999999-0000-5000-8000-000000000011",
          actor_display_name: null,
          actor_kind: "user",
          action: `platform.approval.${told}`,
          resource_type: "approval_request",
          resource_id: "8d6c1f8e-0000-4000-8000-000000000001",
          details: { actor: "system:approval_followups", told: 2 },
        }),
      ),
      next_cursor: null,
    });
    renderPage();

    expect(await screen.findByText("Nhắc người quyết yêu cầu")).toBeTruthy();
    expect(screen.getByText("Báo lên yêu cầu chờ lâu")).toBeTruthy();
    expect(screen.getAllByText("Nhắc yêu cầu duyệt")).toHaveLength(2);
    expect(screen.queryByText(/Tác vụ nền/)).toBeNull();
    expect(screen.queryByText("Hoạt động hệ thống")).toBeNull();
  });

  it("says a file was read without a malware scan, by the deployment's decision", async () => {
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          actor_display_name: null,
          action: "sales.chat_file.ready",
          resource_type: "sales_chat_file",
          details: { actor: "system:sales_chat_files", malware_scan: "off" },
        }),
      ],
      next_cursor: null,
    });
    renderPage();

    expect(
      await screen.findByText("Không quét virus (tắt theo cấu hình)"),
    ).toBeTruthy();
    expect(screen.queryByText(/malware_scan/)).toBeNull();
  });

  it("names a hand-over of an approval", async () => {
    listAuditEvents.mockResolvedValue({
      items: [
        event({
          action: "approval.nominated",
          resource_type: "approval_request",
          details: { approval_type: "purchasing.request" },
        }),
      ],
      next_cursor: null,
    });
    renderPage();

    expect(await screen.findByText("Chuyển yêu cầu duyệt")).toBeTruthy();
    expect(screen.queryByText("approval.nominated")).toBeNull();
  });
});
