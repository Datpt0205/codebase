import type { ReactNode } from "react";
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
  NOT_HANDLED,
  OFFLINE_REASON,
  UiProvider,
  fileSize,
  type ChatAttachments,
  type ChatBlockHandlers,
  type ChatFileBlock,
} from "@dw/ui";

afterEach(cleanup);

const SCANNING: ChatFileBlock = {
  type: "file",
  file_id: "00000000-0000-4000-8000-000000000001",
  name: "Bản vẽ NRV-01.pdf",
  size_bytes: 48_213,
  state: "scanning",
};
const READY: ChatFileBlock = {
  ...SCANNING,
  file_id: "00000000-0000-4000-8000-000000000002",
  name: "PO tháng 12.xlsx",
  size_bytes: 2_621_440,
  state: "ready",
};
const REFUSED: ChatFileBlock = {
  ...SCANNING,
  file_id: "00000000-0000-4000-8000-000000000003",
  name: "hoa-don.pdf",
  state: "refused",
  reason: "Trình quét phát hiện mã độc trong tệp, tệp đã bị xóa",
};

function draw(
  attachments: Partial<ChatAttachments> | null,
  handlers: ChatBlockHandlers = {},
  blocked: string | null = null,
) {
  render(
    <UiProvider>
      <AssistantChat
        worker="DWA"
        examples={[]}
        turns={[]}
        question=""
        onQuestion={vi.fn()}
        onAsk={vi.fn()}
        maxLength={500}
        blocked={blocked}
        attachments={
          attachments === null
            ? undefined
            : {
                files: [],
                accept: [".pdf", ".xlsx"],
                onAttach: vi.fn(),
                ...attachments,
              }
        }
        {...handlers}
      />
    </UiProvider>,
  );
}

/** A button by its words: antd puts a "loading" icon in its name while it
 * waits, so it is found by text, not by its accessible name. */
function button(name: string) {
  return screen.getByText(name).closest("button") as HTMLButtonElement;
}

function file(name: string) {
  return screen.getByRole("group", { name: `Tệp ${name}` });
}

describe("a file block, in each of its three states", () => {
  it("scanning: named, sized, said to be scanned and read, nothing to fetch", () => {
    draw({ files: [SCANNING] }, { onDownload: vi.fn() });
    const shown = file(SCANNING.name);
    expect(shown.textContent).toContain("47 KB");
    expect(shown.textContent).toContain("Đang kiểm tra và đọc tệp");
    expect(shown.textContent).not.toContain("Tải về");
  });

  it("ready: offers its bytes through the page, again as often as pressed", async () => {
    const onDownload = vi.fn().mockResolvedValue({ done: null });
    draw({ files: [READY] }, { onDownload });
    expect(file(READY.name).textContent).toContain("2,5 MB");
    expect(file(READY.name).textContent).toContain("Đã đọc xong");
    // Each press runs to its end before the next: a press while one is
    // still under way is dropped.
    await act(async () => {
      fireEvent.click(button("Tải về"));
    });
    expect(onDownload).toHaveBeenCalledTimes(1);
    expect(onDownload).toHaveBeenCalledWith(READY);
    await act(async () => {
      fireEvent.click(button("Tải về"));
    });
    expect(onDownload).toHaveBeenCalledTimes(2);
  });

  it("refused: says why in words, and offers nothing to fetch", () => {
    draw({ files: [REFUSED] }, { onDownload: vi.fn() });
    const shown = file(REFUSED.name);
    expect(shown.textContent).toContain("Không nhận");
    expect(shown.textContent).toContain(REFUSED.reason);
    expect(shown.textContent).not.toContain("Tải về");
  });

  it("a ready file's download is disabled with the reason offline, and where the page takes none", () => {
    draw({ files: [READY] }, { onDownload: vi.fn() }, OFFLINE_REASON);
    expect(button("Tải về").disabled).toBe(true);
    expect(file(READY.name).textContent).toContain(OFFLINE_REASON);
    cleanup();
    draw({ files: [READY] });
    expect(button("Tải về").disabled).toBe(true);
    expect(file(READY.name).textContent).toContain(NOT_HANDLED);
  });

  it("a download the page refused shows the refusal", async () => {
    const onDownload = vi
      .fn()
      .mockResolvedValue({ error: <span>Không tìm thấy tệp</span> });
    draw({ files: [READY] }, { onDownload });
    fireEvent.click(button("Tải về"));
    expect(await screen.findByText("Không tìm thấy tệp")).toBeTruthy();
  });
});

describe("attaching", () => {
  it("has no clip where the page takes no attachment", () => {
    draw(null);
    expect(screen.queryByRole("button", { name: "Đính kèm tệp" })).toBeNull();
  });

  it("offers the server's types, sends the picked file once, and shows a refusal", async () => {
    let finish: (outcome: { error: ReactNode }) => void = () => {};
    const onAttach = vi.fn(
      (_file: File) =>
        new Promise<{ error: ReactNode }>((resolve) => {
          finish = resolve;
        }),
    );
    draw({ onAttach });
    const input = document.querySelector(
      'input[type="file"]',
    ) as HTMLInputElement;
    expect(input.getAttribute("accept")).toBe(".pdf,.xlsx");
    const picked = new File(["%PDF-1.4"], "a.pdf", {
      type: "application/pdf",
    });
    await act(async () => {
      fireEvent.change(input, { target: { files: [picked] } });
    });
    await waitFor(() => expect(onAttach).toHaveBeenCalledTimes(1));
    expect(onAttach.mock.calls[0]![0]).toBe(picked);
    // One file at a time: the clip waits while it is sent.
    expect(
      (
        screen.getByRole("button", {
          name: /Đính kèm tệp/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    await act(async () => {
      finish({ error: <span>Chỉ nhận tệp .pdf, .xlsx</span> });
    });
    expect(await screen.findByText("Chỉ nhận tệp .pdf, .xlsx")).toBeTruthy();
  });

  it("is disabled offline", () => {
    draw({}, {}, OFFLINE_REASON);
    expect(
      (
        screen.getByRole("button", {
          name: /Đính kèm tệp/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
  });
});

describe("a file's size", () => {
  it("reads as KB below a megabyte and MB above, in the Vietnamese way", () => {
    expect(fileSize(10)).toBe("1 KB");
    expect(fileSize(48_213)).toBe("47 KB");
    expect(fileSize(2_621_440)).toBe("2,5 MB");
  });
});

describe("where a file sits in the conversation", () => {
  const turn = (key: string, blocks: ChatFileBlock[] = []) => ({
    key,
    question: `Câu ${key}`,
    answer: `Trả lời ${key}`,
    byModel: false,
    steps: [],
    cites: [],
    blocks,
  });
  const frame = (files: ChatFileBlock[], turns = [turn("1")]) => (
    <UiProvider>
      <AssistantChat
        worker="DWA"
        examples={[]}
        turns={turns}
        question=""
        onQuestion={vi.fn()}
        onAsk={vi.fn()}
        maxLength={500}
        attachments={{ files, accept: [".pdf"], onAttach: vi.fn() }}
      />
    </UiProvider>
  );
  /** Which of the texts comes first in the page. */
  const before = (a: string, b: string) =>
    Boolean(
      screen.getByText(a).compareDocumentPosition(screen.getByText(b)) &
      Node.DOCUMENT_POSITION_FOLLOWING,
    );

  it("a file attached now comes after the turns there were, and a later answer after it", () => {
    const { rerender } = render(frame([READY]));
    // Attached before this visit: at the top.
    expect(before(READY.name, "Câu 1")).toBe(true);
    rerender(frame([READY, SCANNING]));
    expect(before("Trả lời 1", SCANNING.name)).toBe(true);
    rerender(frame([READY, SCANNING], [turn("1"), turn("2")]));
    expect(before(SCANNING.name, "Câu 2")).toBe(true);
  });

  it("a file an answer shows is drawn with that answer only", () => {
    render(frame([READY], [turn("1", [READY])]));
    expect(screen.getAllByText(READY.name)).toHaveLength(1);
    expect(before("Trả lời 1", READY.name)).toBe(true);
  });
});
