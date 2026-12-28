import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CaseFlow, UiProvider } from "@dw/ui";

/**
 * `CaseFlow` lays its steps out by its own width, not the window's (at 992 px with the chat docked, eight steps side by side stood one letter a
 * line, while the window still said "desktop"). jsdom has no layout, so the
 * card's width is stated here through `clientWidth`.
 */

const STEPS = [
  "Nhận yêu cầu",
  "Yêu cầu, gửi Design",
  "Báo giá, chào hàng",
  "Chốt giá",
  "Ghi báo giá lên ERP (DWA)",
  "Duyệt trên ERP",
  "Gửi khách",
  "Khách phản hồi",
].map((title) => ({ title, onOpen: () => {} }));

function widthIs(px: number) {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(px);
}

/** The window's `md` breakpoint matches (a desktop) or not (a phone). */
function windowIsDesktop(desktop: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: desktop,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList,
  );
}

function renderFlow() {
  return render(
    <UiProvider>
      <CaseFlow label="Bước" steps={STEPS} at={1} next="Gửi Design đánh giá." />
    </UiProvider>,
  );
}

const oneLine = () =>
  screen.queryByRole("button", { name: "Bước 2/8: Yêu cầu, gửi Design" });
const stepper = (container: HTMLElement) =>
  container.querySelector(".ant-steps");

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("CaseFlow measures its own card", () => {
  it("draws one line on a desktop window when the card is narrow (the docked chat)", () => {
    windowIsDesktop(true);
    widthIs(560);
    const { container } = renderFlow();
    expect(oneLine()).not.toBeNull();
    expect(stepper(container)).toBeNull();
  });

  it("says how far the case is, not the step's name twice, where its work is drawn under it", () => {
    windowIsDesktop(false);
    widthIs(360);
    render(
      <UiProvider>
        <CaseFlow label="Bước" steps={STEPS} at={1} />
      </UiProvider>,
    );
    expect(
      screen.getByRole("button", { name: "Đã xong 1/8 bước" }),
    ).toBeTruthy();
    expect(oneLine()).toBeNull();
    expect(screen.queryByText("Việc tiếp theo")).toBeNull();
  });

  it("puts each title under its mark", () => {
    windowIsDesktop(true);
    widthIs(700);
    const { container } = renderFlow();
    expect(oneLine()).toBeNull();
    expect(stepper(container)?.className).toMatch(/title-vertical/);
  });

  it("ticks a step done, and draws the others' own mark", () => {
    windowIsDesktop(true);
    widthIs(1100);
    const { container } = render(
      <UiProvider>
        <CaseFlow
          label="Bước"
          steps={STEPS.map((step, i) => ({ ...step, icon: <i>{`m${i}`}</i> }))}
          at={1}
        />
      </UiProvider>,
    );
    const marks = container.textContent!;
    expect(marks).not.toContain("m0");
    expect(marks).toContain("m1");
    expect(marks).toContain("m7");
  });

  it("draws the steps on a phone-sized window when its card is wide", () => {
    windowIsDesktop(false);
    widthIs(1100);
    const { container } = renderFlow();
    expect(stepper(container)).not.toBeNull();
  });

  it("follows the window's breakpoint while the card has no width yet", () => {
    windowIsDesktop(false);
    widthIs(0);
    const { container } = renderFlow();
    expect(oneLine()).not.toBeNull();
    expect(stepper(container)).toBeNull();
  });
});
