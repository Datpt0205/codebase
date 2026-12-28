"use client";

import { useMemo } from "react";
import type { DockAssistant } from "@dw/ui";
import { useAuth } from "../auth/auth-context";
import type { AssistantEntry } from "./types";

/**
 * Assistant registry — the ONLY place the contexts' assistants are gathered
 * for the shell's one chat panel, as `lib/nav/registry.ts`
 * gathers their pages.
 *
 * PLUG-IN POINT: a bounded context ships its assistant in its route folder
 * (`app/<context>/_meta/assistant.tsx`, an `AssistantEntry`) and adds one
 * import and one entry here. `@dw/ui` draws the panel and imports no context.
 */
export const ASSISTANTS: readonly AssistantEntry[] = [];

/** The assistants this person is offered: those whose scope they hold. */
export function useAssistants(): DockAssistant[] {
  const { hasScope } = useAuth();
  return useMemo(
    () =>
      ASSISTANTS.filter((entry) => entry.anyScope.some(hasScope)).map(
        (entry) => entry.assistant,
      ),
    [hasScope],
  );
}
