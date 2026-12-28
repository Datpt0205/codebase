import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import type { Approval } from "@dw/contracts";
import { OFFLINE_REASON, UiProvider } from "@dw/ui";

const BOARD_SCOPE = "demo.approve.board";
// An unlabelled scope reads as its code, in quotes.
const REASON = `Chỉ người có quyền "${BOARD_SCOPE}" được quyết yêu cầu này`;

// The cache behind the list is keyed by workspace, so each test gets its own.
let session: { workspaceId: string; scopes: string[]; admin?: boolean } = {
  workspaceId: "",
  scopes: [],
};
// As the real `hasScope` does, `platform_admin` passes every scope.
vi.mock("../../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    active: { workspaceId: session.workspaceId },
    hasScope: (scope: string) =>
      session.admin === true || session.scopes.includes(scope),
  }),
}));

const listApprovals = vi.fn();
const listDecidedApprovals = vi.fn(() =>
  Promise.resolve({ items: [] as Approval[], next_cursor: null }),
);
const decideApproval = vi.fn();
vi.mock("../../../lib/session", () => ({
  apiClient: () => ({ listApprovals, listDecidedApprovals, decideApproval }),
}));

import ApprovalsPage from "../page";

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
  // An open antd Tooltip measures itself; jsdom has no ResizeObserver.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  cleanup();
  listApprovals.mockReset();
  decideApproval.mockReset();
});

function approval(overrides: Partial<Approval>): Approval {
  return {
    id: "8d6c1f8e-0000-4000-8000-000000000001",
    approval_type: "demo.action.approve",
    reason: "cần duyệt",
    status: "pending",
    run_id: null,
    payload: {},
    created_at: "2026-10-05T08:00:00Z",
    decided_at: null,
    requires_comment: false,
    required_scope: BOARD_SCOPE,
    can_decide: false,
    requested_by_me: false,
    refused_as_maker: false,
    nominee_name: null,
    nominated_to_me: false,
    hand_over_refusal: "not_a_decider",
    ...overrides,
  };
}

async function renderWith(scopes: string[], item: Approval, admin = false) {
  session = { workspaceId: crypto.randomUUID(), scopes, admin };
  listApprovals.mockResolvedValue({ items: [item], next_cursor: null });
  render(<ApprovalsPage />);
  return {
    approve: (await screen.findByRole("button", {
      name: /^Duyệt$/,
    })) as HTMLButtonElement,
    reject: screen.getByRole("button", {
      name: /^Từ chối$/,
    }) as HTMLButtonElement,
  };
}

describe("/approvals and what was decided lately", () => {
  it("lists it from its own read, and says so when that read fails", async () => {
    session = { workspaceId: crypto.randomUUID(), scopes: ["approvals.read"] };
    listApprovals.mockResolvedValue({ items: [], next_cursor: null });
    listDecidedApprovals.mockResolvedValueOnce({
      items: [
        approval({
          status: "approved",
          reason: "đã xong",
          decided_at: "2026-10-05T09:00:00Z",
        }),
      ],
      next_cursor: null,
    });
    render(<ApprovalsPage />);
    const card = (await screen.findByText("Quyết định gần đây")).closest(
      ".ant-card",
    ) as HTMLElement;
    expect(within(card).getByText("đã xong")).toBeTruthy();
    // Nothing waits, and the page says so beside what was decided.
    expect(screen.getByText("Không có yêu cầu nào chờ quyết")).toBeTruthy();

    cleanup();
    session = { workspaceId: crypto.randomUUID(), scopes: ["approvals.read"] };
    listDecidedApprovals.mockRejectedValueOnce(new Error("down"));
    render(
      <UiProvider>
        <ApprovalsPage />
      </UiProvider>,
    );
    const failed = (await screen.findByText("Quyết định gần đây")).closest(
      ".ant-card",
    ) as HTMLElement;
    expect(
      within(failed).getByRole("button", { name: /Thử lại/ }),
    ).toBeTruthy();
    expect(within(failed).queryByText("0 quyết định")).toBeNull();
  });
});

describe("/approvals and the stamped scope (ADR 0004)", () => {
  it("locks both decisions, with the reason in words, for a viewer without the scope", async () => {
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({}),
    );

    expect(approve.disabled).toBe(true);
    expect(reject.disabled).toBe(true);
    // Beside the buttons, so touch and keyboard users read it too.
    expect(screen.getByText(REASON)).toBeTruthy();

    // And in a tooltip on the (disabled) button's wrapper.
    fireEvent.mouseEnter(approve.parentElement as HTMLElement);
    const tooltip = await screen.findByRole("tooltip");
    expect(within(tooltip).getByText(REASON)).toBeTruthy();

    fireEvent.click(approve);
    expect(decideApproval).not.toHaveBeenCalled();
  });

  it("enables both for a viewer holding the stamped scope", async () => {
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide", BOARD_SCOPE],
      approval({ can_decide: true }),
    );

    expect(approve.disabled).toBe(false);
    expect(reject.disabled).toBe(false);
    expect(screen.queryByText(REASON)).toBeNull();
  });

  it("keeps withdraw open to the requester who lacks the scope", async () => {
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({ requested_by_me: true }),
    );

    expect(approve.disabled).toBe(true);
    expect(reject.disabled).toBe(false);
    expect(screen.getByText(/Bạn vẫn rút được yêu cầu của mình/)).toBeTruthy();
  });

  it("locks both, withdrawing too, for a maker the server refuses", async () => {
    // A strict type refuses its makers either decision; the server says so
    // in `refused_as_maker`, and withdrawing is refused with it.
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({
        required_scope: null,
        can_decide: true,
        requires_comment: true,
        requested_by_me: true,
        refused_as_maker: true,
      }),
    );

    // With the comment the strict type asks for typed, so the lock seen is
    // the maker's and not the missing comment's.
    fireEvent.change(screen.getByLabelText("Nhận xét (bắt buộc)"), {
      target: { value: "Đồng ý" },
    });
    expect(approve.disabled).toBe(true);
    expect(reject.disabled).toBe(true);
    const why = "Bạn đã tạo yêu cầu này nên không tự quyết được (tách nhiệm).";
    expect(screen.getByText(why)).toBeTruthy();
    expect(screen.queryByText(/Bạn vẫn rút được/)).toBeNull();
    for (const button of [approve, reject]) {
      fireEvent.mouseEnter(button.parentElement as HTMLElement);
      await waitFor(() =>
        expect(
          screen
            .getAllByRole("tooltip")
            .some((tip) => within(tip).queryByText(why) !== null),
        ).toBe(true),
      );
      fireEvent.mouseLeave(button.parentElement as HTMLElement);
    }
    fireEvent.click(approve);
    fireEvent.click(reject);
    expect(decideApproval).not.toHaveBeenCalled();
  });

  it("changes nothing for an approval with no stamp", async () => {
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({ required_scope: null, can_decide: true }),
    );

    expect(approve.disabled).toBe(false);
    expect(reject.disabled).toBe(false);
    expect(screen.queryByText(/Chỉ người có quyền/)).toBeNull();
  });

  it("reads the server's answer, not the approval type", async () => {
    // Same type as the locked case above; only the server's answer differs.
    const { approve } = await renderWith(
      ["approvals.read", "approvals.decide", "demo.approve.finance"],
      approval({
        required_scope: "demo.approve.finance",
        can_decide: true,
      }),
    );

    expect(approve.disabled).toBe(false);
  });

  it("locks both for platform_admin without the stamped scope", async () => {
    // The session's `hasScope` passes an admin on every scope, the stamp
    // included; the server does not, and the page follows the server.
    const { approve, reject } = await renderWith([], approval({}), true);

    expect(approve.disabled).toBe(true);
    expect(reject.disabled).toBe(true);
    expect(screen.getByText(REASON)).toBeTruthy();
    fireEvent.click(approve);
    expect(decideApproval).not.toHaveBeenCalled();
  });
});

describe("/approvals sends one Idempotency-Key per press (ui-quality.md section 3)", () => {
  async function pressApprove() {
    const approve = await screen.findByRole("button", { name: /^Duyệt$/ });
    // A loading button drops clicks: press once the last decision settled.
    await waitFor(() => expect(approve.className).not.toContain("loading"));
    fireEvent.click(approve);
  }

  function keyOfCall(n: number): string {
    return decideApproval.mock.calls[n]![2] as string;
  }

  it("reuses the key on a retry of the same decision, and mints a new one after it lands", async () => {
    const item = approval({ required_scope: null, can_decide: true });
    decideApproval
      .mockRejectedValueOnce(new Error("mất mạng"))
      .mockResolvedValueOnce({ ...item, status: "approved" })
      .mockResolvedValueOnce({ ...item, status: "approved" });
    await renderWith(["approvals.read", "approvals.decide"], item);

    await pressApprove();
    await screen.findByText("mất mạng");
    await pressApprove();
    await waitFor(() => expect(decideApproval).toHaveBeenCalledTimes(2));
    expect(keyOfCall(0)).toMatch(/^[0-9a-f-]{36}$/);
    expect(keyOfCall(1)).toBe(keyOfCall(0));

    await pressApprove();
    await waitFor(() => expect(decideApproval).toHaveBeenCalledTimes(3));
    expect(keyOfCall(2)).not.toBe(keyOfCall(0));
  });

  it("mints a new key once the comment is edited after a failure", async () => {
    const item = approval({ required_scope: null, can_decide: true });
    decideApproval
      .mockRejectedValueOnce(new Error("mất mạng"))
      .mockResolvedValueOnce({ ...item, status: "approved" });
    await renderWith(["approvals.read", "approvals.decide"], item);

    await pressApprove();
    await screen.findByText("mất mạng");
    fireEvent.change(screen.getByLabelText("Nhận xét (không bắt buộc)"), {
      target: { value: "đã xem lại" },
    });
    await pressApprove();
    await waitFor(() => expect(decideApproval).toHaveBeenCalledTimes(2));
    expect(decideApproval.mock.calls[1]![1]).toEqual({
      approve: true,
      comment: "đã xem lại",
    });
    expect(keyOfCall(1)).not.toBe(keyOfCall(0));
  });
});

describe("/approvals while the browser is offline (ui-quality.md section 4)", () => {
  it("disables both decisions with the offline reason and sends nothing", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(
      window.navigator,
      "onLine",
    );
    Object.defineProperty(window.navigator, "onLine", {
      configurable: true,
      get: () => false,
    });
    try {
      const { approve, reject } = await renderWith(
        ["approvals.read", "approvals.decide"],
        approval({ required_scope: null, can_decide: true }),
      );
      expect(approve.disabled).toBe(true);
      expect(reject.disabled).toBe(true);
      fireEvent.mouseEnter(approve.parentElement as HTMLElement);
      const tooltip = await screen.findByRole("tooltip");
      expect(within(tooltip).getByText(OFFLINE_REASON)).toBeTruthy();
      fireEvent.click(approve);
      expect(decideApproval).not.toHaveBeenCalled();
    } finally {
      if (descriptor)
        Object.defineProperty(window.navigator, "onLine", descriptor);
      else delete (window.navigator as { onLine?: boolean }).onLine;
    }
  });
});

describe("/approvals on a phone", () => {
  // The stub every other test runs under: no width measured.
  let unmeasured: typeof window.matchMedia;
  beforeAll(() => {
    unmeasured = window.matchMedia;
  });
  afterEach(() => {
    window.matchMedia = unmeasured;
  });

  /** A viewport `width` px wide: each of antd's `min-width`/`max-width`
   * queries answers as a browser that wide would, so the desk has `sm` and
   * `md` matching, not merely nothing measured. */
  function atWidth(width: number) {
    window.matchMedia = ((query: string) => {
      const min = /min-width:\s*([\d.]+)px/.exec(query);
      const max = /max-width:\s*([\d.]+)px/.exec(query);
      return {
        matches:
          (min === null || width >= Number(min[1])) &&
          (max === null || width <= Number(max[1])),
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      };
    }) as typeof window.matchMedia;
  }

  it("draws both decisions as large touch targets below md", async () => {
    atWidth(390);
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({ required_scope: null, can_decide: true }),
    );
    expect(approve.className).toContain("ant-btn-lg");
    expect(reject.className).toContain("ant-btn-lg");
  });

  it("keeps the desk's default size from md up", async () => {
    atWidth(1280);
    const { approve, reject } = await renderWith(
      ["approvals.read", "approvals.decide"],
      approval({ required_scope: null, can_decide: true }),
    );
    expect(approve.className).not.toContain("ant-btn-lg");
    expect(reject.className).not.toContain("ant-btn-lg");
  });

  /** An approval decided in its own inbox (a DWA layout version): its one
   * primary action is the link there. */
  async function inboxLink(): Promise<HTMLElement> {
    session = {
      workspaceId: crypto.randomUUID(),
      scopes: ["approvals.read", "approvals.decide"],
    };
    listApprovals.mockResolvedValue({
      items: [approval({ approval_type: "sales.layout", can_decide: true })],
      next_cursor: null,
    });
    render(<ApprovalsPage />);
    return screen.findByRole("link", { name: /Mở hồ sơ để quyết định/ });
  }

  it("draws the link to an approval's own inbox large below md", async () => {
    atWidth(390);
    const link = await inboxLink();
    expect(link.getAttribute("href")).toBe("/sales/layouts");
    expect(link.className).toContain("ant-btn-lg");
  });

  it("keeps that link at the desk's default size from md up", async () => {
    atWidth(1280);
    const link = await inboxLink();
    expect(link.className).not.toContain("ant-btn-lg");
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
