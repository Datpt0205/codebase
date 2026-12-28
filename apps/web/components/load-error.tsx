"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { Alert, Button } from "antd";
import { RegionState, stateForError } from "@dw/ui";
import { toRegionError } from "../lib/error-message";

/**
 * A region that failed to load, drawn by the shared `RegionState` from the
 * server's code: a 403 reads as "no access", a 404 as "not found", a change
 * under the viewer offers a reload, and only a real failure offers a retry
 * with its request id.
 */
export function LoadError({
  error,
  onRetry,
  compact,
  line,
  title,
}: {
  error: unknown;
  /** Names what failed, where one page loads several things. */
  title?: ReactNode;
  onRetry?: () => void;
  compact?: boolean;
  /** One line with its retry beside it, where the rest of the page still
   * works and a centred block would push it down. */
  line?: boolean;
}) {
  const state = stateForError(toRegionError(error));
  const retry = !onRetry ? undefined : state.kind === "conflict" ? (
    <Button type="primary" onClick={onRetry}>
      Tải lại
    </Button>
  ) : state.kind === "error" || state.kind === "offline" ? (
    <Button onClick={onRetry}>Thử lại</Button>
  ) : state.kind === "forbidden" ? (
    // Why, then where to go: the home page lists what the viewer can open.
    <Link href="/">Về trang chính</Link>
  ) : undefined;
  if (line) {
    const said = state.message ?? "Mất kết nối mạng.";
    return (
      <Alert
        type={state.kind === "error" ? "error" : "warning"}
        showIcon
        title={
          <>
            {title ? <>{title}. </> : null}
            {said}
            {state.requestId ? ` (Mã yêu cầu: ${state.requestId})` : null}
          </>
        }
        action={retry}
      />
    );
  }
  return (
    <RegionState
      kind={state.kind}
      title={title}
      description={
        state.kind === "forbidden"
          ? `${state.message} Nếu bạn cần mục này, nhờ quản trị hệ thống cấp quyền.`
          : state.message
      }
      requestId={state.requestId}
      action={retry}
      compact={compact}
    />
  );
}
