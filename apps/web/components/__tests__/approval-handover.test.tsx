import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Approval } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

const listApprovalCandidates = vi.fn();
const nominateApproval = vi.fn();
vi.mock("../../lib/session", () => ({
  apiClient: () => ({ listApprovalCandidates, nominateApproval }),
}));

import { ApprovalHandover, HAND_OVER_REFUSAL } from "../approval-handover";

const ID = "8d6c1f8e-0000-4000-8000-000000000001";
const DUNG = "8d6c1f8e-0000-4000-8000-0000000000d2";

function approval(overrides: Partial<Approval> = {}): Approval {
  return {
    id: ID,
    approval_type: "purchasing.request",
    reason: "Duyệt PR-0042",
    status: "pending",
    run_id: null,
    payload: {},
    created_at: "2026-11-28T02:00:00Z",
    decided_at: null,
    requires_comment: true,
    required_scope: "purchasing.request.approve",
    can_decide: true,
    requested_by_me: false,
    refused_as_maker: false,
    nominee_name: null,
    nominated_to_me: false,
    hand_over_refusal: null,
    ...overrides,
  };
}

function draw(item: Approval) {
  const onHanded = vi.fn();
  render(
    <UiProvider>
      <ApprovalHandover approval={item} onHanded={onHanded} />
    </UiProvider>,
  );
  return onHanded;
}

function trigger() {
  return screen.getByRole("button", {
    name: /Chuyển cho/,
  }) as HTMLButtonElement;
}

afterEach(() => {
  cleanup();
  listApprovalCandidates.mockReset();
  nominateApproval.mockReset();
});

describe("Chuyển cho…", () => {
  it.each([
    ["type_not_handed_over" as const],
    ["not_a_decider" as const],
    ["maker" as const],
  ])(
    "is disabled with the server's reason in its tooltip only: %s",
    async (refusal) => {
      draw(approval({ hand_over_refusal: refusal }));

      expect(trigger().disabled).toBe(true);
      // Not printed beside the button: the inbox repeats it on every card.
      expect(screen.queryByText(HAND_OVER_REFUSAL[refusal])).toBeNull();
      fireEvent.mouseEnter(trigger().parentElement as HTMLElement);
      expect(await screen.findByText(HAND_OVER_REFUSAL[refusal])).toBeTruthy();
      fireEvent.click(trigger());
      expect(listApprovalCandidates).not.toHaveBeenCalled();
    },
  );

  it("names whose turn it is, and that anyone with the right still decides", () => {
    draw(approval({ nominee_name: "Dũng" }));
    expect(
      screen.getByText(
        "Đến lượt Dũng quyết. Người khác có quyền vẫn quyết được.",
      ),
    ).toBeTruthy();
    cleanup();
    draw(approval({ nominee_name: "Khoa", nominated_to_me: true }));
    expect(screen.getByText("Đã chuyển cho bạn quyết.")).toBeTruthy();
  });

  it("hands it to the colleague chosen among the server's candidates", async () => {
    listApprovalCandidates.mockResolvedValue([{ user_id: DUNG, name: "Dũng" }]);
    const handed = approval({ nominee_name: "Dũng" });
    nominateApproval.mockResolvedValue(handed);
    const onHanded = draw(approval());

    fireEvent.click(trigger());
    const select = await screen.findByRole("combobox", { name: "Chuyển cho" });
    expect(listApprovalCandidates).toHaveBeenCalledWith(ID);
    const send = screen.getByRole("button", {
      name: "Chuyển",
    }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    fireEvent.mouseDown(select);
    fireEvent.click(await screen.findByText("Dũng"));
    fireEvent.click(send);

    await waitFor(() => expect(onHanded).toHaveBeenCalledWith(handed));
    expect(nominateApproval).toHaveBeenCalledWith(ID, DUNG);
  });

  it("says the server's refusal when the hand-over is refused", async () => {
    listApprovalCandidates.mockRejectedValue(
      new Error("Tài khoản của bạn chưa được cấp quyền cho việc này."),
    );
    draw(approval());

    fireEvent.click(trigger());

    expect(
      await screen.findByText(
        "Tài khoản của bạn chưa được cấp quyền cho việc này.",
      ),
    ).toBeTruthy();
  });
});
