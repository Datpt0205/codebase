import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PushPreferences } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

const pushPreferences = vi.fn();
const setPushKind = vi.fn();
const setQuietHours = vi.fn();
const removeQuietHours = vi.fn();
vi.mock("../../lib/session", () => ({
  apiClient: () => ({
    pushPreferences,
    setPushKind,
    setQuietHours,
    removeQuietHours,
  }),
}));

import { DEFAULT_QUIET, NotificationChoices } from "../notification-choices";
import { REQUIRED_REASON } from "../../lib/notification-kinds/registry";

function prefs(overrides: Partial<PushPreferences> = {}): PushPreferences {
  return {
    kinds: [
      { code: "platform.approval.remind", push: true, required: "approval" },
      { code: "sales.case.assigned", push: true, required: null },
      { code: "made.up.kind", push: false, required: null },
    ],
    quiet: null,
    ...overrides,
  };
}

function draw() {
  render(
    <UiProvider>
      <NotificationChoices open />
    </UiProvider>,
  );
}

afterEach(() => {
  cleanup();
  for (const mock of [
    pushPreferences,
    setPushKind,
    setQuietHours,
    removeQuietHours,
  ])
    mock.mockReset();
});

describe("Thông báo: which kinds push, quiet hours", () => {
  it("words each kind, and shows a kind the web does not know by its code", async () => {
    pushPreferences.mockResolvedValue(prefs());
    draw();

    expect(
      await screen.findByRole("switch", { name: "sales.case.assigned" }),
    ).toBeTruthy();
    expect(screen.getByRole("switch", { name: "made.up.kind" })).toBeTruthy();
  });

  it("locks a required kind on, its reason reachable from a control", async () => {
    pushPreferences.mockResolvedValue(prefs());
    draw();

    const locked = (await screen.findByRole("switch", {
      name: "Nhắc việc cần duyệt",
    })) as HTMLButtonElement;
    expect(locked.disabled).toBe(true);
    expect(locked.getAttribute("aria-checked")).toBe("true");
    expect(
      screen.getByRole("button", {
        name: `Không tắt được: ${REQUIRED_REASON.approval}`,
      }),
    ).toBeTruthy();
    const free = screen.getByRole("switch", {
      name: "sales.case.assigned",
    }) as HTMLButtonElement;
    expect(free.disabled).toBe(false);
  });

  it("turns a kind off on the server and shows what the server then says", async () => {
    pushPreferences.mockResolvedValueOnce(prefs()).mockResolvedValueOnce(
      prefs({
        kinds: [{ code: "sales.case.assigned", push: false, required: null }],
      }),
    );
    setPushKind.mockResolvedValue(undefined);
    draw();

    fireEvent.click(
      await screen.findByRole("switch", { name: "sales.case.assigned" }),
    );

    await waitFor(() =>
      expect(setPushKind).toHaveBeenCalledWith("sales.case.assigned", false),
    );
    await waitFor(() =>
      expect(
        screen
          .getByRole("switch", { name: "sales.case.assigned" })
          .getAttribute("aria-checked"),
      ).toBe("false"),
    );
  });

  it("turns quiet hours on at 22:00 to 07:00 Vietnam time, and off", async () => {
    pushPreferences
      .mockResolvedValueOnce(prefs())
      .mockResolvedValueOnce(prefs({ quiet: DEFAULT_QUIET }))
      .mockResolvedValueOnce(prefs());
    setQuietHours.mockResolvedValue(undefined);
    removeQuietHours.mockResolvedValue(undefined);
    draw();

    fireEvent.click(await screen.findByRole("switch", { name: "Giờ im lặng" }));
    await waitFor(() =>
      expect(setQuietHours).toHaveBeenCalledWith({
        starts: "22:00",
        ends: "07:00",
        time_zone: "Asia/Ho_Chi_Minh",
      }),
    );
    expect(await screen.findByLabelText("Bắt đầu im lặng")).toBeTruthy();

    fireEvent.click(screen.getByRole("switch", { name: "Giờ im lặng" }));
    await waitFor(() => expect(removeQuietHours).toHaveBeenCalled());
  });

  it("says the server's refusal in words", async () => {
    pushPreferences.mockResolvedValue(prefs());
    setPushKind.mockRejectedValue(
      new Error("loại thông báo này không tắt được"),
    );
    draw();

    fireEvent.click(
      await screen.findByRole("switch", { name: "sales.case.assigned" }),
    );

    expect(
      await screen.findByText("loại thông báo này không tắt được"),
    ).toBeTruthy();
  });
});
