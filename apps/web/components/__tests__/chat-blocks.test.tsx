import { readFileSync } from "node:fs";
import { resolve } from "node:path";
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
  fieldsToFix,
  type ChatBlock,
  type ChatBlockHandlers,
  type ChatFormField,
  type ChatStepKinds,
  type ChatTurn,
} from "@dw/ui";
import { CHAT_FORM_INPUT } from "../../lib/chat-form";

afterEach(cleanup);

const HASH = "ab12cd34".repeat(8);
const ANSWER = "Giao hồ sơ cho Hoàng Thị Diệu? Bấm Xác nhận để giao.";

const CONFIRM: ChatBlock = {
  type: "confirm",
  statement: ANSWER,
  subject_version: 4,
  content_hash: HASH,
  label: "Giao cho Hoàng Thị Diệu",
};
const CHOICE: ChatBlock = {
  type: "choice",
  prompt: "Chọn người nhận hồ sơ",
  options: [
    { label: "Hoàng Thị Diệu", value: "d1" },
    { label: "Lâm Văn Khoa", value: "6b" },
  ],
};
const CARD: ChatBlock = {
  type: "card",
  title: "PO NRV-PO-26-0457",
  fields: [
    { label: "Khách", value: "NRV" },
    { label: "Trạng thái", value: "Chờ case owner tự kiểm" },
  ],
  link: "/sales/orders/7c1d",
};
const DECISION: ChatBlock = {
  type: "decision",
  approval_id: "0f0e0d0c-0000-4000-8000-000000000007",
  approval_type: "sales.order.cross_check",
  statement: "Kiểm chéo PO NRV-PO-26-0457 với ERP (phiên bản 6).",
  subject_version: 6,
  requires_comment: true,
  approve_label: "Kiểm chéo đạt",
  return_label: "Trả lại",
};
const TABLE: ChatBlock = {
  type: "table",
  columns: ["Dòng", "Mã hàng"],
  rows: [
    ["1", "NRV-01"],
    ["2", "NRV-02"],
  ],
};

const FORM: ChatBlock = {
  type: "form",
  subject: "erp_write:2:quantity",
  prompt: "Ghi số lượng mới của dòng 2",
  fields: [
    {
      kind: "date",
      name: "confirmed_date",
      label: "Ngày XN giao hàng",
      value: "2026-12-05",
    },
    {
      kind: "quantity",
      name: "quantity",
      label: "Số lượng mới",
      unit: "PCS",
      decimals: 4,
      value: "1200",
    },
  ],
  subject_version: 6,
  submit_label: "Gửi đề xuất",
};

function turn(blocks: ChatBlock[], answer = ANSWER): ChatTurn {
  return {
    key: "3",
    question: "giao cho Diệu",
    answer,
    byModel: false,
    steps: [],
    cites: [],
    blocks,
  };
}

function draw(
  blocks: ChatBlock[],
  handlers: ChatBlockHandlers = {},
  blocked: string | null = null,
  answer = ANSWER,
) {
  render(
    <UiProvider>
      <AssistantChat
        worker="DWA"
        examples={[]}
        turns={[turn(blocks, answer)]}
        question=""
        onQuestion={vi.fn()}
        onAsk={vi.fn()}
        maxLength={500}
        blocked={blocked}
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

describe("each block, with its words", () => {
  it("a card names its record, its lines and its page", () => {
    draw([CARD]);
    expect(screen.getByText("PO NRV-PO-26-0457")).toBeTruthy();
    expect(screen.getByText("Chờ case owner tự kiểm")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Mở" }).getAttribute("href")).toBe(
      "/sales/orders/7c1d",
    );
  });

  it("a table draws its columns and every row", () => {
    draw([TABLE]);
    expect(screen.getByRole("columnheader", { name: "Mã hàng" })).toBeTruthy();
    expect(screen.getByText("NRV-02")).toBeTruthy();
  });

  it("a confirm shows the version and hash it binds, and its statement once", () => {
    draw([CONFIRM]);
    expect(button("Giao cho Hoàng Thị Diệu").disabled).toBe(true);
    expect(screen.getByText(/Phiên bản 4/)).toBeTruthy();
    // No hash on the block.
    expect(screen.queryByText(HASH.slice(0, 8))).toBeNull();
    // The answer is the statement: said once.
    expect(screen.getAllByText(ANSWER)).toHaveLength(1);
    cleanup();
    draw([CONFIRM], {}, null, "Một câu trả lời khác.");
    expect(screen.getByText(ANSWER)).toBeTruthy();
  });

  it("a choice is a named group of its options", () => {
    draw([CHOICE]);
    const group = screen.getByRole("group", { name: "Chọn người nhận hồ sơ" });
    expect(group.textContent).toContain("Hoàng Thị Diệu");
    expect(group.textContent).toContain("Lâm Văn Khoa");
  });
});

describe("a press", () => {
  it("calls the confirm handler once, however often it is pressed, then holds", async () => {
    let finish: (value: { done: string }) => void = () => {};
    const onConfirm = vi.fn(
      () => new Promise<{ done: string }>((r) => (finish = r)),
    );
    draw([CONFIRM], { onConfirm });
    fireEvent.click(button("Giao cho Hoàng Thị Diệu"));
    fireEvent.click(button("Giao cho Hoàng Thị Diệu"));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(onConfirm).toHaveBeenCalledWith("3", CONFIRM);
    await act(async () =>
      finish({ done: "Đã giao hồ sơ cho Hoàng Thị Diệu." }),
    );
    expect(screen.getByRole("status").textContent).toBe(
      "Đã giao hồ sơ cho Hoàng Thị Diệu.",
    );
    fireEvent.click(button("Giao cho Hoàng Thị Diệu"));
    expect(onConfirm).toHaveBeenCalledTimes(1);
    expect(button("Giao cho Hoàng Thị Diệu").disabled).toBe(true);
    // Done, not still waiting: the spinner goes.
    await waitFor(() =>
      expect(button("Giao cho Hoàng Thị Diệu").className).not.toContain(
        "ant-btn-loading",
      ),
    );
  });

  it("sends a choice's value as it came, once, and marks the one picked", async () => {
    const onChoose = vi.fn(async () => ({ done: null }));
    draw([CHOICE], { onChoose });
    fireEvent.click(button("Lâm Văn Khoa"));
    fireEvent.click(button("Lâm Văn Khoa"));
    fireEvent.click(button("Hoàng Thị Diệu"));
    await waitFor(() =>
      expect(button("Lâm Văn Khoa").getAttribute("aria-pressed")).toBe("true"),
    );
    expect(onChoose).toHaveBeenCalledTimes(1);
    expect(onChoose).toHaveBeenCalledWith("3", CHOICE, "6b");
    expect(button("Hoàng Thị Diệu").disabled).toBe(true);
  });

  it("shows a refusal and may be pressed again", async () => {
    const onConfirm = vi
      .fn()
      .mockResolvedValueOnce({ error: <p>Hồ sơ đã đổi.</p> })
      .mockResolvedValueOnce({ done: "Đã giao." });
    draw([CONFIRM], { onConfirm });
    fireEvent.click(button("Giao cho Hoàng Thị Diệu"));
    expect(await screen.findByText("Hồ sơ đã đổi.")).toBeTruthy();
    await waitFor(() =>
      expect(button("Giao cho Hoàng Thị Diệu").disabled).toBe(false),
    );
    fireEvent.click(button("Giao cho Hoàng Thị Diệu"));
    expect(await screen.findByText("Đã giao.")).toBeTruthy();
    expect(onConfirm).toHaveBeenCalledTimes(2);
  });

  it("is disabled with the reason offline, and where the page takes no press", () => {
    const onConfirm = vi.fn();
    draw([CONFIRM, CHOICE], { onConfirm }, OFFLINE_REASON);
    expect(button("Giao cho Hoàng Thị Diệu").disabled).toBe(true);
    expect(screen.getAllByText(OFFLINE_REASON).length).toBeGreaterThan(0);
    cleanup();
    draw([CHOICE]);
    expect(button("Lâm Văn Khoa").disabled).toBe(true);
    expect(screen.getByText(NOT_HANDLED)).toBeTruthy();
  });
});

describe("a decision", () => {
  const typed = (text: string) =>
    fireEvent.change(screen.getByRole("textbox", { name: /Ý kiến/ }), {
      target: { value: text },
    });

  it("names what is decided, its version, and its two ways", () => {
    draw([DECISION]);
    expect(screen.getByText(/Kiểm chéo PO NRV-PO-26-0457/)).toBeTruthy();
    expect(screen.getByText("Phiên bản 6")).toBeTruthy();
    expect(button("Kiểm chéo đạt").disabled).toBe(true);
    expect(button("Trả lại").disabled).toBe(true);
    expect(screen.getByText(NOT_HANDLED)).toBeTruthy();
  });

  it("sends the way and the comment once, then shows the server's outcome", async () => {
    let finish: (value: { done: string }) => void = () => {};
    const onDecide = vi.fn(
      () => new Promise<{ done: string }>((r) => (finish = r)),
    );
    draw([DECISION], { onDecide });
    typed("  Đã đối chiếu bản gốc  ");
    fireEvent.click(button("Kiểm chéo đạt"));
    fireEvent.click(button("Kiểm chéo đạt"));
    fireEvent.click(button("Trả lại"));
    expect(onDecide).toHaveBeenCalledTimes(1);
    expect(onDecide).toHaveBeenCalledWith("3", DECISION, {
      approve: true,
      comment: "Đã đối chiếu bản gốc",
    });
    // Nothing is said done before the server has answered.
    expect(screen.queryByRole("status")).toBeNull();
    await act(async () => finish({ done: "Đã kiểm chéo đạt." }));
    expect(screen.getByRole("status").textContent).toBe("Đã kiểm chéo đạt.");
    expect(button("Trả lại").disabled).toBe(true);
    expect(button("Kiểm chéo đạt").disabled).toBe(true);
  });

  it("asks for the reason before a return, and the comment a strict type needs", () => {
    const onDecide = vi.fn(async () => ({ done: null }));
    draw([DECISION], { onDecide });
    fireEvent.click(button("Trả lại"));
    expect(screen.getByRole("alert").textContent).toContain("lý do trả lại");
    fireEvent.click(button("Kiểm chéo đạt"));
    expect(screen.getByRole("alert").textContent).toContain("Ghi ý kiến");
    expect(onDecide).not.toHaveBeenCalled();
  });

  it("approves with no comment where the type needs none, but never returns without one", async () => {
    const onDecide = vi.fn(async () => ({ done: "Đã duyệt." }));
    draw([{ ...DECISION, requires_comment: false }], { onDecide });
    fireEvent.click(button("Trả lại"));
    expect(onDecide).not.toHaveBeenCalled();
    fireEvent.click(button("Kiểm chéo đạt"));
    await screen.findByText("Đã duyệt.");
    expect(onDecide).toHaveBeenCalledWith(
      "3",
      { ...DECISION, requires_comment: false },
      { approve: true, comment: "" },
    );
  });

  it("shows a refusal and may be decided again", async () => {
    const onDecide = vi
      .fn()
      .mockResolvedValueOnce({ error: <p>Hồ sơ đã thay đổi.</p> })
      .mockResolvedValueOnce({ done: "Đã trả lại." });
    draw([DECISION], { onDecide });
    typed("Sai số lượng dòng 2");
    fireEvent.click(button("Trả lại"));
    expect(await screen.findByText("Hồ sơ đã thay đổi.")).toBeTruthy();
    await waitFor(() => expect(button("Trả lại").disabled).toBe(false));
    fireEvent.click(button("Trả lại"));
    expect(await screen.findByText("Đã trả lại.")).toBeTruthy();
    expect(onDecide).toHaveBeenLastCalledWith("3", DECISION, {
      approve: false,
      comment: "Sai số lượng dòng 2",
    });
  });

  it("is disabled with the reason offline", () => {
    draw([DECISION], { onDecide: vi.fn() }, OFFLINE_REASON);
    expect(button("Kiểm chéo đạt").disabled).toBe(true);
    expect(screen.getAllByText(OFFLINE_REASON).length).toBeGreaterThan(0);
  });
});

describe("a form", () => {
  const forms = (handlers: ChatBlockHandlers = {}) => ({
    formInput: CHAT_FORM_INPUT,
    ...handlers,
  });
  const quantity = () =>
    screen.getByLabelText("Số lượng mới (PCS)") as HTMLInputElement;

  it("names each field, its unit, what it holds now, and the version", () => {
    draw([FORM], forms({ onSubmitForm: vi.fn() }));
    expect(screen.getByText("Ghi số lượng mới của dòng 2")).toBeTruthy();
    expect(
      (screen.getByLabelText("Ngày XN giao hàng") as HTMLInputElement).value,
    ).toBe("05/12/2026");
    expect(quantity().value).toBe("");
    // The current quantity in the Vietnamese way, from the app's formatter.
    expect(screen.getByText("Hiện tại: 1.200 PCS")).toBeTruthy();
    expect(screen.getByText("Phiên bản 6")).toBeTruthy();
  });

  it("checks what is typed on blur, and says nothing of an empty field until submit", async () => {
    draw([FORM], forms({ onSubmitForm: vi.fn() }));
    fireEvent.focus(quantity());
    fireEvent.blur(quantity());
    await act(async () => {});
    expect(screen.queryByText("Chưa điền số lượng mới")).toBeNull();
    fireEvent.change(quantity(), { target: { value: "1,23456" } });
    fireEvent.blur(quantity());
    expect(
      await screen.findByText(
        "Số lượng phải là số lớn hơn 0, tối đa 4 chữ số thập phân",
      ),
    ).toBeTruthy();
  });

  it("sends nothing while a field needs fixing, and says how many once", async () => {
    const onSubmitForm = vi.fn();
    draw([FORM], forms({ onSubmitForm }));
    fireEvent.click(button("Gửi đề xuất"));
    expect(await screen.findByText(fieldsToFix(1))).toBeTruthy();
    expect(await screen.findByText("Chưa điền số lượng mới")).toBeTruthy();
    expect(onSubmitForm).not.toHaveBeenCalled();
  });

  it("sends each value plain, once, waits, then shows the server's outcome", async () => {
    let finish: (value: { done: string }) => void = () => {};
    const onSubmitForm = vi.fn(
      () => new Promise<{ done: string }>((r) => (finish = r)),
    );
    draw([FORM], forms({ onSubmitForm }));
    fireEvent.change(quantity(), { target: { value: "1.250,5" } });
    fireEvent.click(button("Gửi đề xuất"));
    await waitFor(() => expect(onSubmitForm).toHaveBeenCalledTimes(1));
    expect(onSubmitForm).toHaveBeenCalledWith("3", FORM, {
      confirmed_date: "2026-12-05",
      quantity: "1250.5",
    });
    await waitFor(() =>
      expect(button("Gửi đề xuất").className).toContain("ant-btn-loading"),
    );
    fireEvent.click(button("Gửi đề xuất"));
    await act(async () => finish({ done: "Đã gửi đề xuất, chờ duyệt." }));
    expect(screen.getByRole("status").textContent).toBe(
      "Đã gửi đề xuất, chờ duyệt.",
    );
    expect(onSubmitForm).toHaveBeenCalledTimes(1);
    expect(button("Gửi đề xuất").disabled).toBe(true);
    expect(quantity().disabled).toBe(true);
  });

  it("shows the server's refusal on the field it names, and may be sent again", async () => {
    const onSubmitForm = vi
      .fn()
      .mockResolvedValueOnce({
        error: <p>Chưa gửi được.</p>,
        field: {
          name: "confirmed_date",
          message: "Ngày XN giao hàng không được trước ngày PO 01/12/2026",
        },
      })
      .mockResolvedValueOnce({ done: "Đã gửi." });
    draw([FORM], forms({ onSubmitForm }));
    fireEvent.change(quantity(), { target: { value: "12" } });
    fireEvent.click(button("Gửi đề xuất"));
    expect(
      await screen.findByText(
        "Ngày XN giao hàng không được trước ngày PO 01/12/2026",
      ),
    ).toBeTruthy();
    expect(screen.getByText("Chưa gửi được.")).toBeTruthy();
    await waitFor(() => expect(button("Gửi đề xuất").disabled).toBe(false));
    fireEvent.click(button("Gửi đề xuất"));
    expect(await screen.findByText("Đã gửi.")).toBeTruthy();
  });

  it("is disabled with the reason offline, and where the page takes no form", () => {
    draw([FORM], forms({ onSubmitForm: vi.fn() }), OFFLINE_REASON);
    expect(button("Gửi đề xuất").disabled).toBe(true);
    expect(quantity().disabled).toBe(true);
    expect(screen.getAllByText(OFFLINE_REASON).length).toBeGreaterThan(0);
    cleanup();
    draw([FORM], { onSubmitForm: vi.fn() });
    expect(button("Gửi đề xuất").disabled).toBe(true);
    expect(screen.getByText(NOT_HANDLED)).toBeTruthy();
  });
});

// A step that takes one press is a card in the
// case's conversation. The frame draws the card; the press is the context's
// registered control, which calls its page's route.
describe("a step's card, drawn from the kind the app registered", () => {
  const STEP: ChatBlock = {
    type: "step",
    step: "quote.upload_signed",
    state: "open",
    subject_version: 9,
  };
  const press = vi.fn();
  const KINDS: ChatStepKinds = {
    "quote.upload_signed": {
      title: "Tải lên bản đã ký",
      done: "Đã tải lên bản đã ký.",
      detail: "Tải lên là ghi nhận Sếp JP đã ký.",
      render: (block, blocked) => (
        <button
          type="button"
          disabled={blocked !== null}
          onClick={() => press(block.subject_version)}
        >
          Chọn tệp đã ký
        </button>
      ),
    },
  };

  // Text queries, not role ones: the whole chat frame is in the DOM, and a
  // role query over it outlasts the test's budget on a loaded machine.
  const card = () =>
    screen.getByText("Tải lên bản đã ký").closest('[role="group"]');
  const pressButton = () =>
    screen.queryByText("Chọn tệp đã ký") as HTMLButtonElement | null;

  it("an open step shows its title, that it is the person's, and the app's own press", () => {
    draw([STEP], { stepKinds: KINDS });
    expect(card()?.getAttribute("aria-label")).toBe("Tải lên bản đã ký");
    expect(card()?.textContent).toContain("Việc của bạn");
    fireEvent.click(pressButton()!);
    expect(press).toHaveBeenCalledWith(9);
    // How it works is one click away, not on the card.
    expect(screen.queryByText("Tải lên là ghi nhận Sếp JP đã ký.")).toBeNull();
    expect(
      document.querySelector('[aria-label="Giải thích: Tải lên bản đã ký"]'),
    ).not.toBeNull();
  });

  it("a done step says so and offers no press", () => {
    draw([{ ...STEP, state: "done" } as ChatBlock], { stepKinds: KINDS });
    expect(card()?.textContent).toContain("Đã xong");
    expect(card()?.textContent).toContain("Đã tải lên bản đã ký.");
    expect(pressButton()).toBeNull();
  });

  it("offline, the app's press is handed the reason to disable it", () => {
    draw([STEP], { stepKinds: KINDS }, OFFLINE_REASON);
    expect(pressButton()?.disabled).toBe(true);
  });

  it("a step no kind was registered for is said, never guessed", () => {
    draw([{ ...STEP, step: "quote.unknown" } as ChatBlock], {
      stepKinds: KINDS,
    });
    expect(screen.getByText(NOT_HANDLED)).toBeTruthy();
    expect(pressButton()).toBeNull();
  });
});

describe("the frame's blocks are the server's", () => {
  // `contracts/jsonschema/chat_blocks.json`, written by
  // `scripts/generate_contracts.py` from `dw_platform.domain.chat_blocks`.
  const schema = JSON.parse(
    readFileSync(
      resolve(__dirname, "../../../../contracts/jsonschema/chat_blocks.json"),
      "utf8",
    ),
  ) as {
    items: { discriminator: { mapping: Record<string, string> } };
    $defs: Record<string, { properties: Record<string, unknown> }>;
  };

  // What the frame reads of each type: a type or a field added on the
  // server and not here turns this red.
  const FRAME_READS: {
    [K in ChatBlock["type"]]: (keyof Extract<ChatBlock, { type: K }>)[];
  } = {
    card: ["type", "title", "fields", "link"],
    confirm: ["type", "statement", "subject_version", "content_hash", "label"],
    choice: ["type", "prompt", "options"],
    table: ["type", "columns", "rows"],
    decision: [
      "type",
      "approval_id",
      "approval_type",
      "statement",
      "subject_version",
      "requires_comment",
      "approve_label",
      "return_label",
    ],
    form: [
      "type",
      "subject",
      "prompt",
      "fields",
      "subject_version",
      "submit_label",
    ],
    file: ["type", "file_id", "name", "size_bytes", "state", "reason"],
    step: ["type", "step", "state", "subject_version"],
  };

  // And each kind of a form's field.
  const FIELD_READS: {
    [K in ChatFormField["kind"]]: (keyof Extract<ChatFormField, { kind: K }>)[];
  } = {
    date: ["kind", "name", "label", "value"],
    quantity: ["kind", "name", "label", "unit", "decimals", "value"],
    text: ["kind", "name", "label", "max_length", "value"],
  };

  it("draws every type the schema holds, and reads every field of each", () => {
    const mapping = schema.items.discriminator.mapping;
    expect(Object.keys(mapping).sort()).toEqual(
      Object.keys(FRAME_READS).sort(),
    );
    for (const [type, ref] of Object.entries(mapping)) {
      const name = ref.split("/").at(-1)!;
      expect(Object.keys(schema.$defs[name]!.properties).sort()).toEqual(
        [...FRAME_READS[type as ChatBlock["type"]]].sort(),
      );
    }
  });

  it("draws every kind of field a form holds, and reads every part of each", () => {
    const fields = schema.$defs.ChatFormBlock!.properties.fields as {
      items: { discriminator: { mapping: Record<string, string> } };
    };
    const mapping = fields.items.discriminator.mapping;
    expect(Object.keys(mapping).sort()).toEqual(
      Object.keys(FIELD_READS).sort(),
    );
    for (const [kind, ref] of Object.entries(mapping)) {
      const name = ref.split("/").at(-1)!;
      expect(Object.keys(schema.$defs[name]!.properties).sort()).toEqual(
        [...FIELD_READS[kind as ChatFormField["kind"]]].sort(),
      );
    }
  });
});
