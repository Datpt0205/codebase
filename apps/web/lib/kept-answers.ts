/**
 * The last answer of each read, kept while the tab is open, so a page opened
 * again shows it at once and reads anew behind it (every
 * press looked like a reload). `useResource` owns the keys, which name the
 * person and the workspace. In memory only: a sign-in leaves the page, and
 * the answers with it.
 */
const KEPT_ANSWERS = 150;
const kept = new Map<string, unknown>();

export function keptAnswer(key: string): unknown {
  return kept.get(key);
}

/** Keeps `answer`, and lets go of the one written longest ago past the limit. */
export function keepAnswer(key: string, answer: unknown): void {
  kept.delete(key);
  kept.set(key, answer);
  if (kept.size > KEPT_ANSWERS) kept.delete(kept.keys().next().value as string);
}

/** The reads begun before the page that asks for them is open, by key. */
const ahead = new Map<string, Promise<unknown>>();

/** Reads `key` before its page is open: once, and not what is kept already. */
export function readAhead(key: string, load: () => Promise<unknown>): void {
  if (kept.has(key) || ahead.has(key)) return;
  const read = load().finally(() => ahead.delete(key));
  ahead.set(key, read);
  // A failure is the page's to say, when it asks.
  read.then(
    (answer) => keepAnswer(key, answer),
    () => undefined,
  );
}

/** The read of `key` already on its way, if one is. */
export function readingAhead(key: string): Promise<unknown> | undefined {
  return ahead.get(key);
}

export function dropAnswer(key: string): void {
  kept.delete(key);
}

/** For tests: each starts with nothing kept. */
export function dropAllAnswers(): void {
  kept.clear();
  ahead.clear();
}
