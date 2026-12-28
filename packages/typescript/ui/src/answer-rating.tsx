"use client";

import { useState, type ReactNode } from "react";
import { Alert, Button, Flex, Input, Space, Tooltip } from "antd";
import {
  DislikeFilled,
  DislikeOutlined,
  LikeFilled,
  LikeOutlined,
} from "@ant-design/icons";
import type { ChatBlockOutcome } from "./chat-blocks";

/** How the person who asked rated an answer, as the server keeps it. */
export type AnswerRating = "useful" | "not_right";

/** The page's handler: the server keeps the rating, and a "Chưa đúng" with
 * its note goes to whoever keeps eval cases. */
export type RateHandler = (
  turnKey: string,
  rating: AnswerRating,
  note: string | null,
) => Promise<ChatBlockOutcome>;

/** The longest note the server takes (`RATING_NOTE_CHARS`). */
export const RATING_NOTE_MAX = 500;

export const USEFUL_LABEL = "Hữu ích";
export const NOT_RIGHT_LABEL = "Chưa đúng";

/**
 * "Hữu ích" / "Chưa đúng" under a finished answer. Two
 * antd buttons rather than Ant Design X's `Actions.Feedback`, whose items
 * are spans with a click handler and no role, name or tab stop (measured on
 * 2.9.0), so a keyboard could not rate. "Hữu ích" is kept at once;
 * "Chưa đúng" opens a short note, sent with it. The pressed state is the
 * server's (``rating``), shown only after it answered.
 */
export function AnswerRatingControl({
  turnKey,
  rating,
  blocked,
  onRate,
}: {
  turnKey: string;
  rating: AnswerRating | null;
  /** Why rating is not possible now (offline), shown on the controls. */
  blocked: string | null;
  onRate: RateHandler;
}) {
  const [noting, setNoting] = useState(false);
  const [note, setNote] = useState("");
  const [pending, setPending] = useState<AnswerRating | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  // A second press finds both buttons disabled: a click is a discrete event,
  // so React draws the pending state before the next one arrives.
  const send = async (value: AnswerRating, text: string | null) => {
    if (blocked !== null) return;
    setPending(value);
    setError(null);
    try {
      const outcome = await onRate(turnKey, value, text);
      if ("error" in outcome) setError(outcome.error);
      else {
        setNoting(false);
        setNote("");
      }
    } finally {
      setPending(null);
    }
  };
  // Every control that rates, the note's send too: two ratings in flight
  // could land in either order, and the pressed state with them.
  const off = blocked !== null || pending !== null;
  return (
    <Flex vertical gap={4}>
      <Space size={4}>
        <Tooltip title={blocked ?? USEFUL_LABEL}>
          <span>
            <Button
              type="text"
              size="small"
              aria-label={USEFUL_LABEL}
              aria-pressed={rating === "useful"}
              icon={
                rating === "useful" ? (
                  <LikeFilled aria-hidden />
                ) : (
                  <LikeOutlined aria-hidden />
                )
              }
              loading={pending === "useful"}
              disabled={off}
              onClick={() => void send("useful", null)}
            />
          </span>
        </Tooltip>
        <Tooltip title={blocked ?? NOT_RIGHT_LABEL}>
          <span>
            <Button
              type="text"
              size="small"
              aria-label={NOT_RIGHT_LABEL}
              aria-pressed={rating === "not_right"}
              aria-expanded={noting}
              icon={
                rating === "not_right" ? (
                  <DislikeFilled aria-hidden />
                ) : (
                  <DislikeOutlined aria-hidden />
                )
              }
              disabled={off}
              onClick={() => setNoting((open) => !open)}
            />
          </span>
        </Tooltip>
      </Space>
      {noting ? (
        <Flex vertical gap={4}>
          <Input.TextArea
            aria-label="Chưa đúng ở đâu? (không bắt buộc)"
            placeholder="Ví dụ: thiếu PO đang chờ khách"
            value={note}
            onChange={(event) =>
              setNote(event.target.value.slice(0, RATING_NOTE_MAX))
            }
            maxLength={RATING_NOTE_MAX}
            showCount
            autoSize={{ minRows: 2, maxRows: 4 }}
          />
          <Space size={8}>
            <Tooltip title={blocked}>
              <span>
                <Button
                  type="primary"
                  size="small"
                  loading={pending === "not_right"}
                  disabled={off}
                  onClick={() => void send("not_right", note.trim() || null)}
                >
                  Gửi góp ý
                </Button>
              </span>
            </Tooltip>
            <Button
              size="small"
              disabled={pending !== null}
              onClick={() => setNoting(false)}
            >
              Hủy
            </Button>
          </Space>
        </Flex>
      ) : null}
      {error ? <Alert type="error" showIcon title={error} /> : null}
    </Flex>
  );
}
