# Screens: reuse the design harness

The design harness owns UI checks; QA runs them and records the result. It
does not add a second token checker, a second axe run or a visual baseline.

| Check                                              | Owner                                                     | Harness suite                   |
| -------------------------------------------------- | --------------------------------------------------------- | ------------------------------- |
| design literals, axe on `@dw/ui` pieces, antd only | `product-design-engineering` `references/verification.md` | `web-design` (smoke, slice)     |
| every web unit test                                | `apps/web` vitest                                         | `web-unit` (ui, full)           |
| types, lint                                        | `pnpm run typecheck`, `pnpm run lint`                     | `web-typecheck`, `web-lint`     |
| axe on every menu page, per persona                | `apps/web/e2e/a11y.spec.ts`                               | `e2e-a11y` (ui, slice, release) |
| platform pages in a browser                        | `apps/web/e2e/platform-pages.spec.ts`                     | `e2e-platform` (ui, release)    |

Browser suites need the stack (`api`, `web` preconditions): without it they
are BLOCKED, not skipped. Playwright writes JUnit, an HTML report and traces
on failure into the suite's evidence folder; traces are binary and are not
redacted, so they stay local.

Which viewports and time zones exist is owned by `apps/web/playwright.config.ts`
(ui-quality.md 12); adding a width is a product change, made with that
skill.

A browser test reaches controls by role and Vietnamese name
(`getByRole('button', { name: 'Gửi duyệt' })`), never by CSS class. Healing a
moved selector keeps the same role and name; a missing control is a defect,
not a selector to relax.
