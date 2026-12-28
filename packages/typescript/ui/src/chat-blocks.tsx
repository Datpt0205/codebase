"use client";

import { useRef, useState, type ReactNode } from "react";
import {
  Alert,
  Button,
  Card,
  DatePicker,
  Descriptions,
  Flex,
  Form,
  Input,
  Table,
  Tag,
  Tooltip,
  Typography,
  type DatePickerProps,
} from "antd";
import {
  DownloadOutlined,
  LoadingOutlined,
  PaperClipOutlined,
} from "@ant-design/icons";
import { InfoTip } from "./info-tip";
import { StatusTag } from "./status-tag";

/**
 * The typed blocks a worker's chat sends under an answer,
 * as `dw_platform.domain.chat_blocks` holds them; `chat-blocks.test.tsx`
 * holds these types to `contracts/jsonschema/chat_blocks.json`. Every value
 * is the server's: a choice's `value` is sent back as it came, never read.
 */
export interface ChatCardBlock {
  type: "card";
  title: string;
  fields: { label: string; value: string }[];
  /** A page of this app, by its path. */
  link?: string | null;
}

export interface ChatConfirmBlock {
  type: "confirm";
  statement: string;
  subject_version: number;
  content_hash: string;
  label: string;
}

export interface ChatChoiceBlock {
  type: "choice";
  prompt: string;
  options: { label: string; value: string }[];
}

export interface ChatTableBlock {
  type: "table";
  columns: string[];
  rows: string[][];
}

/** A pending approval the person may decide now. The
 * press goes to the platform's decide with `subject_version`, where every
 * check of a decision runs again. */
export interface ChatDecisionBlock {
  type: "decision";
  approval_id: string;
  approval_type: string;
  statement: string;
  subject_version?: number | null;
  requires_comment: boolean;
  approve_label: string;
  return_label: string;
}

/** A calendar day ("YYYY-MM-DD"); `value` is the one it holds now. */
export interface ChatDateField {
  kind: "date";
  name: string;
  label: string;
  value?: string | null;
}

/** A quantity in `unit`, above zero, with at most `decimals` decimals; sent
 * plain ("1200.5"). */
export interface ChatQuantityField {
  kind: "quantity";
  name: string;
  label: string;
  unit: string;
  decimals: number;
  value?: string | null;
}

/** A short text of at most `max_length` (as `maxLength` counts it). */
export interface ChatTextField {
  kind: "text";
  name: string;
  label: string;
  max_length: number;
  value?: string | null;
}

export type ChatFormField = ChatDateField | ChatQuantityField | ChatTextField;

/** A few typed values to fill in, bound to the subject's
 * version; the server reads the submission against the block it kept and
 * runs its page's own rule on the values. */
export interface ChatFormBlock {
  type: "form";
  /** What the form fills in, in the server's own code: never read here. */
  subject: string;
  prompt: string;
  fields: ChatFormField[];
  subject_version: number;
  submit_label: string;
}

/** A file attached in the chat, and where it stands:
 * being scanned and read, ready, or refused with the reason in words. Its
 * bytes come from the page's `onDownload`, whose route checks access again;
 * only a ready file is offered. */
export interface ChatFileBlock {
  type: "file";
  file_id: string;
  name: string;
  size_bytes: number;
  state: "scanning" | "ready" | "refused";
  reason?: string | null;
}

/** A step of a case that takes one press, offered as a card in its
 * conversation: which step, in the server's
 * own code (the app's registry of steps draws it, never this frame), and
 * whether it is still the person's to take as the server reads the case
 * now. `subject_version` is the case's version now, which a press sends as
 * the page's own button does. */
export interface ChatStepBlock {
  type: "step";
  step: string;
  state: "open" | "done";
  subject_version: number;
}

export type ChatBlock =
  | ChatCardBlock
  | ChatConfirmBlock
  | ChatChoiceBlock
  | ChatTableBlock
  | ChatDecisionBlock
  | ChatFormBlock
  | ChatFileBlock
  | ChatStepBlock;

/**
 * One kind of step a context registers for its cards, as it registers its
 * assistant in the app's registry: this package draws the card and knows
 * no context. `render` is the context's own control for the step, which
 * calls the route its case page's button calls; the server checks scope
 * and state again, and the chat decides nothing.
 */
export interface ChatStepKind {
  /** What the card is for, in a few words. */
  title: string;
  /** Said once the step is done, on the page or in the chat. */
  done: string;
  /** How the step works, opened on click (less text on the card). */
  detail?: ReactNode;
  /** The press, while the step is open; ``blocked`` says why a press cannot
   * be sent now (offline), to disable it with the reason. */
  render: (block: ChatStepBlock, blocked: string | null) => ReactNode;
}

/** A context's steps, by the code the server names each by. */
export type ChatStepKinds = Readonly<Record<string, ChatStepKind>>;

/** The value antd's `DatePicker` holds. */
type PickerDay = Exclude<
  NonNullable<DatePickerProps["value"]>,
  readonly unknown[]
>;

/**
 * How the app reads and shows what is typed into a form, from its own one
 * owner of each (the web app's `lib/dates` and `lib/money`): the frame holds
 * no second date or number format.
 */
export interface ChatFormInput {
  /** A "YYYY-MM-DD" day as the picker holds it, on its own calendar day. */
  toDay: (day: string | null | undefined) => PickerDay | null;
  /** The picked day as "YYYY-MM-DD". */
  fromDay: (value: PickerDay | null | undefined) => string | null;
  /** A typed quantity ("1.200,5") as a plain decimal ("1200.5"), or null
   * when it is not one above zero. */
  quantity: (text: string) => string | null;
  /** A plain decimal as people read it. */
  showQuantity: (value: string) => string;
}

/** A form's values as sent: each field's name, and its value plain. */
export type ChatFormValues = Record<string, string>;

/** What a decision block's press asks for: the way, and the words typed. */
export interface ChatDecision {
  approve: boolean;
  comment: string;
}

/** What a press came to, in the page's own words: the server's sentence once
 * it answered, or the page's refusal. `done: null` says nothing more. A
 * form's refusal may name the field the server refused, drawn on it. */
export type ChatBlockOutcome =
  | { done: ReactNode }
  | { error: ReactNode; field?: { name: string; message: string } };

/** The page's handlers: the frame starts nothing itself. */
export interface ChatBlockHandlers {
  onConfirm?: (
    turnKey: string,
    block: ChatConfirmBlock,
  ) => Promise<ChatBlockOutcome>;
  onChoose?: (
    turnKey: string,
    block: ChatChoiceBlock,
    value: string,
  ) => Promise<ChatBlockOutcome>;
  onDecide?: (
    turnKey: string,
    block: ChatDecisionBlock,
    decision: ChatDecision,
  ) => Promise<ChatBlockOutcome>;
  onSubmitForm?: (
    turnKey: string,
    block: ChatFormBlock,
    values: ChatFormValues,
  ) => Promise<ChatBlockOutcome>;
  /** Needed with `onSubmitForm`: without it a form cannot be filled in. */
  formInput?: ChatFormInput;
  /** Fetches a ready file's bytes through the page's
   * route, which checks access again. */
  onDownload?: (block: ChatFileBlock) => Promise<ChatBlockOutcome>;
  /** The steps the app registers for its cards. */
  stepKinds?: ChatStepKinds;
}

/** Said on a press the page offers no handler for. */
export const NOT_HANDLED = "Ở đây chưa làm được việc này.";

/** One press at a time, and none once it is done: a second click before the
 * first has drawn its loading state is dropped here, not by the button. */
function usePress() {
  const busy = useRef(false);
  const [pending, setPending] = useState<string | null>(null);
  const [done, setDone] = useState<{ key: string; said: ReactNode } | null>(
    null,
  );
  const [error, setError] = useState<ReactNode>(null);
  const press = async (
    key: string,
    run: () => Promise<ChatBlockOutcome>,
  ): Promise<ChatBlockOutcome | null> => {
    if (busy.current || done) return null;
    busy.current = true;
    setPending(key);
    setError(null);
    try {
      const outcome = await run();
      if ("done" in outcome) setDone({ key, said: outcome.done });
      else setError(outcome.error);
      return outcome;
    } finally {
      busy.current = false;
      setPending(null);
    }
  };
  return { pending, done, error, press };
}

/** A disabled control's reason, kept beside it where a tooltip cannot be
 * reached by touch. */
function Why({ reason }: { reason: string | null }) {
  return reason ? <Typography.Text>{reason}</Typography.Text> : null;
}

function ConfirmView({
  turnKey,
  block,
  answer,
  blocked,
  onConfirm,
}: {
  turnKey: string;
  block: ChatConfirmBlock;
  answer: string;
  blocked: string | null;
  onConfirm?: ChatBlockHandlers["onConfirm"];
}) {
  const { pending, done, error, press } = usePress();
  const reason = blocked ?? (onConfirm ? null : NOT_HANDLED);
  const off = done !== null || reason !== null;
  return (
    <Flex vertical gap={4}>
      {/* Said once: where the answer is the statement, the answer says it. */}
      {block.statement !== answer ? (
        <Typography.Paragraph className="mb-0! whitespace-pre-wrap">
          {block.statement}
        </Typography.Paragraph>
      ) : null}
      <Flex wrap gap={8} align="center">
        <Tooltip title={done ? null : reason}>
          <span>
            <Button
              type="primary"
              loading={pending !== null}
              disabled={off}
              onClick={() =>
                onConfirm &&
                void press("confirm", () => onConfirm(turnKey, block))
              }
            >
              {block.label}
            </Button>
          </span>
        </Tooltip>
        <Typography.Text>Phiên bản {block.subject_version}</Typography.Text>
      </Flex>
      {done ? null : <Why reason={reason} />}
      {done?.said ? (
        <Typography.Paragraph role="status" className="mb-0!">
          {done.said}
        </Typography.Paragraph>
      ) : null}
      {error}
    </Flex>
  );
}

function ChoiceView({
  turnKey,
  block,
  answer,
  blocked,
  onChoose,
}: {
  turnKey: string;
  block: ChatChoiceBlock;
  answer: string;
  blocked: string | null;
  onChoose?: ChatBlockHandlers["onChoose"];
}) {
  const { pending, done, error, press } = usePress();
  const reason = blocked ?? (onChoose ? null : NOT_HANDLED);
  return (
    <Flex vertical gap={4}>
      {block.prompt !== answer ? (
        <Typography.Text strong>{block.prompt}</Typography.Text>
      ) : null}
      <Flex wrap gap={8} role="group" aria-label={block.prompt}>
        {block.options.map((option) => (
          <Tooltip key={option.value} title={done ? null : reason}>
            <span>
              <Button
                type={done?.key === option.value ? "primary" : "default"}
                aria-pressed={done?.key === option.value}
                loading={pending === option.value}
                disabled={
                  done !== null ||
                  reason !== null ||
                  (pending !== null && pending !== option.value)
                }
                onClick={() =>
                  onChoose &&
                  void press(option.value, () =>
                    onChoose(turnKey, block, option.value),
                  )
                }
              >
                {option.label}
              </Button>
            </span>
          </Tooltip>
        ))}
      </Flex>
      {done ? null : <Why reason={reason} />}
      {done?.said ? (
        <Typography.Paragraph role="status" className="mb-0!">
          {done.said}
        </Typography.Paragraph>
      ) : null}
      {error}
    </Flex>
  );
}

/**
 * A decision in words, with its two ways and the comment it carries. A return
 * always asks for its reason; an approval asks for a comment where the type
 * requires one (the server refuses it otherwise). Nothing is sent until the
 * words are there, and the outcome shows only after the server's answer.
 */
function DecisionView({
  turnKey,
  block,
  answer,
  blocked,
  onDecide,
}: {
  turnKey: string;
  block: ChatDecisionBlock;
  answer: string;
  blocked: string | null;
  onDecide?: ChatBlockHandlers["onDecide"];
}) {
  const { pending, done, error, press } = usePress();
  const [comment, setComment] = useState("");
  const [missing, setMissing] = useState<string | null>(null);
  const reason = blocked ?? (onDecide ? null : NOT_HANDLED);
  const off = done !== null || reason !== null;
  const decide = (approve: boolean) => {
    if (!onDecide) return;
    const typed = comment.trim();
    if (!typed && (!approve || block.requires_comment)) {
      setMissing(
        approve
          ? `Ghi ý kiến trước khi bấm ${block.approve_label}.`
          : `Ghi lý do trả lại trước khi bấm ${block.return_label}.`,
      );
      return;
    }
    setMissing(null);
    void press(approve ? "approve" : "return", () =>
      onDecide(turnKey, block, { approve, comment: typed }),
    );
  };
  const label = block.requires_comment
    ? "Ý kiến (bắt buộc)"
    : "Ý kiến (bắt buộc khi trả lại)";
  return (
    <Flex vertical gap={4}>
      {block.statement !== answer ? (
        <Typography.Paragraph className="mb-0! whitespace-pre-wrap">
          {block.statement}
        </Typography.Paragraph>
      ) : null}
      <Input.TextArea
        aria-label={label}
        placeholder={label}
        value={comment}
        maxLength={2000}
        autoSize={{ minRows: 1, maxRows: 4 }}
        disabled={off || pending !== null}
        status={missing ? "error" : undefined}
        onChange={(event) => {
          setComment(event.target.value);
          if (missing) setMissing(null);
        }}
      />
      {missing ? (
        <Typography.Text type="danger" role="alert">
          {missing}
        </Typography.Text>
      ) : null}
      <Flex wrap gap={8} align="center">
        <Tooltip title={done ? null : reason}>
          <span>
            <Button
              type={done?.key === "return" ? "default" : "primary"}
              aria-pressed={done?.key === "approve"}
              loading={pending === "approve"}
              disabled={off || (pending !== null && pending !== "approve")}
              onClick={() => decide(true)}
            >
              {block.approve_label}
            </Button>
          </span>
        </Tooltip>
        <Tooltip title={done ? null : reason}>
          <span>
            <Button
              aria-pressed={done?.key === "return"}
              loading={pending === "return"}
              disabled={off || (pending !== null && pending !== "return")}
              onClick={() => decide(false)}
            >
              {block.return_label}
            </Button>
          </span>
        </Tooltip>
        {block.subject_version ? (
          <Typography.Text>Phiên bản {block.subject_version}</Typography.Text>
        ) : null}
      </Flex>
      {done ? null : <Why reason={reason} />}
      {done?.said ? (
        <Typography.Paragraph role="status" className="mb-0!">
          {done.said}
        </Typography.Paragraph>
      ) : null}
      {error}
    </Flex>
  );
}

/** Said on a submit with fields still to fix, once, where it is announced. */
export function fieldsToFix(count: number): string {
  return `Còn ${count} trường cần sửa`;
}

function decimalsOf(plain: string): number {
  return plain.split(".")[1]?.length ?? 0;
}

/** One field of a form, as its kind draws it; "bắt buộc" only on submit. */
function FormField({
  field,
  input,
}: {
  field: ChatFormField;
  input: ChatFormInput;
}) {
  const message = `Chưa điền ${field.label.charAt(0).toLowerCase()}${field.label.slice(1)}`;
  // Typed fields say "chưa điền" on submit only; a picker holds no half-typed
  // value, and its rule with an "onSubmit" trigger refused a day it held.
  const required = {
    required: true,
    message,
    validateTrigger: "onSubmit",
  };
  switch (field.kind) {
    case "date":
      return (
        <Form.Item
          name={field.name}
          label={field.label}
          rules={[{ required: true, message }]}
        >
          <DatePicker format="DD/MM/YYYY" />
        </Form.Item>
      );
    case "quantity":
      return (
        <Form.Item
          name={field.name}
          label={`${field.label} (${field.unit})`}
          extra={
            field.value
              ? `Hiện tại: ${input.showQuantity(field.value)} ${field.unit}`
              : undefined
          }
          rules={[
            { ...required, whitespace: true },
            {
              validator: (_, value: string | undefined) => {
                if (!value?.trim()) return Promise.resolve();
                const plain = input.quantity(value);
                return plain !== null && decimalsOf(plain) <= field.decimals
                  ? Promise.resolve()
                  : Promise.reject(
                      new Error(
                        `Số lượng phải là số lớn hơn 0, tối đa ${field.decimals} chữ số thập phân`,
                      ),
                    );
              },
            },
          ]}
        >
          <Input inputMode="decimal" className="max-w-40" />
        </Form.Item>
      );
    case "text":
      return (
        <Form.Item
          name={field.name}
          label={field.label}
          rules={[{ ...required, whitespace: true }]}
        >
          <Input maxLength={field.max_length} showCount />
        </Form.Item>
      );
  }
}

/**
 * A few typed values in place of words: checked on blur,
 * the count of fields to fix said once on a submit that has some, sent once
 * with each value plain, and the outcome only after the server's answer. A
 * field the server refused shows its sentence on that field.
 */
function FormView({
  turnKey,
  block,
  answer,
  blocked,
  onSubmitForm,
  formInput,
}: {
  turnKey: string;
  block: ChatFormBlock;
  answer: string;
  blocked: string | null;
  onSubmitForm?: ChatBlockHandlers["onSubmitForm"];
  formInput?: ChatFormInput;
}) {
  const { pending, done, error, press } = usePress();
  const [form] = Form.useForm<Record<string, unknown>>();
  const [failed, setFailed] = useState(0);
  const reason = blocked ?? (onSubmitForm && formInput ? null : NOT_HANDLED);
  const off = done !== null || reason !== null;
  const initial = Object.fromEntries(
    block.fields.map((field) => [
      field.name,
      field.kind === "date"
        ? (formInput?.toDay(field.value) ?? null)
        : field.kind === "text"
          ? (field.value ?? "")
          : "",
    ]),
  );
  const submit = (values: Record<string, unknown>) => {
    if (!onSubmitForm || !formInput) return;
    setFailed(0);
    const sent: ChatFormValues = Object.fromEntries(
      block.fields.map((field) => {
        const value = values[field.name];
        if (field.kind === "date")
          return [
            field.name,
            formInput.fromDay(value as PickerDay | null) ?? "",
          ];
        const text = typeof value === "string" ? value.trim() : "";
        return [
          field.name,
          field.kind === "quantity" ? (formInput.quantity(text) ?? text) : text,
        ];
      }),
    );
    void press("form", () => onSubmitForm(turnKey, block, sent)).then(
      (outcome) => {
        if (outcome && "error" in outcome && outcome.field)
          form.setFields([
            { name: outcome.field.name, errors: [outcome.field.message] },
          ]);
      },
    );
  };
  return (
    <Flex vertical gap={4}>
      {block.prompt !== answer ? (
        <Typography.Text strong>{block.prompt}</Typography.Text>
      ) : null}
      {failed ? (
        <Alert type="error" showIcon title={fieldsToFix(failed)} />
      ) : null}
      {formInput ? (
        <Form
          form={form}
          layout="vertical"
          aria-label={block.prompt}
          validateTrigger="onBlur"
          scrollToFirstError={{ focus: true }}
          initialValues={initial}
          disabled={off || pending !== null}
          onFinishFailed={({ errorFields }) => setFailed(errorFields.length)}
          onFinish={submit}
        >
          {block.fields.map((field) => (
            <FormField key={field.name} field={field} input={formInput} />
          ))}
        </Form>
      ) : null}
      <Flex wrap gap={8} align="center">
        <Tooltip title={done ? null : reason}>
          <span>
            <Button
              type="primary"
              loading={pending !== null}
              disabled={off}
              onClick={() => form.submit()}
            >
              {block.submit_label}
            </Button>
          </span>
        </Tooltip>
        <Typography.Text>Phiên bản {block.subject_version}</Typography.Text>
      </Flex>
      {done ? null : <Why reason={reason} />}
      {done?.said ? (
        <Typography.Paragraph role="status" className="mb-0!">
          {done.said}
        </Typography.Paragraph>
      ) : null}
      {error}
    </Flex>
  );
}

function CardView({ block }: { block: ChatCardBlock }) {
  return (
    <Card
      size="small"
      title={block.title}
      extra={
        block.link ? (
          <Typography.Link href={block.link}>Mở</Typography.Link>
        ) : null
      }
    >
      {block.fields.length ? (
        <Descriptions
          size="small"
          column={1}
          items={block.fields.map((field, index) => ({
            key: String(index),
            label: field.label,
            // A drafted mail's body keeps its lines and blank lines.
            children: (
              <span style={{ whiteSpace: "pre-wrap" }}>{field.value}</span>
            ),
          }))}
        />
      ) : null}
    </Card>
  );
}

function TableView({ block }: { block: ChatTableBlock }) {
  return (
    <Table
      size="small"
      rowKey="key"
      pagination={false}
      scroll={{ x: "max-content" }}
      locale={{ emptyText: "Không có dòng nào" }}
      columns={block.columns.map((title, index) => ({
        key: String(index),
        title,
        dataIndex: String(index),
      }))}
      dataSource={block.rows.map((row, index) => ({
        key: String(index),
        ...Object.fromEntries(row.map((cell, at) => [String(at), cell])),
      }))}
    />
  );
}

/** A step's card: what it is for, open or done, the app's own press while
 * open, and how it works on click. A step the app registered no kind for
 * says so, never guessing a press. */
function StepView({
  block,
  blocked,
  kinds,
}: {
  block: ChatStepBlock;
  blocked: string | null;
  kinds?: ChatStepKinds;
}) {
  const kind = kinds?.[block.step];
  if (!kind) return <Typography.Text>{NOT_HANDLED}</Typography.Text>;
  const done = block.state === "done";
  return (
    <Card
      size="small"
      role="group"
      aria-label={kind.title}
      title={
        <Flex align="center" gap={4} className="min-w-0 whitespace-normal">
          <span>{kind.title}</span>
          {kind.detail && !done ? (
            <InfoTip label={`Giải thích: ${kind.title}`}>{kind.detail}</InfoTip>
          ) : null}
        </Flex>
      }
      extra={
        <StatusTag tone={done ? "ok" : "pri"}>
          {done ? "Đã xong" : "Việc của bạn"}
        </StatusTag>
      }
    >
      {done ? (
        <Typography.Text>{kind.done}</Typography.Text>
      ) : (
        kind.render(block, blocked)
      )}
    </Card>
  );
}

/** A file's size as people read it: KB below a megabyte, else MB. */
export function fileSize(bytes: number): string {
  if (bytes < 1024 * 1024)
    return `${Math.max(1, Math.round(bytes / 1024)).toLocaleString("vi-VN")} KB`;
  return `${(bytes / (1024 * 1024)).toLocaleString("vi-VN", { maximumFractionDigits: 1 })} MB`;
}

/** Where a file stands, in words. */
const FILE_STATE: Record<ChatFileBlock["state"], string> = {
  scanning: "Đang kiểm tra và đọc tệp",
  ready: "Đã đọc xong",
  refused: "Không nhận",
};

/** Said where a file is not ready, on the disabled download. */
const NOT_READY = "Tệp chỉ tải về được khi đã quét và đọc xong.";

/**
 * A file attached in the chat: its name, size and state; a refused one says
 * why. "Tải về" fetches a ready one through the page, again as often as
 * pressed, one press at a time; offline, not ready, or where the page takes
 * no download, it is disabled with the reason.
 */
export function FileView({
  block,
  blocked,
  onDownload,
}: {
  block: ChatFileBlock;
  blocked: string | null;
  onDownload?: ChatBlockHandlers["onDownload"];
}) {
  const busy = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const reason =
    block.state !== "ready"
      ? NOT_READY
      : (blocked ?? (onDownload ? null : NOT_HANDLED));
  const download = async () => {
    if (!onDownload || busy.current) return;
    busy.current = true;
    setPending(true);
    setError(null);
    try {
      const outcome = await onDownload(block);
      if ("error" in outcome) setError(outcome.error);
    } finally {
      busy.current = false;
      setPending(false);
    }
  };
  return (
    <Flex vertical gap={4} role="group" aria-label={`Tệp ${block.name}`}>
      <Flex wrap gap={8} align="center">
        <PaperClipOutlined aria-hidden />
        <Typography.Text strong className="break-all">
          {block.name}
        </Typography.Text>
        <Typography.Text>{fileSize(block.size_bytes)}</Typography.Text>
        <Tag
          color={
            block.state === "ready"
              ? "success"
              : block.state === "refused"
                ? "error"
                : "processing"
          }
          icon={
            block.state === "scanning" ? <LoadingOutlined aria-hidden /> : null
          }
        >
          {FILE_STATE[block.state]}
        </Tag>
        {block.state === "ready" ? (
          <Tooltip title={reason}>
            <span>
              <Button
                icon={<DownloadOutlined aria-hidden />}
                loading={pending}
                disabled={reason !== null}
                onClick={() => void download()}
              >
                Tải về
              </Button>
            </span>
          </Tooltip>
        ) : null}
      </Flex>
      {block.state === "refused" && block.reason ? (
        <Typography.Text type="danger">{block.reason}</Typography.Text>
      ) : null}
      {block.state === "ready" ? <Why reason={reason} /> : null}
      {error}
    </Flex>
  );
}

/**
 * The blocks under one answer, in the order the server sent them. A press
 * calls the page's handler with the block; while offline (`blocked`) or
 * where the page has no handler, the control is disabled with the reason.
 */
export function ChatBlocks({
  turnKey,
  blocks,
  answer,
  blocked,
  onConfirm,
  onChoose,
  onDecide,
  onSubmitForm,
  formInput,
  onDownload,
  stepKinds,
}: {
  turnKey: string;
  blocks: ChatBlock[];
  answer: string;
  blocked: string | null;
} & ChatBlockHandlers) {
  return (
    <Flex vertical gap={8}>
      {blocks.map((block, index) => {
        const key = `${block.type}-${index}`;
        switch (block.type) {
          case "confirm":
            return (
              <ConfirmView
                key={key}
                turnKey={turnKey}
                block={block}
                answer={answer}
                blocked={blocked}
                onConfirm={onConfirm}
              />
            );
          case "choice":
            return (
              <ChoiceView
                key={key}
                turnKey={turnKey}
                block={block}
                answer={answer}
                blocked={blocked}
                onChoose={onChoose}
              />
            );
          case "decision":
            return (
              <DecisionView
                key={key}
                turnKey={turnKey}
                block={block}
                answer={answer}
                blocked={blocked}
                onDecide={onDecide}
              />
            );
          case "form":
            return (
              <FormView
                key={key}
                turnKey={turnKey}
                block={block}
                answer={answer}
                blocked={blocked}
                onSubmitForm={onSubmitForm}
                formInput={formInput}
              />
            );
          case "card":
            return <CardView key={key} block={block} />;
          case "table":
            return <TableView key={key} block={block} />;
          case "file":
            return (
              <FileView
                key={key}
                block={block}
                blocked={blocked}
                onDownload={onDownload}
              />
            );
          case "step":
            return (
              <StepView
                key={key}
                block={block}
                blocked={blocked}
                kinds={stepKinds}
              />
            );
        }
      })}
    </Flex>
  );
}
