import {
  act,
  cleanup,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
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
    // The page decides now (Indigo), as the "Duyệt" list does.
    hasScope: (scope: string) => scope === "approvals.decide",
  }),
}));

const getApproval = vi.fn();
const listApprovalNotices = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ getApproval, listApprovalNotices }),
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
  listApprovalNotices.mockReset();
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
    refused_as_maker: false,
    nominee_name: null,
    nominated_to_me: false,
    hand_over_refusal: "not_a_decider",
    ...overrides,
  };
}

describe("an approval's page", () => {
  beforeEach(() => {
    listApprovalNotices.mockResolvedValue([]);
  });

  it("shows what is being approved and decides it on this page (Indigo)", async () => {
    window.innerWidth = 320;
    getApproval.mockResolvedValue(approval());
    render(<ApprovalPage />);

    expect(await screen.findByText(/Phát hành đơn 007/)).toBeTruthy();
    expect(getApproval).toHaveBeenCalledWith(APPROVAL_ID);
    const decision = screen.getByText("Quyết định").closest(".ant-card")!;
    expect(within(decision as HTMLElement).getByText("Từ chối")).toBeTruthy();
    // No machine code on the page itself: the type is in the closed trace.
    expect(screen.queryByText("purchasing.order.release")).toBeNull();
  });

  it("links a type its context decides on its own page there, and offers no decision here", async () => {
    getApproval.mockResolvedValue(
      approval({
        approval_type: "sales.quote",
        payload: {
          case_kind: "quote",
          case_id: "6f1c2a40-0d3e-4b8a-9f55-1c2d3e4f5a6b",
        },
      }),
    );
    render(<ApprovalPage />);
    const open = await screen.findByRole("link", {
      name: /Mở hồ sơ để quyết định/,
    });
    expect(open.getAttribute("href")).toBe(
      "/sales/quotes/6f1c2a40-0d3e-4b8a-9f55-1c2d3e4f5a6b",
    );
    expect(screen.queryByText("Từ chối")).toBeNull();
  });

  it("decides nothing once decided, and offers nothing to decide", async () => {
    getApproval.mockResolvedValue(
      approval({ status: "approved", decided_at: "2026-10-07T03:00:00Z" }),
    );
    render(<ApprovalPage />);
    expect(await screen.findByText(/Phát hành đơn 007/)).toBeTruthy();
    expect(screen.queryByText("Quyết định")).toBeNull();
    expect(screen.getByText("Quyết lúc")).toBeTruthy();
  });

  it("asks whose turn it is only while the approval is pending", async () => {
    getApproval.mockResolvedValue(approval());
    render(<ApprovalPage />);
    expect(await screen.findByText("Đến lượt ai")).toBeTruthy();
    cleanup();

    getApproval.mockResolvedValue(
      approval({
        status: "approved",
        decided_at: "2026-10-07T04:00:00Z",
        hand_over_refusal: "decided",
      }),
    );
    render(<ApprovalPage />);

    expect(await screen.findByText(/Phát hành đơn 007/)).toBeTruthy();
    expect(screen.queryByText("Đến lượt ai")).toBeNull();
    expect(screen.queryByRole("button", { name: /Chuyển cho/ })).toBeNull();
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
        /không thuộc không gian làm việc nào của bạn|Không tìm thấy/,
      ),
    ).toBeTruthy();
    expect(getApproval).not.toHaveBeenCalled();
  });

  it("lists who was reminded and who it was taken up to, by stage and time", async () => {
    getApproval.mockResolvedValue(approval());
    listApprovalNotices.mockResolvedValue([
      {
        stage: "remind",
        recipient_name: "Khoa",
        told_at: "2026-11-24T02:00:00Z",
      },
      {
        stage: "remind",
        recipient_name: "Dung",
        told_at: "2026-11-24T02:00:00Z",
      },
      {
        stage: "escalate",
        recipient_name: "Bình",
        told_at: "2026-11-25T01:00:00Z",
      },
    ]);
    render(<ApprovalPage />);

    expect(
      await screen.findByText(
        "Đã nhắc: Khoa, Dung lúc 09:00 24/11/2026 (giờ Việt Nam).",
      ),
    ).toBeTruthy();
    expect(
      screen.getByText("Đã báo lên: Bình lúc 08:00 25/11/2026 (giờ Việt Nam)."),
    ).toBeTruthy();
    expect(listApprovalNotices).toHaveBeenCalledWith(APPROVAL_ID);
  });

  it("says nobody was reminded yet when nobody was", async () => {
    getApproval.mockResolvedValue(approval());
    render(<ApprovalPage />);

    expect(await screen.findByText("Chưa nhắc ai.")).toBeTruthy();
  });

  it("says why the list could not be read, and offers to try again", async () => {
    getApproval.mockResolvedValue(approval());
    listApprovalNotices.mockRejectedValue(new Error("Máy chủ không trả lời."));
    render(<ApprovalPage />);

    expect(await screen.findByText(/Máy chủ không trả lời/)).toBeTruthy();
    expect(screen.queryByText("Chưa nhắc ai.")).toBeNull();
  });
});

// This repository ships no context; one invented host decides in its own inbox.
vi.mock("../../../lib/approvals/registry", async (original) => {
  const actual =
    await original<typeof import("../../../lib/approvals/registry")>();
  return {
    ...actual,
    approvalInbox: (approval: Approval) =>
      approval.approval_type.startsWith("sales.")
        ? actual.inboxFor(
            [
              {
                prefix: "sales.",
                inbox: {
                  label: "Mở hồ sơ để quyết định",
                  href: ({ payload }) =>
                    payload.case_id
                      ? `/sales/quotes/${payload.case_id}`
                      : "/sales/layouts",
                },
              },
            ],
            approval,
          )
        : actual.approvalInbox(approval),
  };
});
