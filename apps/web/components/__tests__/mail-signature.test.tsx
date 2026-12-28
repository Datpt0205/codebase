import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { MailSignature } from "@dw/contracts";
import { UiProvider } from "@dw/ui";

const mailSignature = vi.fn();
const setMailSignature = vi.fn();
vi.mock("../../lib/auth/auth-context", () => ({
  useAuth: () => ({ displayName: "Lan" }),
}));
vi.mock("../../lib/session", () => ({
  apiClient: () => ({ mailSignature, setMailSignature }),
}));

import {
  MailSignatureDialog,
  NO_SIGNATURE,
  SignatureNote,
} from "../mail-signature";

const SEP = "\n\n-- \n";

function held(signature: string | null, max_length = 1000): MailSignature {
  return {
    signature,
    appended: signature ? `${SEP}${signature}` : "",
    max_length,
  };
}

afterEach(() => {
  cleanup();
  mailSignature.mockReset();
  setMailSignature.mockReset();
});

function drawDialog(onClose = vi.fn()) {
  render(
    <UiProvider>
      <MailSignatureDialog open onClose={onClose} />
    </UiProvider>,
  );
  return onClose;
}

describe("Chữ ký thư: the profile field", () => {
  it("opens on what the server holds, bounded by the server's own limit", async () => {
    mailSignature.mockResolvedValue(held("Lan\nPhòng Kinh doanh", 1000));
    drawDialog();

    const field = (await screen.findByRole("textbox", {
      name: "Chữ ký thư",
    })) as HTMLTextAreaElement;
    expect(field.value).toBe("Lan\nPhòng Kinh doanh");
    expect(field.maxLength).toBe(1000);
  });

  it("saves the text as typed, plain, and closes", async () => {
    mailSignature.mockResolvedValue(held(null));
    setMailSignature.mockResolvedValue(held("<b>Lan</b>"));
    const onClose = drawDialog();

    const field = await screen.findByRole("textbox", { name: "Chữ ký thư" });
    fireEvent.change(field, { target: { value: "<b>Lan</b>" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ ký" }));

    await waitFor(() =>
      expect(setMailSignature).toHaveBeenCalledWith("<b>Lan</b>"),
    );
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(await screen.findByText("Đã lưu chữ ký")).toBeTruthy();
  });

  it("says a blank save removed it", async () => {
    mailSignature.mockResolvedValue(held("Lan"));
    setMailSignature.mockResolvedValue(held(null));
    drawDialog();

    const field = await screen.findByRole("textbox", { name: "Chữ ký thư" });
    fireEvent.change(field, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ ký" }));

    expect(await screen.findByText("Đã xóa chữ ký")).toBeTruthy();
    expect(setMailSignature).toHaveBeenCalledWith("");
  });

  it("keeps what was typed and shows the server's sentence when refused", async () => {
    mailSignature.mockResolvedValue(held(null));
    setMailSignature.mockRejectedValue(
      new Error("Chữ ký dài tối đa 1000 ký tự"),
    );
    const onClose = drawDialog();

    const field = (await screen.findByRole("textbox", {
      name: "Chữ ký thư",
    })) as HTMLTextAreaElement;
    fireEvent.change(field, { target: { value: "Lan" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ ký" }));

    expect(
      await screen.findByText(/Chữ ký dài tối đa 1000 ký tự/),
    ).toBeTruthy();
    expect(field.value).toBe("Lan");
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("the signature a send names", () => {
  // the Sales account's signature was a Purchasing
  // colleague's block with a line of asterisks.
  it("says so when it names someone else, and offers to set it right", async () => {
    mailSignature.mockResolvedValue(held("Dương\n**********\nPurchasing"));
    render(
      <UiProvider>
        <SignatureNote />
      </UiProvider>,
    );

    expect(await screen.findByText(/Chữ ký này không có tên Lan/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sửa chữ ký" })).toBeTruthy();
  });

  it("says so when a line of it is only marks", async () => {
    mailSignature.mockResolvedValue(held("Lan\n**********\nKinh doanh"));
    render(
      <UiProvider>
        <SignatureNote />
      </UiProvider>,
    );

    expect(await screen.findByText(/dòng chỉ toàn ký hiệu/)).toBeTruthy();
  });

  it("shows the caller's own as it will go", async () => {
    mailSignature.mockResolvedValue(held("Lan\nPhòng Kinh doanh"));
    render(
      <UiProvider>
        <SignatureNote />
      </UiProvider>,
    );

    const shown = await screen.findByText(/Lan\s+Phòng Kinh doanh/);
    expect(shown.textContent).toBe("Lan\nPhòng Kinh doanh");
  });

  it("follows what the dialog saves while it is open", async () => {
    mailSignature.mockResolvedValue(held("Chữ ký cũ"));
    setMailSignature.mockResolvedValue(held("Chữ ký mới"));
    render(
      <UiProvider>
        <SignatureNote />
        <MailSignatureDialog open onClose={vi.fn()} />
      </UiProvider>,
    );
    // The note's paragraph, not the dialog's field holding the same text.
    const note = { selector: "div.ant-typography" };
    await screen.findByText("Chữ ký cũ", note);

    const field = await screen.findByRole("textbox", { name: "Chữ ký thư" });
    fireEvent.change(field, { target: { value: "Chữ ký mới" } });
    fireEvent.click(screen.getByRole("button", { name: "Lưu chữ ký" }));

    expect(await screen.findByText("Chữ ký mới", note)).toBeTruthy();
    expect(screen.queryByText("Chữ ký cũ", note)).toBeNull();
  });

  it("says there is none and where to set it", async () => {
    mailSignature.mockResolvedValue(held(null));
    render(
      <UiProvider>
        <SignatureNote />
      </UiProvider>,
    );

    expect(await screen.findByText(NO_SIGNATURE)).toBeTruthy();
  });
});
