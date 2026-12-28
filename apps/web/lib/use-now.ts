"use client";

import { useEffect, useState } from "react";
import { serverNow } from "./server-clock";

/**
 * The time a relative label ("còn 2 ngày 4 giờ") is computed against, ticking
 * every `intervalMs` so a page left open overnight keeps counting and changes
 * state when a deadline passes (ui-quality.md section 8).
 *
 * It is the server's clock (`lib/server-clock.ts`, read off the API's
 * responses), so a device whose clock is wrong still shows the right "còn".
 * A time already in this device's clock (the sign-in's end, which keycloak-js
 * converts) passes `Date.now`.
 */
export function useNow(
  intervalMs = 60_000,
  clock: () => number = serverNow,
): number {
  const [now, setNow] = useState(clock);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(clock()), intervalMs);
    return () => window.clearInterval(timer);
  }, [intervalMs, clock]);
  return now;
}
