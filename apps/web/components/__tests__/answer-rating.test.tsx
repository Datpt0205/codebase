import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AssistantChat,
  UiProvider,
  type AnswerRating,
  type ChatTurn,
  type RateHandler,
} from "@dw/ui";

afterEach(cleanup);

function turn(rating: AnswerRating | null = null): ChatTurn {
  return {
    key: "3",
    question: "Tôi còn việc gì?",
    answer: "Bạn còn 2 việc.",
    byModel: false,
    steps: [],
    cites: [],
    rating,
  };
}

function draw({
  rating = null,
  onRate,
  blocked = null,
  pending = false,
}: {
  rating?: AnswerRating | null;
  onRate?: RateHandler;
  blocked?: string | null;
  pending?: boolean;
}) {
  render(
    <UiProvider>
      <AssistantChat
        worker="DWA"
        examples={[]}
        turns={[turn(rating)]}
        pending={pending}
        question=""
        onQuestion={vi.fn()}
        onAsk={vi.fn()}
        maxLength={500}
        blocked={blocked}
        onRate={onRate}
      />
    </UiProvider>,
  );
}

const useful = () => screen.getByRole("button", { name: "Hữu ích" });
const notRight = () => screen.getByRole("button", { name: "Chưa đúng" });

describe("rating an answer", () => {
  it("is not offered where the page keeps no rating", () => {
    draw({});
    expect(screen.queryByRole("button", { name: "Hữu ích" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Chưa đúng" })).toBeNull();
  });

  it("keeps a useful at once, by keyboard-reachable buttons, and shows the server's rating as pressed", async () => {
    const onRate = vi.fn<RateHandler>().mockResolvedValue({ done: null });
    draw({ onRate });
    expect(useful().getAttribute("aria-pressed")).toBe("false");
    expect(useful().tagName).toBe("BUTTON");
    fireEvent.click(useful());
    await waitFor(() =>
      expect(onRate).toHaveBeenCalledWith("3", "useful", null),
    );
    cleanup();
    draw({ onRate, rating: "useful" });
    expect(useful().getAttribute("aria-pressed")).toBe("true");
    expect(notRight().getAttribute("aria-pressed")).toBe("false");
  });

  it("opens a short note for a not-right and sends it with the rating", async () => {
    const onRate = vi.fn<RateHandler>().mockResolvedValue({ done: null });
    draw({ onRate });
    fireEvent.click(notRight());
    expect(onRate).not.toHaveBeenCalled();
    expect(notRight().getAttribute("aria-expanded")).toBe("true");
    const note = screen.getByRole("textbox", {
      name: "Chưa đúng ở đâu? (không bắt buộc)",
    });
    fireEvent.change(note, { target: { value: "  thiếu PO M04 " } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi góp ý" }));
    await waitFor(() =>
      expect(onRate).toHaveBeenCalledWith("3", "not_right", "thiếu PO M04"),
    );
    // Sent: the note closes.
    await waitFor(() =>
      expect(
        screen.queryByRole("textbox", {
          name: "Chưa đúng ở đâu? (không bắt buộc)",
        }),
      ).toBeNull(),
    );
  });

  it("sends an empty note as none, and a cancelled note sends nothing", async () => {
    const onRate = vi.fn<RateHandler>().mockResolvedValue({ done: null });
    draw({ onRate });
    fireEvent.click(notRight());
    fireEvent.click(screen.getByRole("button", { name: "Hủy" }));
    expect(onRate).not.toHaveBeenCalled();
    fireEvent.click(notRight());
    fireEvent.click(screen.getByRole("button", { name: "Gửi góp ý" }));
    await waitFor(() =>
      expect(onRate).toHaveBeenCalledWith("3", "not_right", null),
    );
  });

  it("is held while a rating is on its way: a second press sends nothing", async () => {
    let finish: (value: { done: null }) => void = () => undefined;
    const onRate = vi.fn<RateHandler>(
      () => new Promise((resolve) => (finish = resolve)),
    );
    draw({ onRate });
    fireEvent.click(useful());
    fireEvent.click(useful());
    expect(onRate).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(useful().hasAttribute("disabled")).toBe(true));
    expect(notRight().hasAttribute("disabled")).toBe(true);
    await act(async () => finish({ done: null }));
    await waitFor(() => expect(useful().hasAttribute("disabled")).toBe(false));
  });

  it("holds the note's send while a useful is on its way", async () => {
    let finish: (value: { done: null }) => void = () => undefined;
    const onRate = vi.fn<RateHandler>(
      () => new Promise((resolve) => (finish = resolve)),
    );
    draw({ onRate });
    fireEvent.click(notRight());
    fireEvent.click(useful());
    const send = screen.getByRole("button", { name: "Gửi góp ý" });
    await waitFor(() => expect(send.hasAttribute("disabled")).toBe(true));
    fireEvent.click(send);
    expect(onRate).toHaveBeenCalledTimes(1);
    await act(async () => finish({ done: null }));
  });

  it("shows the page's refusal and keeps the note typed", async () => {
    const onRate = vi
      .fn<RateHandler>()
      .mockResolvedValue({ error: "Không tìm thấy lượt hỏi này." });
    draw({ onRate });
    fireEvent.click(notRight());
    const note = screen.getByRole("textbox", {
      name: "Chưa đúng ở đâu? (không bắt buộc)",
    });
    fireEvent.change(note, { target: { value: "sai" } });
    fireEvent.click(screen.getByRole("button", { name: "Gửi góp ý" }));
    expect(
      await screen.findByText("Không tìm thấy lượt hỏi này."),
    ).toBeTruthy();
    expect(
      (
        screen.getByRole("textbox", {
          name: "Chưa đúng ở đâu? (không bắt buộc)",
        }) as HTMLTextAreaElement
      ).value,
    ).toBe("sai");
  });

  it("is disabled offline with the reason, and a press sends nothing", () => {
    const onRate = vi.fn<RateHandler>();
    draw({ onRate, blocked: "Đang mất kết nối." });
    expect(useful().hasAttribute("disabled")).toBe(true);
    expect(notRight().hasAttribute("disabled")).toBe(true);
    fireEvent.click(useful());
    expect(onRate).not.toHaveBeenCalled();
  });
});
