"use client";

import { useId } from "react";
import { Button, Tooltip, type ButtonProps } from "antd";
import { InfoCircleOutlined } from "@ant-design/icons";
import { OFFLINE_REASON, useOnline } from "@dw/ui";

/**
 * A button that may be refused, saying why in words (ui-quality.md section 5) without
 * moving what stands beside it (the sentence written under
 * the button pushed its neighbours out of line at every width). The mark in
 * the button says there is a reason; the reason opens over the page on
 * hover, on tap and on keyboard focus. A disabled button takes none of the
 * three itself, so the wrapper around it does. The server refuses the same
 * step whatever this button shows.
 *
 * While the shell says there is no network, every such button is disabled
 * too, with the offline reason in its tooltip.
 */
export function GuardedButton({
  reason,
  inlineReason = true,
  children,
  ...props
}: ButtonProps & {
  /** Why the step cannot be taken now; null when it can. */
  reason: string | null;
  /**
   * Describe the button with the reason for a screen reader too. False where
   * the page already says it, or a button beside this one does.
   */
  inlineReason?: boolean;
}) {
  const id = useId();
  const online = useOnline();
  const shown = reason ?? (online ? null : OFFLINE_REASON);
  const described = inlineReason && reason !== null;
  if (!shown) return <Button {...props}>{children}</Button>;
  return (
    <Tooltip title={shown} trigger={["hover", "focus"]}>
      <span
        role="group"
        tabIndex={0}
        className={`relative max-w-full cursor-not-allowed ${props.block ? "flex" : "inline-flex"}`}
      >
        <Button
          {...props}
          disabled
          className={`pointer-events-none ${props.className ?? ""}`}
          aria-describedby={described ? id : undefined}
        >
          {children}
          {children ? <InfoCircleOutlined aria-hidden /> : null}
        </Button>
        {described ? (
          <span id={id} role="note" className="sr-only">
            {reason}
          </span>
        ) : null}
      </span>
    </Tooltip>
  );
}
