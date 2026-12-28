"use client";

import { useCallback, useEffect, useState } from "react";

/**
 * One uncached read of a region: what it answered, or why it did not.
 *
 * A failed read leaves `data` as it was (null on the first), never an empty
 * list: "chưa có ai" and "không đọc được" are different answers, and a region
 * that draws the first for the second is read as the truth. `load` must be
 * stable (a module function or `useCallback`).
 */
export function useLoaded<T>(load: () => Promise<T>): {
  data: T | null;
  error: unknown;
  reload: () => Promise<void>;
} {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const reload = useCallback(async () => {
    try {
      setData(await load());
      setError(null);
    } catch (failure) {
      setError(failure);
    }
  }, [load]);
  useEffect(() => {
    void reload();
  }, [reload]);
  return { data, error, reload };
}
