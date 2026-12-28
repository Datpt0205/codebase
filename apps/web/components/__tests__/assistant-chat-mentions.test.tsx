import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AssistantChat, UiProvider, type ChatTurn } from "@dw/ui";
import { matches } from "../../lib/search";

afterEach(cleanup);

const DUNG = "a0000000-0000-4000-8000-000000000061";
const BINH = "a0000000-0000-4000-8000-000000000062";
const BINH_TOO = "a0000000-0000-4000-8000-000000000063";

const people = [
  { id: DUNG, name: "Đỗ Minh Dũng" },
  { id: BINH, name: "Trần Bình" },
];

function Chat({
  onAsk,
  withMentions = true,
  list = people,
  turns = [],
}: {
  onAsk: (question: string, mentions: string[]) => void;
  withMentions?: boolean;
  list?: { id: string; name: string }[];
  turns?: ChatTurn[];
}) {
  const [question, setQuestion] = useState("");
  return (
    <UiProvider>
      <AssistantChat
        worker="DWA"
        examples={[]}
        turns={turns}
        question={question}
        onQuestion={setQuestion}
        onAsk={onAsk}
        maxLength={500}
        mentions={
          withMentions
            ? { people: list, matches: (typed, name) => matches(typed, [name]) }
            : undefined
        }
      />
    </UiProvider>
  );
}

function box(): HTMLTextAreaElement {
  return screen.getByRole("textbox", {
    name: "Câu hỏi cho DWA",
  }) as HTMLTextAreaElement;
}

/** Typing as a person does: the text changes, then the key comes up. */
function type(text: string) {
  const input = box();
  fireEvent.change(input, { target: { value: text } });
  input.setSelectionRange(text.length, text.length);
  fireEvent.keyUp(input, { key: text.at(-1) ?? "" });
}

function enter() {
  fireEvent.keyDown(box(), { key: "Enter", code: "Enter", keyCode: 13 });
}

/**
 * "@" in the case's chat box opens the list of who may
 * read the case (the server's list), a typed name finds a person without its
 * marks, Enter while the list is open picks and never sends, and the
 * question is asked with the ids of the people it still names.
 */
describe("naming a colleague with @ in the chat box", () => {
  it("opens the list on @, picks with Enter without sending, then sends with the id", async () => {
    const onAsk = vi.fn();
    render(<Chat onAsk={onAsk} />);

    type("@binh");
    expect(await screen.findByText("Trần Bình")).toBeTruthy();
    expect(screen.queryByText("Đỗ Minh Dũng")).toBeNull();

    enter();
    expect(onAsk).not.toHaveBeenCalled();
    expect(box().value).toBe("@Trần Bình ");

    type("@Trần Bình xem giúp PO này");
    enter();
    expect(onAsk).toHaveBeenCalledWith("@Trần Bình xem giúp PO này", [BINH]);
  });

  it("names nobody a deleted name or a typed-only @ stood for", async () => {
    const onAsk = vi.fn();
    render(<Chat onAsk={onAsk} />);
    type("@binh");
    await screen.findByText("Trần Bình");
    enter();

    // The picked name typed over; "@Dũng" never picked from the list.
    act(() => type("@Dũng xem giúp"));
    fireEvent.keyDown(box(), { key: "Escape", code: "Escape", keyCode: 27 });
    enter();

    expect(onAsk).toHaveBeenCalledWith("@Dũng xem giúp", []);
  });

  it("tells two people of one name apart, so a pick names exactly one", async () => {
    const onAsk = vi.fn();
    render(
      <Chat
        onAsk={onAsk}
        list={[...people, { id: BINH_TOO, name: "Trần Bình" }]}
      />,
    );

    type("@binh");
    expect(await screen.findByText("Trần Bình (2)")).toBeTruthy();
    fireEvent.keyDown(box(), {
      key: "ArrowDown",
      code: "ArrowDown",
      keyCode: 40,
    });
    enter();
    expect(box().value).toBe("@Trần Bình (2) ");

    type("@Trần Bình (2) xem");
    enter();
    expect(onAsk).toHaveBeenCalledWith("@Trần Bình (2) xem", [BINH_TOO]);
  });

  it("names nobody a deleted pick began, when the typed text runs on", async () => {
    const onAsk = vi.fn();
    render(<Chat onAsk={onAsk} />);
    type("@binh");
    await screen.findByText("Trần Bình");
    enter();

    // The pick deleted, and a longer name typed by hand in its place.
    act(() => type("@Trần Bìnhh xem giúp"));
    fireEvent.keyDown(box(), { key: "Escape", code: "Escape", keyCode: 27 });
    enter();

    expect(onAsk).toHaveBeenCalledWith("@Trần Bìnhh xem giúp", []);
  });

  it("names only the namesake still in the box when the other pick is deleted", async () => {
    const onAsk = vi.fn();
    render(
      <Chat
        onAsk={onAsk}
        list={[...people, { id: BINH_TOO, name: "Trần Bình" }]}
      />,
    );
    type("@binh");
    await screen.findByText("Trần Bình (2)");
    enter();
    expect(box().value).toBe("@Trần Bình ");
    type("@Trần Bình @binh");
    await screen.findByText("Trần Bình (2)");
    fireEvent.keyDown(box(), {
      key: "ArrowDown",
      code: "ArrowDown",
      keyCode: 40,
    });
    enter();
    expect(box().value).toBe("@Trần Bình @Trần Bình (2) ");

    // "@Trần Bình " deleted; "@Trần Bình (2)" begins with the same text.
    act(() => type("@Trần Bình (2) xem"));
    fireEvent.keyDown(box(), { key: "Escape", code: "Escape", keyCode: 27 });
    enter();

    expect(onAsk).toHaveBeenCalledWith("@Trần Bình (2) xem", [BINH_TOO]);
  });

  it("is a plain box where nobody can be named", () => {
    const onAsk = vi.fn();
    render(<Chat onAsk={onAsk} withMentions={false} />);

    type("@binh");
    expect(screen.queryByText("Trần Bình")).toBeNull();
    enter();
    expect(onAsk).toHaveBeenCalledWith("@binh", []);
  });

  it("shows whom an asked question named", () => {
    render(
      <Chat
        onAsk={vi.fn()}
        turns={[
          {
            key: "1",
            question: "@Trần Bình xem giúp",
            answer: "PO đang chờ case owner tự kiểm.",
            byModel: false,
            steps: [],
            cites: [],
            mentioned: ["Trần Bình"],
          },
        ]}
      />,
    );

    expect(screen.getByText("Đã nhắc:")).toBeTruthy();
    expect(screen.getAllByText("Trần Bình").length).toBeGreaterThan(0);
  });
});

describe("pressing into the chat box (STG bug 1)", () => {
  // The Sender cancels a mouse press anywhere but on the element carrying
  // its input class, so the box keeps its focus when the frame is pressed.
  // A box whose class sits on a wrapper never takes the caret from a press,
  // and nothing can be typed (STG).
  it.each([
    ["with @ to name a colleague", true],
    ["as a plain box", false],
  ])("lets a press put the caret in the box %s", (_, withMentions) => {
    render(<Chat onAsk={vi.fn()} withMentions={withMentions} />);

    expect(fireEvent.mouseDown(box())).toBe(true);
  });
});
