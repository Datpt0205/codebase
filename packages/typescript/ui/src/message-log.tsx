"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { Avatar, Flex, Skeleton, Tag, theme, Typography } from "antd";
import { RobotOutlined, UserOutlined } from "@ant-design/icons";
import {
  ChatSuggestions,
  ChatThinking,
  type ChatSuggestion,
} from "./assistant-chat";
import type { DockWhen } from "./assistant-dock";
import {
  ChatBlocks,
  type ChatBlock,
  type ChatBlockHandlers,
} from "./chat-blocks";
import { OFFLINE_REASON, useOnline } from "./network-status";

/**
 * One message of a shared log: what DW posted, or what a person wrote.
 * Unlike `AssistantChat`'s turns, a message answers no question: several
 * people and DW write into one thread, each message on its own.
 */
export type LogMessage = {
  /** Stable: the message's number in its thread. */
  key: string;
  /** The person's name; null for DW. */
  author: string | null;
  /** Written by the reader: drawn on the right. */
  mine: boolean;
  /** Plain text, drawn as text (never markup). */
  text: string;
  blocks: ChatBlock[];
  when: DockWhen;
  /** DW's words a model wrote: tagged «Máy viết», never as code's. */
  byModel?: boolean;
};

export type MessageLogProps = {
  /** Oldest first; undefined while loading. */
  messages: readonly LogMessage[] | undefined;
  /** The region's error state, drawn instead of the log. */
  error?: ReactNode;
  /** Above the first message (older messages left out, say). */
  notice?: ReactNode;
  /** Said while the log is empty. */
  empty: string;
  /** What a block's press does, the page's (`ChatBlocks`). */
  handlers?: ChatBlockHandlers;
  /** DW is reasoning on an answer: said under the last message
   * (`ChatThinking`); null when nothing waits for it. */
  thinking?: string | null;
  /** Quick replies under the latest message; none while DW answers. A press
   * is the page's (`onSuggest`). */
  suggestions?: readonly ChatSuggestion[];
  onSuggest?: (item: ChatSuggestion) => void;
  /** The page's own button before the quick replies: what the thread cannot
   * take and another page does (a link to a case). */
  nextStep?: ReactNode;
  /** Where a «…» name in DW's words leads, by name (e.g. «Mở hồ sơ» to the
   * case's page); a name not here is a tag only. */
  markLinks?: Readonly<Record<string, string>>;
  /** The box to write in (`ChatComposer`), at the log's foot; left out
   * where nobody writes. */
  composer?: ReactNode;
};

/** Who wrote it, in words (never colour alone). */
const DW_NAME = "DW";

/**
 * A case's message log (its "Tin nhắn" page): DW posts its own
 * messages, with blocks the shared frame draws, people who see the case
 * write with the page's `composer`, and DW's answer is shown reasoning
 * (`thinking`) until it is in the log. A model's words are tagged as a
 * model's. Domain-neutral: the page words it and decides who may write; the
 * server checks again.
 */
export function MessageLog({
  messages,
  error,
  notice,
  empty,
  handlers,
  thinking = null,
  suggestions = [],
  markLinks,
  onSuggest,
  nextStep,
  composer,
}: MessageLogProps) {
  const online = useOnline();
  const why = online ? null : OFFLINE_REASON;
  const end = useRef<HTMLDivElement>(null);
  const count = messages?.length ?? 0;
  // The quick replies come after the messages, from their own request: scroll
  // again when they land, or they stay under the fold.
  const offered = `${nextStep ? "1" : "0"} ${suggestions.map((s) => s.label).join("|")}`;
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [count, thinking, offered]);
  // The page sizes this box after it draws, and tables grow as they load: a
  // reader at the foot stays there; one who scrolled up is left alone.
  const box = useRef<HTMLDivElement>(null);
  const atFoot = useRef(true);
  const shown = !error && messages !== undefined;
  useEffect(() => {
    const log = box.current;
    if (!log || !shown || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (atFoot.current) log.scrollTop = log.scrollHeight;
    });
    watch.observe(log);
    if (log.firstElementChild) watch.observe(log.firstElementChild);
    return () => watch.disconnect();
  }, [shown]);

  return (
    <Flex vertical className="min-h-0 flex-1">
      <div
        ref={box}
        onScroll={({ currentTarget: log }) => {
          atFoot.current =
            log.scrollHeight - log.scrollTop - log.clientHeight < 24;
        }}
        className="min-h-0 flex-1 overflow-y-auto"
        role="log"
        aria-label="Tin nhắn"
      >
        {error ? (
          error
        ) : !messages ? (
          <Skeleton active paragraph={{ rows: 3 }} />
        ) : (
          <Flex vertical gap={12}>
            {notice}
            {messages.length ? (
              messages.map((m) => (
                <Message
                  key={m.key}
                  message={m}
                  blocked={why}
                  handlers={handlers}
                  links={markLinks}
                />
              ))
            ) : (
              <Typography.Text>{empty}</Typography.Text>
            )}
            {thinking ? <ChatThinking title={thinking} /> : null}
            {!thinking && nextStep ? <div>{nextStep}</div> : null}
            {!thinking && onSuggest ? (
              <ChatSuggestions
                items={suggestions}
                onSuggest={onSuggest}
                blocked={why}
              />
            ) : null}
            <div ref={end} />
          </Flex>
        )}
      </div>
      {composer ? <div className="shrink-0 pt-2">{composer}</div> : null}
    </Flex>
  );
}

function Message({
  message,
  blocked,
  handlers,
  links,
}: {
  message: LogMessage;
  blocked: string | null;
  handlers?: ChatBlockHandlers;
  links?: Readonly<Record<string, string>>;
}) {
  const { token } = theme.useToken();
  const dw = message.author === null;
  const who = dw ? DW_NAME : message.mine ? "Bạn" : message.author;
  return (
    <Flex
      gap={8}
      align="start"
      className="min-w-0"
      style={{ flexDirection: message.mine ? "row-reverse" : "row" }}
    >
      <Avatar
        size="small"
        icon={dw ? <RobotOutlined aria-hidden /> : <UserOutlined aria-hidden />}
        style={dw ? { backgroundColor: token.colorPrimary } : undefined}
      />
      <Flex
        vertical
        gap={4}
        className="min-w-0"
        style={{
          maxWidth: "85%",
          alignItems: message.mine ? "flex-end" : "flex-start",
        }}
      >
        <Flex gap={6} align="center" wrap>
          <Typography.Text strong>{who}</Typography.Text>
          {dw ? (
            message.byModel ? (
              <Tag icon={<RobotOutlined aria-hidden />}>Máy viết</Tag>
            ) : (
              <Tag>Tự động</Tag>
            )
          ) : null}
          <Typography.Text>
            <time dateTime={message.when.at} title={message.when.absolute}>
              {message.when.relative}
            </time>
          </Typography.Text>
        </Flex>
        <div
          className="min-w-0 px-3 py-2"
          style={{
            background: message.mine
              ? token.colorPrimaryBg
              : token.colorFillQuaternary,
            borderRadius: token.borderRadiusLG,
            maxWidth: "100%",
          }}
        >
          <Typography.Paragraph
            className="mb-0"
            style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}
          >
            {dw ? marked(message.text, links) : message.text}
          </Typography.Paragraph>
        </div>
        {message.blocks.length ? (
          <div className="w-full min-w-0">
            <ChatBlocks
              turnKey={message.key}
              blocks={message.blocks}
              answer={message.text}
              blocked={blocked}
              {...handlers}
            />
          </div>
        ) : null}
      </Flex>
    </Flex>
  );
}

/** A name in «…» (a press, a phase, a field) inside DW's words. */
const MARK = /«([^«»\n]{1,80})»/g;

/**
 * DW's words with each «…» name drawn as a tag, so a press such as
 * «Nhận việc» reads as one, not as quoted text; a name ``links`` holds is a
 * link to it. Still text: the name is a React child, never markup, and an
 * address comes only from the page, never from the words.
 */
export function marked(
  text: string,
  links: Readonly<Record<string, string>> = {},
): ReactNode[] {
  const out: ReactNode[] = [];
  let at = 0;
  for (const found of text.matchAll(MARK)) {
    const start = found.index ?? 0;
    if (start > at) out.push(text.slice(at, start));
    const name = found[1] ?? "";
    const tag = (
      <Tag color="processing" variant="filled" className="mx-0.5">
        {name}
      </Tag>
    );
    const href = Object.hasOwn(links, name) ? links[name] : undefined;
    out.push(
      href ? (
        <a key={start} href={href}>
          {tag}
        </a>
      ) : (
        <span key={start}>{tag}</span>
      ),
    );
    at = start + found[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}
