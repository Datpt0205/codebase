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
import { UiProvider } from "@dw/ui";

vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({
    hasScope: (scope: string) => scope === "approvals.decide",
  }),
}));
const decideApproval = vi.fn().mockResolvedValue({});
vi.mock("../../lib/session", () => ({
  apiClient: () => ({ decideApproval }),
}));

import { ApprovalDecision } from "../approval-decision";

beforeAll(() => {
  // An open antd Tooltip measures itself; jsdom has no ResizeObserver.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(() => {
  cleanup();
  decideApproval.mockClear();
});

function approval(overrides: Partial<Approval> = {}): Approval {
  return {
    id: "8d6c1f8e-0000-4000-8000-000000000002",
    approval_type: "purchasing.request",
    reason: "Duyệt DWB-1",
    status: "pending",
    run_id: null,
    payload: { case_id: "c-1", case_version: 2 },
    created_at: "2026-11-28T02:00:00Z",
    decided_at: null,
    requires_comment: true,
    required_scope: "purchasing.approve.tier3",
    can_decide: true,
    requested_by_me: false,
    refused_as_maker: false,
    nominee_name: null,
    nominated_to_me: false,
    hand_over_refusal: "not_a_decider",
    ...overrides,
  };
}

function draw(item: Approval) {
  const onDecided = vi.fn();
  render(
    <UiProvider>
      <ApprovalDecision
        approval={item}
        subjectVersion={2}
        what="yêu cầu DWB-1"
        onDecided={onDecided}
      />
    </UiProvider>,
  );
  return {
    onDecided,
    approve: screen.getByRole("button", {
      name: "Duyệt yêu cầu DWB-1",
    }) as HTMLButtonElement,
    reject: screen.getByRole("button", {
      name: "Từ chối yêu cầu DWB-1",
    }) as HTMLButtonElement,
  };
}

const type = (text: string) =>
  fireEvent.change(screen.getByLabelText("Nhận xét (bắt buộc)"), {
    target: { value: text },
  });

async function tooltipOf(button: HTMLButtonElement) {
  fireEvent.mouseEnter(button.parentElement as HTMLElement);
  return screen.findByRole("tooltip");
}

/**
 * DWB's purchasing pages decide through the platform's one decision
 * component: the case version the person was
 * shown goes with the decision, and a maker of a strict `purchasing.`
 * approval, whom `decide` refuses (409 maker_checker), is locked with the
 * reason even after typing the comment.
 */
describe("ApprovalDecision on a purchasing approval", () => {
  it("waits for the comment, then decides the version the person saw", async () => {
    const { approve, onDecided } = draw(approval());
    expect(approve.disabled).toBe(true);
    const tip = await tooltipOf(approve);
    expect(
      within(tip).getByText("Ghi nhận xét trước khi quyết định."),
    ).toBeTruthy();

    type("Đúng nhu cầu");
    expect(approve.disabled).toBe(false);
    fireEvent.click(approve);
    await waitFor(() => expect(onDecided).toHaveBeenCalled());
    expect(decideApproval).toHaveBeenCalledWith(
      "8d6c1f8e-0000-4000-8000-000000000002",
      { approve: true, comment: "Đúng nhu cầu", subject_version: 2 },
      expect.stringMatching(/^[0-9a-f-]{36}$/),
    );
  });

  it("locks a maker the server refuses, with the comment typed", async () => {
    const { approve, reject } = draw(
      approval({ requested_by_me: true, refused_as_maker: true }),
    );
    type("Đúng nhu cầu");

    expect(approve.disabled).toBe(true);
    expect(reject.disabled).toBe(true);
    const why = "Bạn đã tạo yêu cầu này nên không tự quyết được (tách nhiệm).";
    expect(screen.getByText(why)).toBeTruthy();
    expect(within(await tooltipOf(approve)).getByText(why)).toBeTruthy();
    fireEvent.click(approve);
    fireEvent.click(reject);
    expect(decideApproval).not.toHaveBeenCalled();
  });
});
