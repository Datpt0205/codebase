# Performance and accessibility

## Performance: measure, then change one thing

- **Route size:** `pnpm --filter @dw/web build` prints each route's
  first-load JS. antd's +250 kB on a Table/Form/Select/DatePicker page is
  accepted (CLAUDE.md); a change adding more than 50 kB to a route names it.
- **Where it usually is here:** a client component that could be a server
  one; a whole icon set or a chart library imported for one use; Ant Design
  X's heavy renderers pulled through its index (import one component per
  path); waterfalls of `useEffect` fetches where one request or a server
  component would do; re-renders of a large antd `Table` because columns or
  handlers are recreated every render.
- **Lists:** about 200+ rows → virtualise (antd `Table virtual`), keeping
  keyboard and screen-reader behaviour; typing in a cell answers within
  100 ms.
- **Fonts:** `next/font` only, Vietnamese subset, `display: swap`.
- **Web vitals:** public targets (p75 field) LCP ≤ 2.5 s, INP ≤ 200 ms,
  CLS ≤ 0.1. A Lighthouse or Playwright run is lab data: report it as lab,
  with the machine and the profile. For DW, task timings matter more: time
  to open a case, to filter the inbox, to confirm a value.
- The upstream `vercel-react-best-practices` skill holds the detailed React
  and Next.js rules; use it for a performance task, not for every UI task.

## Accessibility: WCAG 2.2 AA

- Semantic antd controls, an accessible Vietnamese name on every control,
  `getByRole(role, { name })` reachable.
- Contrast: text 4.5:1, large text 3:1, icons/field borders/focus ring 3:1,
  measured against the surface the text sits on (tints included).
- Keyboard: every task completable without a mouse; focus visible, never
  removed, returned to the trigger after a dialog; focus moves to the next
  item after a decision in a queue.
- Status: `App.useApp()` notices are announced; an in-place status is
  `role="status"`; an error the person must act on does not live only in a
  toast.
- Targets ≥ 24×24 px; reflow at 320 px; sticky bars never cover focus
  (`scroll-padding` = bar height).
- Reduced motion: the theme sets `motion: false`; nothing carried by motion
  is lost.
- axe finds part of this. `a11y-shared.test.tsx` (jsdom, names/roles/ARIA)
  and `e2e/a11y.spec.ts` (browser, contrast included) run it; keyboard,
  screen reader and reflow are checked by hand and reported as such.
