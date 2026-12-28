"use client";

import { Grid } from "antd";

/** Below antd's `md` (768 px), where a screen draws its phone layout:
 * measured, `xs` or `sm` matching. Until antd has measured (and wherever no
 * width matches at all) it is a desk: nothing is hidden on a guess. Shared by
 * a context's lists and `/approvals`, so a phone is one width
 * everywhere. */
export function useIsPhone(): boolean {
  const screens = Grid.useBreakpoint();
  return screens.md === false && (screens.xs === true || screens.sm === true);
}
