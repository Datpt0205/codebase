"use client";

import {
  createContext,
  forwardRef,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type ComponentProps,
  type ReactNode,
} from "react";
import {
  Alert,
  Avatar,
  Button,
  Flex,
  Input,
  Mentions,
  Skeleton,
  Space,
  Tag,
  theme,
  Tooltip,
  Typography,
  Upload,
} from "antd";
import {
  BulbOutlined,
  LinkOutlined,
  MessageOutlined,
  PaperClipOutlined,
  RobotOutlined,
  UserOutlined,
} from "@ant-design/icons";
// One component per path: the package's index also loads its diagram and
// code renderers (mermaid), which no chat here draws.
import ActionsCopy from "@ant-design/x/es/actions/ActionsCopy";
import Bubble from "@ant-design/x/es/bubble";
import Prompts from "@ant-design/x/es/prompts";
import Sender from "@ant-design/x/es/sender";
import Think from "@ant-design/x/es/think";
import ThoughtChain from "@ant-design/x/es/thought-chain";
import Welcome from "@ant-design/x/es/welcome";
import XProvider from "@ant-design/x/es/x-provider";
import type { Locale } from "@ant-design/x/es/locale";
import {
  AnswerRatingControl,
  type AnswerRating,
  type RateHandler,
} from "./answer-rating";
import {
  ChatBlocks,
  FileView,
  type ChatBlock,
  type ChatBlockHandlers,
  type ChatBlockOutcome,
  type ChatFileBlock,
} from "./chat-blocks";
import { CHAT, chatTheme } from "./theme";

/** Ant Design X ships no Vietnamese: the words it draws itself, in ours. */
const VI_VN: Locale = {
  locale: "vi",
  Conversations: { create: "Phiên mới" },
  Sender: { stopLoading: "Dừng", speechRecording: "Đang ghi âm" },
  Actions: {
    feedbackLike: "Hữu ích",
    feedbackDislike: "Chưa đúng",
    audio: "Phát âm thanh",
    audioRunning: "Đang phát",
    audioError: "Không phát được",
    audioLoading: "Đang tải âm thanh",
  },
  Bubble: { editableOk: "Xong", editableCancel: "Hủy" },
  Mermaid: {
    zoomIn: "Phóng to",
    zoomOut: "Thu nhỏ",
    zoomReset: "Về cỡ gốc",
    download: "Tải về",
    code: "Mã",
    image: "Hình",
  },
  Folder: {
    selectFile: "Chọn một tệp",
    loadError: "Không tải được tệp",
    noService: "Chưa cấu hình dịch vụ đọc tệp",
    loadFailed: "Không tải được tệp",
  },
};

/** What the worker did to answer, as the server says it: never invented here. */
export interface ChatStep {
  key: string;
  title: string;
  description?: string;
}

export interface ChatTurn {
  key: string;
  /** The worker's own message, a notice no question asked for: drawn as the worker's, marked "Thông báo", with no question
   * before it and nothing to rate. Its `question` is empty. */
  notice?: boolean;
  /** A question the worker never answered (its server stopped, or the person
   * left): drawn as asked, then one line saying so with the turn's `action`
   * (asking it again) beside it. Its `answer` is empty. */
  unanswered?: boolean;
  question: string;
  answer: string;
  /** The model worded the answer ("Máy viết"); else code's own sentence. */
  byModel: boolean;
  steps: ChatStep[];
  /** The records the answer rests on, each a link the app renders. */
  cites: { key: string; label: ReactNode }[];
  /** A control the app offers under the answer (a case page's own button),
   * with that page's gate and API; the chat itself starts nothing. */
  action?: ReactNode;
  /** The server's typed blocks under the answer: a press
   * calls the page's `onConfirm`, `onChoose`, `onDecide` or `onSubmitForm`. */
  blocks?: ChatBlock[];
  /** The next questions the server offers, drawn under
   * the last answer only; a press asks one as written. */
  suggestions?: string[];
  /** How the person rated the answer, as the server keeps it; null: not rated. */
  rating?: AnswerRating | null;
  /** The colleagues the question named with "@", by
   * name, as the server kept them. */
  mentioned?: string[];
}

/** A colleague who may be named with "@" here. */
export interface ChatMentionable {
  id: string;
  name: string;
}

/** Who may be named with "@" in this conversation, as the server lists
 * them, and how a typed name finds them (the app's own search, so "@binh"
 * finds "Bình"). */
export interface ChatMentions {
  people: ChatMentionable[];
  matches: (typed: string, name: string) => boolean;
}

/** Files attached in this conversation, as the server
 * lists them, and attaching one more. */
export interface ChatAttachments {
  files: ChatFileBlock[];
  /** The file extensions the server reads (".pdf"), for the picker. */
  accept: string[];
  /** Sends one picked file; an error outcome says why it was refused. */
  onAttach: (file: File) => Promise<ChatBlockOutcome>;
}

/** The turn being answered, as far as it has come. */
export interface ChatLive {
  steps: ChatStep[];
  answer: string;
}

export interface AssistantChatProps extends ChatBlockHandlers {
  /** The worker's name as people call it: "DW Mẫu". */
  worker: string;
  /** What it answers, said before anyone asks; leave it out where the page
   * header says it already. */
  catalog?: string;
  examples: string[];
  turns: ChatTurn[];
  /** The session's turns are loading. */
  loading?: boolean;
  /** A question is being answered. */
  pending?: boolean;
  /** How far the answer has come, while ``pending``. */
  live?: ChatLive | null;
  /** Stops the answer being written. */
  onStop?: () => void;
  question: string;
  onQuestion: (value: string) => void;
  /** Asks ``question``; ``mentions``: the ids of the colleagues it still
   * names with "@" as picked from the list. */
  onAsk: (question: string, mentions: string[]) => void;
  maxLength: number;
  /** Why asking is not possible now (offline, no scope), shown in words. */
  blocked?: string | null;
  /** The last refusal, in the server's words. */
  error?: ReactNode;
  /** Keeps a rating of an answer; left out where the
   * page keeps none, and then no rating is offered. */
  onRate?: RateHandler;
  /** Who may be named with "@"; left out where nobody
   * can be, and then "@" is plain text. */
  mentions?: ChatMentions;
  /** Files attached here; left out where nothing can be
   * attached, and then the box has no clip. */
  attachments?: ChatAttachments;
}

interface MentionOption {
  value: string;
  label: string;
  id: string;
}

/** One option per person, its text unique: a name two people share is
 * told apart by a number, so a pick names exactly one of them. */
function mentionOptions(people: ChatMentionable[]): MentionOption[] {
  const seen = new Map<string, number>();
  return people.map((person) => {
    const n = (seen.get(person.name) ?? 0) + 1;
    seen.set(person.name, n);
    const value = n === 1 ? person.name : `${person.name} (${n})`;
    return { value, label: value, id: person.id };
  });
}

/**
 * The ids of the picks the text still names. A pick counts only where its
 * whole text stands after "@" and no letter or digit runs on ("@An" is not
 * in "@Anh"), and the longest is matched first and taken out, so "@Bình
 * (2)" does not also name "Bình" once "@Bình" itself was deleted.
 */
function namedIn(text: string, picked: Record<string, string>): string[] {
  let rest = text;
  const ids: string[] = [];
  const longestFirst = Object.entries(picked).sort(
    ([a], [b]) => b.length - a.length,
  );
  for (const [value, id] of longestFirst) {
    const escaped = value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const pattern = new RegExp(`@${escaped}(?![\\p{L}\\p{M}\\p{N}])`, "gu");
    const left = rest.replace(pattern, " ");
    if (left !== rest) {
      ids.push(id);
      rest = left;
    }
  }
  return ids;
}

interface MentionSlot {
  label: string;
  options: MentionOption[];
  matches: (typed: string, name: string) => boolean;
  onPick: (value: string) => void;
}

const MentionSlotContext = createContext<MentionSlot | null>(null);

type TextAreaProps = ComponentProps<typeof Input.TextArea>;
type MentionsProps = ComponentProps<typeof Mentions>;

/**
 * The Sender's box, with "@" opening the list of who may be named (antd
 * `Mentions`). Enter while the list is open picks the
 * person and never sends: the box calls `onPressEnter` before `onKeyDown`
 * only while its list is closed, so an Enter that came with no
 * `onPressEnter` is the list's, and the Sender never hears it (measured in
 * `assistant-chat.test.tsx`).
 */
const MentionInput = forwardRef<unknown, TextAreaProps>(
  function MentionInput(props, ref) {
    const slot = useContext(MentionSlotContext);
    const enter = useRef(false);
    if (!slot) return null;
    const { onChange, onKeyDown, value, className, style, ...rest } = props;
    return (
      <Mentions
        {...(rest as MentionsProps)}
        // No ring of its own inside the Sender's frame: the
        // Sender takes it off its own textarea, but Mentions draws one on its
        // wrapper, which the Sender's rule does not reach.
        style={{ ...style, outline: "none" }}
        // The Sender's input class on the textarea itself, never the
        // wrapper: it cancels a press on anything else, and a box pressed
        // without it never takes the caret (STG bug 1).
        classNames={{ textarea: className }}
        ref={ref as MentionsProps["ref"]}
        aria-label={slot.label}
        value={typeof value === "string" ? value : ""}
        options={slot.options.map(({ value: text, label }) => ({
          value: text,
          label,
        }))}
        filterOption={(typed, option) =>
          slot.matches(typed, String(option?.value ?? ""))
        }
        notFoundContent="Không có ai khớp tên này trong số người đọc được hồ sơ"
        onSelect={(option) => slot.onPick(String(option.value ?? ""))}
        onChange={(text) =>
          onChange?.({
            target: { value: text },
          } as unknown as ChangeEvent<HTMLTextAreaElement>)
        }
        onPressEnter={() => {
          enter.current = true;
        }}
        onKeyDown={(event) => {
          const picking = event.key === "Enter" && !enter.current;
          enter.current = false;
          if (!picking) onKeyDown?.(event as never);
        }}
      />
    );
  },
);

/** The nearest ancestor that scrolls itself (a drawer's body, a side
 * panel), never the page: following the newest turn must not move the case
 * the person is reading. */
function scroller(el: HTMLElement): HTMLElement | null {
  for (
    let p = el.parentElement;
    p && p !== document.body;
    p = p.parentElement
  ) {
    const y = getComputedStyle(p).overflowY;
    if ((y === "auto" || y === "scroll") && p.scrollHeight > p.clientHeight) {
      return p;
    }
  }
  return null;
}

/** A finished step and the one under way, as `ThoughtChain` draws them. */
function chainOf(steps: ChatStep[], running: boolean) {
  return steps.map((step, index) => ({
    key: step.key,
    title: step.title,
    description: step.description,
    status:
      running && index === steps.length - 1
        ? ("loading" as const)
        : ("success" as const),
  }));
}

/**
 * One chat frame for every worker's Q&A, on Ant Design X (CLAUDE.md "Web UI"): the person's question on the right; the worker's answer on the
 * left with "Máy viết" when the model worded it, what it did to answer
 * (`steps`, from the server) and the records it rests on. Enter sends,
 * Shift+Enter breaks the line, never mid-composition (the `Sender` waits for
 * Telex and Gboard). Domain-neutral: the app says what a step and a record
 * are, and links them.
 *
 * Drawn like an agent at work (antd and Ant Design X parts
 * only): avatars for the worker and the person; while answering, a `Think`
 * panel whose `ThoughtChain` shows the server's steps as they arrive, the
 * one under way loading; once answered, the steps fold into "đã làm gì", and
 * the answer can be copied. Every step shown is one the server sent: the
 * frame never invents progress.
 *
 * Told apart without reading every word (a reader's own words: "all
 * black and white"), in theme tokens only: the person's questions on the
 * primary tint, on the right; the worker's answers on the page's neutral
 * surface with a border, on the left; what it did, smaller and muted; the
 * questions to ask next as chips; the box's count inside the box, which
 * stays at the foot of the frame however short the conversation is.
 */
export function AssistantChat({
  worker,
  catalog,
  examples,
  turns,
  loading = false,
  pending = false,
  live = null,
  onStop,
  question,
  onQuestion,
  onAsk,
  maxLength,
  blocked = null,
  error,
  onConfirm,
  onChoose,
  onDecide,
  onSubmitForm,
  formInput,
  onRate,
  mentions,
  attachments,
  onDownload,
  stepKinds,
}: AssistantChatProps) {
  // The input has a name of its own: a placeholder is no label.
  const Labelled = useMemo(
    () =>
      function LabelledInput(props: ComponentProps<typeof Input.TextArea>) {
        return (
          <Input.TextArea {...props} aria-label={`Câu hỏi cho ${worker}`} />
        );
      },
    [worker],
  );
  // The people picked from the "@" list, by the text each pick wrote; a
  // name deleted from the box is no longer named.
  const options = useMemo(
    () => mentionOptions(mentions?.people ?? []),
    [mentions?.people],
  );
  // The question sent leaves the box at once and shows as asked while it is
  // answered; when no answer lands (stopped, refused) it
  // goes back into the box, so nothing typed is lost.
  const [sent, setSent] = useState<{ text: string; turns: number } | null>(
    null,
  );
  const [picked, setPicked] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!question && !sent) setPicked({});
  }, [question, sent]);
  const named = (text: string) => namedIn(text, picked);
  const ask = (text: string) => {
    const trimmed = text.trim().slice(0, maxLength);
    if (!trimmed || pending || blocked) return;
    setSent({ text: trimmed, turns: turns.length });
    onAsk(trimmed, named(trimmed));
    onQuestion("");
  };
  useEffect(() => {
    if (pending || !sent) return;
    if (turns.length === sent.turns && !question) onQuestion(sent.text);
    setSent(null);
    // Settled when the answer is: `pending` going false.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, sent]);
  // The question a press asks shows as asked while it is answered. Offline,
  // the item is disabled and its press never arrives (measured: `Prompts`
  // drops `onItemClick` on a disabled item).
  const askPicked = (text: string) => {
    if (pending) return;
    onQuestion(text.slice(0, maxLength));
    ask(text);
  };
  // Offered under the last answer only, and not while one is coming.
  // The questions offered next sit under the last answer, never a notice.
  const last = turns.filter((turn) => !turn.notice).at(-1);
  const { token } = theme.useToken();
  // The chat's tokens (`CHAT` in theme.ts); each text pair is one
  // `theme.test.ts` measures.
  const askedStyles = {
    root: { maxWidth: "100%" },
    body: { minWidth: 0 },
    content: {
      overflowWrap: "anywhere" as const,
      background: CHAT.userBubbleBg,
      border: `${token.lineWidth}px ${token.lineType} ${CHAT.userBubbleBorder}`,
      color: CHAT.userBubbleText,
    },
  };
  // A bubble is as wide as the frame lets it be, never as wide as what it
  // holds: a table or a long code scrolls or wraps inside it.
  const answerStyles = {
    root: { maxWidth: "100%" },
    body: { minWidth: 0 },
    content: {
      background: CHAT.assistantBubbleBg,
      borderColor: CHAT.assistantBubbleBorder,
      color: CHAT.assistantBubbleText,
    },
  };
  const stepsStyles = {
    status: { fontSize: token.fontSizeSM, color: CHAT.metaText },
    content: { fontSize: token.fontSizeSM, color: CHAT.metaText },
  };
  const chipStyles = {
    item: {
      background: CHAT.promptBg,
      borderColor: CHAT.promptBorder,
      paddingBlock: token.paddingXXS,
      paddingInline: token.paddingSM,
    },
    itemContent: { color: CHAT.promptText },
  };
  // The newest turn stays in view: whenever the frame changes size (a turn
  // added, words arriving, a hidden tab shown), its own scroll box goes to
  // the end.
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const follow = new ResizeObserver(() => {
      const box = scroller(el);
      if (box) box.scrollTop = box.scrollHeight;
    });
    follow.observe(el);
    return () => follow.disconnect();
  }, []);
  const workerAvatar = (size?: number) => (
    <Avatar
      size={size}
      icon={<RobotOutlined aria-hidden />}
      style={{ backgroundColor: CHAT.avatarBg }}
    />
  );
  const personAvatar = <Avatar icon={<UserOutlined aria-hidden />} />;
  const answerText = (text: string) => (
    <Typography.Paragraph className="mb-0! whitespace-pre-wrap wrap-anywhere">
      {text}
    </Typography.Paragraph>
  );
  const asked = (text: string, mentioned: string[] = []) => (
    <Bubble
      placement="end"
      avatar={personAvatar}
      variant="filled"
      shape="corner"
      styles={askedStyles}
      content={text}
      footer={
        mentioned.length ? (
          <Space size={4} wrap>
            <Typography.Text>Đã nhắc:</Typography.Text>
            {mentioned.map((name) => (
              <Tag key={name} icon={<UserOutlined aria-hidden />}>
                {name}
              </Tag>
            ))}
          </Space>
        ) : undefined
      }
    />
  );
  // One file sent at a time; a refusal stays until the next is picked.
  const [attaching, setAttaching] = useState(false);
  const [attachError, setAttachError] = useState<ReactNode>(null);
  const attach = async (file: File) => {
    if (!attachments || attaching || blocked) return;
    setAttaching(true);
    setAttachError(null);
    try {
      const outcome = await attachments.onAttach(file);
      if ("error" in outcome) setAttachError(outcome.error);
    } finally {
      setAttaching(false);
    }
  };
  // Files in the conversation's order (a file stayed under
  // the last answer while new ones went above it). A file an answer shows is
  // drawn with that answer only; one attached on this visit, after the turns
  // there were when it came; the rest, attached earlier, at the top.
  const carried = new Set(
    turns.flatMap((turn) =>
      (turn.blocks ?? []).flatMap((b) =>
        b.type === "file" ? [b.file_id] : [],
      ),
    ),
  );
  const [arrived, setArrived] = useState<Record<string, number>>({});
  const seen = useRef<Set<string> | null>(null);
  const fileIds = (attachments?.files ?? []).map((f) => f.file_id).join(",");
  useEffect(() => {
    if (!attachments) return;
    const ids = attachments.files.map((f) => f.file_id);
    if (seen.current === null) {
      seen.current = new Set(ids);
      return;
    }
    const known = seen.current;
    const fresh = ids.filter((id) => !known.has(id));
    if (!fresh.length) return;
    for (const id of fresh) known.add(id);
    setArrived((all) => ({
      ...all,
      ...Object.fromEntries(fresh.map((id) => [id, turns.length])),
    }));
    // A file is placed once, when it first appears.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fileIds]);
  const loose = (attachments?.files ?? []).filter(
    (f) => !carried.has(f.file_id),
  );
  const filesAt = (at: number | null) =>
    loose.filter((f) => (arrived[f.file_id] ?? null) === at);
  const fileList = (files: ChatFileBlock[]) =>
    files.length ? (
      <Flex vertical gap={8} role="region" aria-label="Tệp đính kèm">
        <Typography.Text strong>Tệp đính kèm</Typography.Text>
        {files.map((file) => (
          <FileView
            key={file.file_id}
            block={file}
            blocked={blocked}
            onDownload={onDownload}
          />
        ))}
      </Flex>
    ) : null;
  const filesItem = (at: number) => {
    const list = fileList(filesAt(at));
    return list ? <li key={`files-${at}`}>{list}</li> : null;
  };
  const clip = attachments ? (
    <Tooltip title={blocked}>
      <span>
        <Upload
          accept={attachments.accept.join(",")}
          multiple={false}
          showUploadList={false}
          disabled={blocked !== null || attaching}
          beforeUpload={(file) => {
            void attach(file);
            return false;
          }}
        >
          <Button
            type="text"
            icon={<PaperClipOutlined aria-hidden />}
            aria-label="Đính kèm tệp"
            loading={attaching}
            disabled={blocked !== null || attaching}
          />
        </Upload>
      </span>
    </Tooltip>
  ) : undefined;
  const slot: MentionSlot | null = mentions
    ? {
        label: `Câu hỏi cho ${worker}`,
        options,
        matches: mentions.matches,
        onPick: (value) => {
          const person = options.find((o) => o.value === value);
          if (person)
            setPicked((earlier) => ({ ...earlier, [value]: person.id }));
        },
      }
    : null;

  return (
    <XProvider locale={VI_VN} theme={chatTheme}>
      <Flex
        vertical
        gap={12}
        ref={root}
        className="min-w-0"
        style={{ flex: 1 }}
      >
        {loading ? (
          <Skeleton active avatar paragraph={{ rows: 4 }} />
        ) : turns.length === 0 && !pending ? (
          <Flex vertical gap={12}>
            <Welcome
              icon={workerAvatar(48)}
              title={`Hỏi đáp ${worker}`}
              description={catalog}
            />
            <Prompts
              title={
                <Space size={6}>
                  <BulbOutlined aria-hidden />
                  <span>Thử hỏi</span>
                </Space>
              }
              wrap
              styles={chipStyles}
              items={examples.map((text) => ({
                key: text,
                icon: <MessageOutlined aria-hidden />,
                description: text,
              }))}
              onItemClick={({ data }) => ask(String(data.description ?? ""))}
            />
            {fileList(loose)}
          </Flex>
        ) : (
          <>
            {fileList(filesAt(null))}
            <ol
              className="m-0 flex list-none flex-col gap-3 p-0"
              aria-label="Các lượt hỏi đáp"
              aria-live="polite"
              aria-busy={pending}
            >
              {filesItem(0)}
              {turns.map((turn, index) => [
                <li key={turn.key}>
                  <Flex vertical gap={8}>
                    {turn.notice ? null : asked(turn.question, turn.mentioned)}
                    {turn.unanswered ? (
                      <Flex align="center" gap={8} wrap role="status">
                        <Typography.Text type="secondary">
                          {worker} chưa trả lời câu này.
                        </Typography.Text>
                        {turn.action}
                      </Flex>
                    ) : (
                      <Bubble
                        placement="start"
                        avatar={workerAvatar()}
                        variant="outlined"
                        shape="corner"
                        styles={answerStyles}
                        header={
                          <Flex vertical gap={6}>
                            <Space size={4}>
                              <Typography.Text strong>{worker}</Typography.Text>
                              {turn.notice ? <Tag>Thông báo</Tag> : null}
                              {turn.byModel ? (
                                <Tag icon={<RobotOutlined aria-hidden />}>
                                  Máy viết
                                </Tag>
                              ) : null}
                            </Space>
                            {turn.steps.length ? (
                              <Think
                                title={`${worker} đã làm gì · ${turn.steps.length} bước`}
                                defaultExpanded={false}
                                styles={stepsStyles}
                              >
                                <ThoughtChain
                                  items={chainOf(turn.steps, false)}
                                />
                              </Think>
                            ) : null}
                          </Flex>
                        }
                        content={turn.answer}
                        contentRender={answerText}
                        footer={
                          <Flex vertical gap={6} className="min-w-0">
                            <Flex align="center" gap={8} wrap>
                              <ActionsCopy
                                text={turn.answer}
                                aria-label="Sao chép câu trả lời"
                              />
                              {turn.cites.length ? (
                                <Space wrap size={4}>
                                  <Typography.Text>
                                    <LinkOutlined aria-hidden /> Căn cứ:
                                  </Typography.Text>
                                  {turn.cites.map((cite) => (
                                    <span key={cite.key}>{cite.label}</span>
                                  ))}
                                </Space>
                              ) : null}
                            </Flex>
                            {onRate && !turn.notice ? (
                              <AnswerRatingControl
                                turnKey={turn.key}
                                rating={turn.rating ?? null}
                                blocked={blocked}
                                onRate={onRate}
                              />
                            ) : null}
                            {turn.action ?? null}
                            {turn.blocks?.length ? (
                              <ChatBlocks
                                turnKey={turn.key}
                                blocks={turn.blocks}
                                answer={turn.answer}
                                blocked={blocked}
                                onConfirm={onConfirm}
                                onChoose={onChoose}
                                onDecide={onDecide}
                                onSubmitForm={onSubmitForm}
                                formInput={formInput}
                                onDownload={onDownload}
                                stepKinds={stepKinds}
                              />
                            ) : null}
                            {turn === last &&
                            !pending &&
                            turn.suggestions?.length ? (
                              <Prompts
                                title={
                                  <Space size={6}>
                                    <BulbOutlined aria-hidden />
                                    <span>Hỏi tiếp</span>
                                  </Space>
                                }
                                wrap
                                styles={chipStyles}
                                items={turn.suggestions.map((text) => ({
                                  key: text,
                                  icon: <MessageOutlined aria-hidden />,
                                  description: text,
                                  disabled: blocked !== null,
                                }))}
                                onItemClick={({ data }) =>
                                  askPicked(String(data.description ?? ""))
                                }
                              />
                            ) : null}
                          </Flex>
                        }
                      />
                    )}
                  </Flex>
                </li>,
                filesItem(index + 1),
              ])}
              {pending ? (
                // The question just asked, and that the worker is on it: a
                // first answer can take a minute while the model loads.
                <li>
                  <Flex vertical gap={8}>
                    {(sent?.text ?? question.trim())
                      ? asked(sent?.text ?? question.trim())
                      : null}
                    <Think
                      styles={stepsStyles}
                      title={
                        <Typography.Text role="status">
                          {live?.steps.at(-1)?.title ??
                            `${worker} đang trả lời…`}
                        </Typography.Text>
                      }
                      loading
                      blink
                      defaultExpanded
                    >
                      {live?.steps.length ? (
                        <ThoughtChain items={chainOf(live.steps, true)} />
                      ) : null}
                    </Think>
                    {live?.answer ? (
                      <Bubble
                        placement="start"
                        avatar={workerAvatar()}
                        variant="outlined"
                        shape="corner"
                        styles={answerStyles}
                        header={
                          <Typography.Text strong>{worker}</Typography.Text>
                        }
                        content={live.answer}
                        streaming
                        contentRender={answerText}
                      />
                    ) : (
                      <Bubble
                        placement="start"
                        avatar={workerAvatar()}
                        variant="outlined"
                        shape="corner"
                        styles={answerStyles}
                        loading
                        content=""
                      />
                    )}
                  </Flex>
                </li>
              ) : null}
            </ol>
          </>
        )}
        {/* The box stays in view at the foot of the frame: pushed down when
            the conversation is short, held there while it scrolls. */}
        <Flex
          vertical
          gap={8}
          style={{
            marginTop: "auto",
            position: "sticky",
            bottom: 0,
            zIndex: 1,
            background: token.colorBgContainer,
            paddingBlock: token.paddingXS,
          }}
        >
          <MentionSlotContext.Provider value={slot}>
            <Sender
              prefix={clip}
              value={question}
              onChange={(value) => onQuestion(value.slice(0, maxLength))}
              onSubmit={ask}
              loading={pending}
              onCancel={onStop}
              disabled={blocked !== null}
              placeholder={
                blocked ??
                (slot
                  ? `Hỏi ${worker}… gõ @ để nhắc đồng nghiệp (Enter để gửi, Shift+Enter để xuống dòng)`
                  : `Hỏi ${worker}… (Enter để gửi, Shift+Enter để xuống dòng)`)
              }
              autoSize={{ minRows: 2, maxRows: 6 }}
              components={{ input: slot ? MentionInput : Labelled }}
              footer={
                <Flex justify="end">
                  <Typography.Text
                    type="secondary"
                    style={{ fontSize: token.fontSizeSM }}
                  >
                    {question.length}/{maxLength}
                  </Typography.Text>
                </Flex>
              }
              // The Sender waits out composition events; a key event that says
              // it is mid-composition (Telex, Gboard) is never a send either.
              onKeyDown={(event) =>
                (event.nativeEvent as KeyboardEvent).isComposing
                  ? false
                  : undefined
              }
            />
          </MentionSlotContext.Provider>
          {attachError}
          {error ? <Alert type="error" showIcon title={error} /> : null}
        </Flex>
      </Flex>
    </XProvider>
  );
}

// ---------------------------------------------------------------------------
// A shared thread's pieces (a case's «Tin nhắn»), beside the Q&A frame and
// on the same Ant Design X, which only this file may import. Nothing above
// uses them.
// ---------------------------------------------------------------------------

/**
 * The clip that attaches one file at a time (antd `Upload`, never shown as a
 * list: the page lists what it kept). A refusal goes to ``onRefused``, and
 * null clears it when the next file is picked.
 */
function AttachClip({
  accept,
  onAttach,
  blocked,
  onRefused,
}: {
  accept: string[];
  onAttach: (file: File) => Promise<ChatBlockOutcome>;
  blocked: string | null;
  onRefused: (error: ReactNode) => void;
}) {
  const [attaching, setAttaching] = useState(false);
  const attach = async (file: File) => {
    if (attaching || blocked) return;
    setAttaching(true);
    onRefused(null);
    try {
      const outcome = await onAttach(file);
      if ("error" in outcome) onRefused(outcome.error);
    } finally {
      setAttaching(false);
    }
  };
  return (
    <Tooltip title={blocked}>
      <span>
        <Upload
          accept={accept.join(",")}
          multiple={false}
          showUploadList={false}
          disabled={blocked !== null || attaching}
          beforeUpload={(file) => {
            void attach(file);
            return false;
          }}
        >
          <Button
            type="text"
            icon={<PaperClipOutlined aria-hidden />}
            aria-label="Đính kèm tệp"
            loading={attaching}
            disabled={blocked !== null || attaching}
          />
        </Upload>
      </span>
    </Tooltip>
  );
}

/** A file kept for the message being written, shown until it is sent. */
export interface ComposerFile {
  key: string;
  name: string;
}

export interface ChatComposerProps {
  /** The box's accessible name: a placeholder is no label. */
  label: string;
  placeholder: string;
  value: string;
  onChange: (value: string) => void;
  /** Sends what was typed, with ``files``; the page clears both once the
   * server kept them. */
  onSend: (text: string) => void;
  /** The message is on its way: the box waits. */
  sending?: boolean;
  maxLength: number;
  /** Why writing is not possible now (offline, a support grant), in words. */
  blocked?: string | null;
  /** Attaching a file; left out where nothing can be attached. */
  attach?: {
    accept: string[];
    onAttach: (file: File) => Promise<ChatBlockOutcome>;
  };
  /** The files kept for this message, each one removable before sending. */
  files?: ComposerFile[];
  onRemoveFile?: (key: string) => void;
  /** The last refusal, in the server's words. */
  error?: ReactNode;
  /** Changes (to a non-zero value) when the page wants the cursor in the box. */
  focusKey?: number;
}

/**
 * The box to write in a shared thread (a case's «Tin nhắn»), on Ant
 * Design X's `Sender`, as the Q&A frame's: Enter sends, Shift+Enter breaks
 * the line, never mid-composition; the clip attaches one file at a time, and
 * a file pasted into the box is attached too. The files kept for the
 * message sit above the box as tags that can be removed. Domain-neutral:
 * the page sends, and its server decides who may write.
 */
export function ChatComposer({
  label,
  placeholder,
  value,
  onChange,
  onSend,
  sending = false,
  maxLength,
  blocked = null,
  attach,
  files = [],
  onRemoveFile,
  error,
  focusKey = 0,
}: ChatComposerProps) {
  const { token } = theme.useToken();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (focusKey) box.current?.querySelector("textarea")?.focus();
  }, [focusKey]);
  const [attachError, setAttachError] = useState<ReactNode>(null);
  const Labelled = useMemo(
    () =>
      function LabelledInput(props: ComponentProps<typeof Input.TextArea>) {
        return <Input.TextArea {...props} aria-label={label} />;
      },
    [label],
  );
  const send = (text: string) => {
    const trimmed = text.trim().slice(0, maxLength);
    if (trimmed && !sending && !blocked) onSend(trimmed);
  };
  const pasted = async (list: FileList) => {
    if (!attach || blocked) return;
    setAttachError(null);
    for (const file of Array.from(list)) {
      const outcome = await attach.onAttach(file);
      if ("error" in outcome) {
        setAttachError(outcome.error);
        return;
      }
    }
  };
  return (
    <XProvider locale={VI_VN}>
      <Flex vertical gap={8} ref={box}>
        {files.length ? (
          <Flex gap={4} wrap role="list" aria-label="Tệp sẽ gửi kèm tin nhắn">
            {files.map((file) => (
              <Tag
                key={file.key}
                role="listitem"
                icon={<PaperClipOutlined aria-hidden />}
                closable={!sending}
                closeIcon={
                  <span aria-label={`Bỏ tệp ${file.name}`} role="button">
                    ×
                  </span>
                }
                onClose={(event) => {
                  event.preventDefault();
                  onRemoveFile?.(file.key);
                }}
              >
                {file.name}
              </Tag>
            ))}
          </Flex>
        ) : null}
        <Sender
          prefix={
            attach ? (
              <AttachClip
                accept={attach.accept}
                onAttach={attach.onAttach}
                blocked={blocked ?? (sending ? "Đang gửi tin nhắn." : null)}
                onRefused={setAttachError}
              />
            ) : undefined
          }
          value={value}
          onChange={(text) => onChange(text.slice(0, maxLength))}
          onSubmit={send}
          onPasteFile={attach ? (list) => void pasted(list) : undefined}
          disabled={blocked !== null || sending}
          placeholder={blocked ?? placeholder}
          autoSize={{ minRows: 2, maxRows: 6 }}
          components={{ input: Labelled }}
          footer={
            <Flex justify="end">
              <Typography.Text style={{ fontSize: token.fontSizeSM }}>
                {value.length}/{maxLength}
              </Typography.Text>
            </Flex>
          }
          // A key event that says it is mid-composition (Telex, Gboard) is
          // never a send.
          onKeyDown={(event) =>
            (event.nativeEvent as KeyboardEvent).isComposing ? false : undefined
          }
        />
        {attachError}
        {error ? <Alert type="error" showIcon title={error} /> : null}
      </Flex>
    </XProvider>
  );
}

export interface ChatSuggestion {
  label: string;
  /** Fills the box with the label and a colon for the person to finish,
   * instead of sending it. */
  fill?: boolean;
}

/**
 * Quick replies under a thread's latest message, on Ant Design X's `Prompts`.
 * Domain-neutral: the page says what each one is and what a press does with
 * it (`onSuggest`); the server checks whatever it sends like typed words.
 */
export function ChatSuggestions({
  items,
  onSuggest,
  blocked = null,
}: {
  items: readonly ChatSuggestion[];
  onSuggest: (item: ChatSuggestion) => void;
  blocked?: string | null;
}) {
  const { token } = theme.useToken();
  if (!items.length) return null;
  const chipStyles = {
    item: {
      background: token.colorPrimaryBg,
      borderColor: token.colorInfoBorder,
      paddingBlock: token.paddingXXS,
      paddingInline: token.paddingSM,
    },
    itemContent: { color: token.colorPrimary },
  };
  return (
    <XProvider locale={VI_VN}>
      <Prompts
        title={
          <Space size={6}>
            <BulbOutlined aria-hidden />
            <span>Gợi ý trả lời</span>
          </Space>
        }
        wrap
        styles={chipStyles}
        items={items.map((item) => ({
          key: item.label,
          icon: <MessageOutlined aria-hidden />,
          description: item.label,
          disabled: blocked !== null,
        }))}
        onItemClick={({ data }) => {
          const picked = items.find((i) => i.label === data.key);
          if (picked) onSuggest(picked);
        }}
      />
    </XProvider>
  );
}

/**
 * The worker reasoning on an answer, on Ant Design X's `Think` (loading,
 * blinking): shown while the server says a message waits for it, and gone
 * once the answer is in the thread. Domain-neutral: the page words it.
 */
export function ChatThinking({ title }: { title: string }) {
  const { token } = theme.useToken();
  return (
    <XProvider locale={VI_VN}>
      <Flex gap={8} align="start">
        <Avatar
          size="small"
          icon={<RobotOutlined aria-hidden />}
          style={{ backgroundColor: token.colorPrimary }}
        />
        <Think
          styles={{
            status: {
              fontSize: token.fontSizeSM,
              color: token.colorTextSecondary,
            },
          }}
          title={<Typography.Text role="status">{title}</Typography.Text>}
          loading
          blink
          defaultExpanded={false}
        />
      </Flex>
    </XProvider>
  );
}
