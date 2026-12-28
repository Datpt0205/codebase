"use client";

import { createContext, useContext, type ReactNode } from "react";
import { createPortal } from "react-dom";

/** The bar's left side: the element once drawn, null before; undefined
 * outside a shell. */
export const StatusSlot = createContext<HTMLElement | null | undefined>(
  undefined,
);

/**
 * What a context says of its worker, on the left of the shell's bar (a strip over every page took the page's room). The shell
 * names no context, so the context's own frame draws it from inside the
 * page. Outside a shell it is drawn in place.
 */
export function BarStatus({ children }: { children: ReactNode }) {
  const slot = useContext(StatusSlot);
  if (slot === undefined) return <>{children}</>;
  return slot ? createPortal(children, slot) : null;
}
