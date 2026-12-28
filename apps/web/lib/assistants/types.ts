import type { DockAssistant, DockWhen } from "@dw/ui";
import { formatAgo, formatDateTime } from "../dates";

/**
 * A bounded context's assistant as it plugs into the shell: the assistant
 * itself, and the scopes of which the person must hold one to be offered it.
 * Offering is navigation, never authorization: every route of the
 * assistant checks its scope again.
 */
export type AssistantEntry = {
  assistant: DockAssistant;
  anyScope: readonly string[];
};

/** When something last happened, as the dock's list shows it. */
export function dockWhen(at: string, now: number): DockWhen {
  return { relative: formatAgo(at, now), absolute: formatDateTime(at), at };
}
