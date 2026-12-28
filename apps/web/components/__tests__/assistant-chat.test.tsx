import { useState } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AssistantChat,
  UiProvider,
  type ChatLive,
  type ChatTurn,
} from "@dw/ui";
import { liveAfter, NOTHING_YET } from "../../lib/chat-live";

afterEach(cleanup);

function draw(pending: boolean, live: ChatLive | null = null) {
  render(
    <UiProvider>
      <AssistantChat
        worker="DWB"
        examples={["Việc của tôi là gì?"]}
        turns={[]}
        pending={pending}
        live={live}
        question="PR-2611-030 tới đâu rồi?"
        onQuestion={vi.fn()}
        onAsk={vi.fn()}
        maxLength={500}
      />
    </UiProvider>,
  );
}

describe("the chat frame while a first question is answered", () => {
  it("shows the question asked and that the worker is answering", () => {
    draw(true);
    const list = screen.getByRole("list", { name: "Các lượt hỏi đáp" });
    expect(list.textContent).toContain("PR-2611-030 tới đâu rồi?");
    expect(screen.getByRole("status").textContent).toBe("DWB đang trả lời…");
    expect(screen.queryByText("Thử hỏi")).toBeNull();
  });

  it("welcomes with examples before anything is asked", () => {
    draw(false);
    expect(screen.getByText("Thử hỏi")).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });
});

describe("the chat frame as the answer comes", () => {
  it("says what the worker is doing, then the words so far", () => {
    draw(true, {
      steps: [{ key: "look", title: "Đang tra trong phạm vi bạn được xem" }],
      answer: "",
    });
    expect(screen.getByRole("status").textContent).toBe(
      "Đang tra trong phạm vi bạn được xem",
    );
    cleanup();
    draw(true, { steps: [], answer: "PR-2611-030 đang chờ" });
    expect(
      screen.getByRole("list", { name: "Các lượt hỏi đáp" }).textContent,
    ).toContain("PR-2611-030 đang chờ");
  });

  it("is busy while words arrive, so a screen reader waits for the answer", () => {
    draw(true, { steps: [], answer: "PR" });
    expect(
      screen
        .getByRole("list", { name: "Các lượt hỏi đáp" })
        .getAttribute("aria-busy"),
    ).toBe("true");
  });
});

describe("stopping an answer", () => {
  it("offers a stop while answering, and pressing it asks to stop", () => {
    const onStop = vi.fn();
    const { container } = render(
      <UiProvider>
        <AssistantChat
          worker="DWA"
          examples={[]}
          turns={[]}
          pending
          onStop={onStop}
          question="PO nào?"
          onQuestion={vi.fn()}
          onAsk={vi.fn()}
          maxLength={500}
        />
      </UiProvider>,
    );
    const stop = container.querySelector<HTMLButtonElement>(
      ".ant-sender-actions-btn",
    );
    expect(stop).not.toBeNull();
    fireEvent.click(stop!);
    expect(onStop).toHaveBeenCalledOnce();
  });
});

describe("a turn folded from its events", () => {
  it("adds words and steps, and a replace takes the words back", () => {
    const shown = [
      { event: "step", key: "read", title: "Đang đọc câu hỏi" },
      { event: "delta", text: "Hồ sơ " },
      { event: "delta", text: "đang " },
    ] as const;
    const live = shown.reduce(liveAfter, NOTHING_YET);
    expect(live.answer).toBe("Hồ sơ đang ");
    expect(live.steps.map((s) => s.key)).toEqual(["read"]);
    expect(
      liveAfter(live, { event: "replace", text: "Câu của code." }).answer,
    ).toBe("Câu của code.");
  });
});

describe("the next questions under the last answer", () => {
  const turn = (key: string, suggestions?: string[]) => ({
    key,
    question: `Câu ${key}`,
    answer: `Trả lời ${key}`,
    byModel: false,
    steps: [],
    cites: [],
    suggestions,
  });

  function drawTurns(props: Partial<Parameters<typeof AssistantChat>[0]> = {}) {
    const onAsk = vi.fn();
    const onQuestion = vi.fn();
    render(
      <UiProvider>
        <AssistantChat
          worker="DWA"
          examples={["Tôi còn việc gì?"]}
          turns={[
            turn("1", ["Câu cũ"]),
            turn("2", ["Tóm tắt chuỗi thư của hồ sơ này", "Duyệt giúp tôi"]),
          ]}
          question=""
          onQuestion={onQuestion}
          onAsk={onAsk}
          maxLength={500}
          {...props}
        />
      </UiProvider>,
    );
    return { onAsk, onQuestion };
  }

  it("offers the last answer's questions, never an earlier turn's", () => {
    drawTurns();
    expect(screen.getByText("Hỏi tiếp")).toBeTruthy();
    expect(screen.getByText("Duyệt giúp tôi")).toBeTruthy();
    expect(screen.queryByText("Câu cũ")).toBeNull();
    // Not the empty conversation's examples.
    expect(screen.queryByText("Thử hỏi")).toBeNull();
  });

  it("asks a question as written when it is pressed, and shows it asked", () => {
    const { onAsk, onQuestion } = drawTurns();
    fireEvent.click(screen.getByText("Duyệt giúp tôi"));
    expect(onAsk).toHaveBeenCalledWith("Duyệt giúp tôi", []);
    expect(onQuestion).toHaveBeenCalledWith("Duyệt giúp tôi");
  });

  it("offers none while an answer is coming", () => {
    drawTurns({ pending: true });
    expect(screen.queryByText("Hỏi tiếp")).toBeNull();
  });

  it("asks nothing offline, and puts nothing in the box", () => {
    const { onAsk, onQuestion } = drawTurns({ blocked: "Mất kết nối mạng" });
    fireEvent.click(screen.getByText("Duyệt giúp tôi"));
    expect(onAsk).not.toHaveBeenCalled();
    expect(onQuestion).not.toHaveBeenCalled();
  });
});

describe("the box once a question is sent", () => {
  /** A page that answers when told: "land" ends the answer, with a turn or
   * without one (stopped, refused). */
  function Page() {
    const [question, setQuestion] = useState("PO nào?");
    const [pending, setPending] = useState(false);
    const [turns, setTurns] = useState<ChatTurn[]>([]);
    const land = (answered: boolean) => {
      if (answered)
        setTurns([
          {
            key: "1",
            question: "PO nào?",
            answer: "PO VD-01",
            byModel: false,
            steps: [],
            cites: [],
          },
        ]);
      setPending(false);
    };
    return (
      <UiProvider>
        <AssistantChat
          worker="DWA"
          examples={[]}
          turns={turns}
          pending={pending}
          question={question}
          onQuestion={setQuestion}
          onAsk={() => setPending(true)}
          maxLength={500}
        />
        <button onClick={() => land(true)}>answered</button>
        <button onClick={() => land(false)}>not answered</button>
      </UiProvider>
    );
  }

  const box = () =>
    screen.getByRole("textbox", {
      name: "Câu hỏi cho DWA",
    }) as HTMLTextAreaElement;

  it("empties at once, and the question shows as asked while it is answered", () => {
    render(<Page />);
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(box().value).toBe("");
    expect(
      screen.getByRole("list", { name: "Các lượt hỏi đáp" }).textContent,
    ).toContain("PO nào?");
    fireEvent.click(screen.getByText("answered"));
    expect(box().value).toBe("");
  });

  it("gets the question back when no answer lands, so nothing typed is lost", () => {
    render(<Page />);
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(box().value).toBe("");
    fireEvent.click(screen.getByText("not answered"));
    expect(box().value).toBe("PO nào?");
  });
});
