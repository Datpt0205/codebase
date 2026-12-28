"use client";

import { useCallback, useState } from "react";
import { useSearchParams } from "next/navigation";

/**
 * The tab of the case the address names (`?tab=`), so a colleague's link
 * opens the same part of the case and a reload keeps it; with none named,
 * the one the case's state needs. A pick replaces the address in place
 * (Next keeps `useSearchParams` in step with `history.replaceState`), so
 * changing tabs adds no Back step and refetches nothing.
 */
export function useCaseTab<K extends string>(
  keys: readonly K[],
  fallback: K,
): [K, (key: K) => void] {
  const params = useSearchParams();
  const [picked, setPicked] = useState<K | null>(null);
  const asked = params.get("tab");
  const current =
    picked ?? (keys.includes(asked as K) ? (asked as K) : fallback);
  const pick = useCallback((key: K) => {
    setPicked(key);
    const next = new URLSearchParams(window.location.search);
    next.set("tab", key);
    window.history.replaceState(null, "", `?${next.toString()}`);
  }, []);
  return [current, pick];
}
