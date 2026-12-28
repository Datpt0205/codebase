"use client";

import { useEffect, useState } from "react";
import { Alert, App, Button, Input, Modal, Skeleton, Typography } from "antd";
import type { MailSignature } from "@dw/contracts";
import { InfoTip } from "@dw/ui";
import { errorMessage } from "../lib/error-message";
import { useAuth } from "../lib/auth/auth-context";
import { apiClient } from "../lib/session";

/** Every mounted reader of the signature, told when the dialog saves one. */
const readers = new Set<(held: MailSignature) => void>();

/** A saved signature, handed to every open preview and confirmation. */
export function signatureSaved(held: MailSignature): void {
  readers.forEach((tell) => tell(held));
}

/**
 * The caller's own signature and what a sent mail's body is followed by
 * (`GET /me/mail-signature`), read on mount and replaced by what "Chữ ký
 * thư" saves while it is open. `null` until it arrives; the error, if it
 * could not be read.
 */
export function useMailSignature(): {
  signature: MailSignature | null;
  error: unknown;
} {
  const [signature, setSignature] = useState<MailSignature | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    let live = true;
    const tell = (held: MailSignature) => {
      setSignature(held);
      setError(null);
    };
    readers.add(tell);
    apiClient()
      .mailSignature()
      .then((held) => live && setSignature(held))
      .catch((failure: unknown) => live && setError(failure));
    return () => {
      live = false;
      readers.delete(tell);
    };
  }, []);
  return { signature, error };
}

/** Said where the caller's signature could not be read. */
export function signatureUnread(error: unknown): string {
  return `Chưa đọc được chữ ký của bạn: ${errorMessage(error)}`;
}

/**
 * "Chữ ký thư", from the account menu: the plain text a
 * mail a DW sends from the person's own mailbox ends with, below "-- ".
 * Nothing typed here becomes formatting. Saved empty, there is none. The
 * form is mounted only while the dialog is open, so it always starts from
 * what the server holds now.
 */
export function MailSignatureDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="Chữ ký thư"
      destroyOnHidden
      footer={<Button onClick={onClose}>Đóng</Button>}
    >
      {open ? <SignatureForm onSaved={onClose} /> : null}
    </Modal>
  );
}

function SignatureForm({ onSaved }: { onSaved: () => void }) {
  const { message } = App.useApp();
  const { signature, error } = useMailSignature();
  const [text, setText] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<unknown>(null);

  useEffect(() => {
    if (signature && text === null) setText(signature.signature ?? "");
  }, [signature, text]);

  const save = async () => {
    if (text === null) return;
    setSaving(true);
    setProblem(null);
    try {
      const saved = await apiClient().setMailSignature(text);
      signatureSaved(saved);
      void message.success(saved.signature ? "Đã lưu chữ ký" : "Đã xóa chữ ký");
      onSaved();
    } catch (failure) {
      setProblem(failure);
    } finally {
      setSaving(false);
    }
  };

  const failure = problem ?? error;
  return (
    <div className="flex flex-col gap-2">
      <span className="flex items-center gap-1">
        <Typography.Text>
          Thêm vào cuối thư DW gửi từ hộp thư của bạn.
        </Typography.Text>
        <InfoTip label="Chữ ký thư dùng thế nào">
          Chỉ chữ thường, không định dạng. Chữ ký lưu riêng cho không gian làm
          việc này. Để trống rồi lưu là xóa chữ ký.
        </InfoTip>
      </span>
      {signature === null ? (
        error ? null : (
          <Skeleton active paragraph={{ rows: 3 }} title={false} />
        )
      ) : (
        <>
          <Input.TextArea
            aria-label="Chữ ký thư"
            placeholder={"Nguyễn Văn A\nPhòng Kinh doanh\nĐT: 0901 234 567"}
            autoSize={{ minRows: 4, maxRows: 10 }}
            maxLength={signature.max_length}
            showCount
            value={text ?? ""}
            onChange={(event) => setText(event.target.value)}
          />
          <div>
            <Button
              type="primary"
              loading={saving}
              disabled={text === null}
              onClick={() => void save()}
            >
              Lưu chữ ký
            </Button>
          </div>
        </>
      )}
      {failure ? (
        <Alert type="error" showIcon title={errorMessage(failure)} />
      ) : null}
    </div>
  );
}

/** Said where a mail will go with no signature. */
export const NO_SIGNATURE =
  "Thư không có chữ ký. Đặt chữ ký ở “Chữ ký thư” trong menu tài khoản.";

/** The words of a name or a signature, without case or Vietnamese marks. */
function plainWords(text: string): string[] {
  return text
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/gi, "d")
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean);
}

/**
 * What looks wrong in a signature about to go, in words, or null: another
 * person's (none of it names the one signed in, whose mailbox it leaves
 * from), or a divider line pasted from a formatted mail, which a reader
 * gets as a row of asterisks (a mail between two teams was once
 * signed by a colleague in a third).
 */
export function signatureDoubt(
  signature: string,
  name: string | null | undefined,
): string | null {
  const held = new Set(plainWords(signature));
  const own = plainWords(name ?? "");
  if (own.length && ![own[0]!, own.at(-1)!].every((word) => held.has(word)))
    return `Chữ ký này không có tên ${name}. Sửa trước khi gửi nếu đây là chữ ký của người khác.`;
  if (/^\s*([*_=~-])\1{4,}\s*$/m.test(signature))
    return "Chữ ký có dòng chỉ toàn ký hiệu (****): người nhận sẽ thấy đúng như vậy.";
  return null;
}

/**
 * Where a send names the signature it will carry: the caller's own, as it
 * goes, what looks wrong in it and the way to set it right, or that there
 * is none.
 */
export function SignatureNote() {
  const { signature, error } = useMailSignature();
  const { displayName } = useAuth();
  const [editing, setEditing] = useState(false);
  if (error) return <Typography.Text>{signatureUnread(error)}</Typography.Text>;
  if (!signature) return <Skeleton active paragraph={false} />;
  const edit = (
    <>
      <Button size="small" onClick={() => setEditing(true)}>
        Sửa chữ ký
      </Button>
      <MailSignatureDialog open={editing} onClose={() => setEditing(false)} />
    </>
  );
  if (!signature.signature)
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Typography.Text>{NO_SIGNATURE}</Typography.Text>
        {edit}
      </div>
    );
  const doubt = signatureDoubt(signature.signature, displayName);
  return (
    <div className="flex flex-col gap-1">
      <Typography.Text>Cuối thư có chữ ký của bạn:</Typography.Text>
      <Typography.Paragraph className="mb-0" style={{ whiteSpace: "pre-wrap" }}>
        {signature.signature}
      </Typography.Paragraph>
      {doubt ? <Alert type="warning" showIcon title={doubt} /> : null}
      <div>{edit}</div>
    </div>
  );
}
