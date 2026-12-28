import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@dw/api-client";
import { UiProvider } from "@dw/ui";

const mailSandbox = vi.fn();
const mailSandboxReplies = vi.fn();
const sendTestMail = vi.fn();
const sendTestEml = vi.fn();
vi.mock("../../lib/session", () => ({
  apiClient: () => ({
    mailSandbox,
    mailSandboxReplies,
    sendTestMail,
    sendTestEml,
  }),
}));

import { TestMailLink } from "../test-mail-link";
import TestMailPage from "../../app/test-mail/page";

const ON = {
  enabled: true,
  recipients: [{ email: "pic.an@seller.example", display_name: "An" }],
  max_files: 5,
  max_bytes: 10 * 1024 * 1024,
};
const OFF = { ...ON, enabled: false, recipients: [] };

// A held mail DW's user sent to a customer, and a customer's to the user.
const HELD = [
  {
    message_id: "dw-9@seller.example",
    subject: "Báo giá RFQ-09",
    sender: "pic.an@seller.example",
    sent_at: "2026-12-20T03:00:00Z",
    to: ["buyer@newco.example"],
  },
  {
    message_id: "rfq-9@newco.example",
    subject: "Hỏi giá cáp",
    sender: "buyer@newco.example",
    sent_at: "2026-12-20T02:00:00Z",
    to: ["pic.an@seller.example"],
  },
];

afterEach(() => {
  cleanup();
  for (const f of [mailSandbox, mailSandboxReplies, sendTestMail, sendTestEml])
    f.mockReset();
});

async function pickHeld(label: string, subject: string) {
  fireEvent.mouseDown(await screen.findByLabelText(label));
  const options = await screen.findAllByText(new RegExp(`^${subject} ·`), {
    selector: ".ant-select-item-option-content",
  });
  fireEvent.click(options.at(-1)!);
}

function renderIt(node: React.ReactNode) {
  render(<UiProvider>{node}</UiProvider>);
}

describe("Gửi thư thử (the team's stacks only)", () => {
  it("draws no way in where the stack has no mail sandbox", async () => {
    mailSandbox.mockResolvedValue(OFF);
    renderIt(<TestMailLink />);
    await vi.waitFor(() => expect(mailSandbox).toHaveBeenCalled());
    expect(screen.queryByRole("link", { name: /Gửi thư thử/ })).toBeNull();
  });

  it("links to the page where the stack has one", async () => {
    mailSandbox.mockResolvedValue(ON);
    renderIt(<TestMailLink />);
    const link = await screen.findByRole("link", { name: /Gửi thư thử/ });
    expect(link.getAttribute("href")).toBe("/test-mail");
  });

  it("says the page is not here, and offers no form, where there is none", async () => {
    mailSandbox.mockResolvedValue(OFF);
    renderIt(<TestMailPage />);
    expect(
      await screen.findByText("Máy này không có hộp thư thử"),
    ).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Gửi thư" })).toBeNull();
  });

  it("sends the mail as the customer to the member picked", async () => {
    mailSandbox.mockResolvedValue(ON);
    mailSandboxReplies.mockResolvedValue([]);
    sendTestMail.mockResolvedValue(undefined);
    renderIt(<TestMailPage />);

    fireEvent.change(await screen.findByLabelText("Email của khách"), {
      target: { value: "buyer@newco.example" },
    });
    fireEvent.mouseDown(screen.getByLabelText("Người dùng DW nhận thư"));
    fireEvent.click(
      await screen.findByText("An (pic.an@seller.example)", {
        selector: ".ant-select-item-option-content",
      }),
    );
    fireEvent.change(screen.getByLabelText("Tiêu đề"), {
      target: { value: "Hỏi giá" },
    });
    fireEvent.change(screen.getByLabelText("Nội dung"), {
      target: { value: "Chào anh chị" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Gửi thư" }));

    await vi.waitFor(() => expect(sendTestMail).toHaveBeenCalled());
    expect(sendTestMail).toHaveBeenCalledWith({
      from_address: "buyer@newco.example",
      from_name: "",
      to: "pic.an@seller.example",
      subject: "Hỏi giá",
      body: "Chào anh chị",
      in_reply_to: null,
      files: [],
    });
  });

  it("answers a held mail with no address typed: the customer writes back to the user it came from, in its thread", async () => {
    mailSandbox.mockResolvedValue(ON);
    mailSandboxReplies.mockResolvedValue(HELD);
    sendTestMail.mockResolvedValue(undefined);
    renderIt(<TestMailPage />);

    await pickHeld("Thư cần trả lời", "Báo giá RFQ-09");
    fireEvent.change(screen.getByLabelText("Nội dung"), {
      target: { value: "Đồng ý giá" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Gửi thư" }));

    await vi.waitFor(() => expect(sendTestMail).toHaveBeenCalled());
    expect(mailSandboxReplies).toHaveBeenCalledWith();
    expect(sendTestMail).toHaveBeenCalledWith(
      expect.objectContaining({
        from_address: "buyer@newco.example",
        to: "pic.an@seller.example",
        subject: "Re: Báo giá RFQ-09",
        body: "Đồng ý giá",
        in_reply_to: "dw-9@seller.example",
      }),
    );
  });

  it("follows up a customer's own mail as that customer, to the user it reached", async () => {
    mailSandbox.mockResolvedValue(ON);
    mailSandboxReplies.mockResolvedValue(HELD);
    renderIt(<TestMailPage />);

    await pickHeld("Thư cần trả lời", "Hỏi giá cáp");

    expect(
      (screen.getByLabelText("Email của khách") as HTMLInputElement).value,
    ).toBe("buyer@newco.example");
    expect((screen.getByLabelText("Tiêu đề") as HTMLInputElement).value).toBe(
      "Re: Hỏi giá cáp",
    );
  });
});

describe("Tải thư .eml (a saved mail, as it was written)", () => {
  const TWO = {
    ...ON,
    recipients: [
      { email: "pic.an@seller.example", display_name: "An" },
      { email: "pic.binh@seller.example", display_name: "Bình" },
    ],
  };
  const eml = (name: string, size = 0) => {
    const file = new File(
      ["From: long@newco.example\r\nSubject: Hoi gia\r\n\r\nChao\r\n"],
      name,
      { type: "message/rfc822" },
    );
    if (size) Object.defineProperty(file, "size", { value: size });
    return file;
  };

  async function openUpload(sandbox: typeof ON, held: typeof HELD = []) {
    mailSandbox.mockResolvedValue(sandbox);
    mailSandboxReplies.mockResolvedValue(held);
    renderIt(<TestMailPage />);
    fireEvent.click(await screen.findByRole("tab", { name: "Tải thư .eml" }));
    const input = await vi.waitFor(() => {
      const found = document.querySelector<HTMLInputElement>(
        'input[type="file"][accept*=".eml"]',
      );
      if (!found) throw new Error("no .eml input yet");
      return found;
    });
    return (...files: File[]) => fireEvent.change(input, { target: { files } });
  }

  async function pick(file: string, option: string) {
    fireEvent.mouseDown(await screen.findByLabelText(`Người nhận thư ${file}`));
    const options = await screen.findAllByText(option, {
      selector: ".ant-select-item-option-content",
    });
    // Each open Select keeps its own list: the one just opened is the last.
    fireEvent.click(options.at(-1)!);
  }

  it("sends each file to the mailbox picked for it", async () => {
    sendTestEml.mockResolvedValue(undefined);
    const choose = await openUpload(TWO);
    const first = eml("khach-hoi-gia.eml");
    const second = eml("khach-tra-loi.eml");
    choose(first, second);

    await pick("khach-hoi-gia.eml", "An (pic.an@seller.example)");
    await pick("khach-tra-loi.eml", "Bình (pic.binh@seller.example)");
    fireEvent.click(screen.getByRole("button", { name: "Gửi các thư" }));

    await vi.waitFor(() => expect(sendTestEml).toHaveBeenCalledTimes(2));
    expect(sendTestEml.mock.calls).toEqual([
      ["pic.an@seller.example", first, false, undefined],
      ["pic.binh@seller.example", second, false, undefined],
    ]);
    expect(await screen.findAllByText("Đã gửi")).toHaveLength(2);
  });

  it("sends as a new mail only the file whose box is ticked (off by default)", async () => {
    sendTestEml.mockResolvedValue(undefined);
    const choose = await openUpload(ON);
    const again = eml("gui-lai.eml");
    const plain = eml("nhu-cu.eml");
    choose(again, plain);
    const boxes = await screen.findAllByRole("checkbox", {
      name: "Gửi lại như thư mới",
    });
    expect(boxes.map((b) => (b as HTMLInputElement).checked)).toEqual([
      false,
      false,
    ]);

    fireEvent.click(boxes[0]!);
    fireEvent.click(screen.getByRole("button", { name: "Gửi các thư" }));

    await vi.waitFor(() => expect(sendTestEml).toHaveBeenCalledTimes(2));
    expect(sendTestEml.mock.calls).toEqual([
      ["pic.an@seller.example", again, true, undefined],
      ["pic.an@seller.example", plain, false, undefined],
    ]);
  });

  it("refuses on the page a file that is not .eml or is over the cap, and sends neither", async () => {
    const choose = await openUpload(ON);
    choose(eml("PO-01.pdf"), eml("thu-lon.eml", ON.max_bytes + 1));

    expect(await screen.findByText("Chỉ nhận tệp .eml.")).toBeTruthy();
    expect(screen.getByText("Tệp lớn hơn 10 MB.")).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: "Gửi các thư" }) as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(sendTestEml).not.toHaveBeenCalled();
  });

  it("says on its row why the server refused a file", async () => {
    sendTestEml.mockRejectedValue(
      new ApiError(422, {
        code: "validation_failed",
        message: "thư không có người gửi (From) là một địa chỉ email",
        details: { rule: "test_mail_eml_from" },
        request_id: "req-1",
      }),
    );
    const choose = await openUpload(ON);
    choose(eml("khong-nguoi-gui.eml"));

    fireEvent.click(await screen.findByRole("button", { name: "Gửi các thư" }));

    expect(
      await screen.findByText(
        "thư không có người gửi (From) là một địa chỉ email",
      ),
    ).toBeTruthy();
    expect(sendTestEml).toHaveBeenCalledWith(
      "pic.an@seller.example",
      expect.any(File),
      false,
      undefined,
    );
  });

  it("sends a saved mail as a reply to the held mail picked for it", async () => {
    sendTestEml.mockResolvedValue(undefined);
    const choose = await openUpload(TWO, HELD);
    const reply = eml("khach-tra-loi.eml");
    choose(reply);

    await pickHeld("Thư cần trả lời cho khach-tra-loi.eml", "Báo giá RFQ-09");
    fireEvent.click(screen.getByRole("button", { name: "Gửi các thư" }));

    await vi.waitFor(() => expect(sendTestEml).toHaveBeenCalled());
    // The DW user the answered mail came from receives it.
    expect(sendTestEml).toHaveBeenCalledWith(
      "pic.an@seller.example",
      reply,
      false,
      "dw-9@seller.example",
    );
  });
});
