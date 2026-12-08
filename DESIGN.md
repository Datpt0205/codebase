# DESIGN.md — how the platform's screens look and behave

The design decisions of this platform, in one place, for whoever builds a
screen (a person or an agent). `CLAUDE.md` "Web UI" is the architecture this
sits inside; `.claude/rules/ui-quality.md` is how a screen behaves, state by
state; the skill `product-design-engineering` is the workflow that uses both.
This file holds what those do not: who the screens are for, the direction, and
which values are decided and which are only proposed.

Status words: **Decided** (the owner said so, or it ships and is tested),
**Proposed** (on the table, not chosen), **Owed** (known gap).

A product built on this platform keeps this file and fills §1 and §2 with its
own people and direction; §3 to §9 change only when the theme or `@dw/ui`
does.

## 1. The product and its people

**Owed (each product):** who opens the screens and to do what. The platform
itself ships the screens every product has: sign-in, approvals, the audit
trail, memory, knowledge, integrations, the admin pages and the platform
operators' pages.

| Role (as `CONTEXT.md` spells it) | Opens DW to                                    | Density need    |
| -------------------------------- | ---------------------------------------------- | --------------- |
| A context's operator             | finish a task against a deadline               | high: many rows |
| An approver                      | decide what waits for them, one item at a time | medium          |
| Quản trị hệ thống (admin/IT)     | people, roles, settings                        | medium          |
| Quản trị nền tảng                | companies, support grants, the platform        | low, rare       |

A screen is judged by whether the right person finishes the work with no
wrong value getting through, then by how it reads.

## 2. Direction

**Decided:**

- **An operational back office in Vietnamese**, not a marketing surface: no
  landing page; people open it to finish a task and leave.
- **Show only what the person acts on.** Counts and facts in a subtitle; how
  a page works goes behind a click, never as a paragraph on the page.
- **A machine's guess never looks like a checked fact** (ui-quality.md §7).
- **One shell** (`@dw/ui` `AppShell`): a top navbar with a horizontal menu,
  a drawer below `lg` (`CLAUDE.md` "One shared shell").
- **Light and dark** colour modes, both seeded in `theme.ts`.

What the direction avoids: identical rounded cards for everything, gradients
as decoration, ALL-CAPS eyebrow labels, middle-dot meta strings
("A · B · C"), decorative icons, motion that is not an answer to an action,
a KPI that counts up.

**Owed (each product):** its brand colour and face, proposed on a design
canvas and decided by the product's owner, then recorded here.

## 3. Tokens

**One owner: the antd theme** in `packages/typescript/ui/src/theme.ts`
(`buildTheme`), emitted as `--ant-*` CSS variables (`THEME_CSS_VAR_CLASS`).
Tailwind's names in `apps/web/app/globals.css` point at those variables and
define nothing. A screen reads `theme.useToken()`, a `--ant-*` variable or a
mapped Tailwind name.

| Kind    | Where it is decided                                          | Current value (Decided)                   |
| ------- | ------------------------------------------------------------ | ----------------------------------------- |
| Primary | `colorPrimary` in the light and dark seeds                   | `#0071e3`                                 |
| Page    | `colorBgLayout`, `colorBgContainer`                          | light `#f5f5f7` / `#ffffff`               |
| Text    | `colorText…Tertiary`                                         | `#1d1d1f` / `#515154` / `#6e6e73` (light) |
| Status  | `colorSuccess/Warning/Error` and their `…Text`               | the text step is the one read on a tint   |
| Type    | `fontFamily` (Be Vietnam Pro via `next/font`), `fontSize` 14 | no text under 12 px                       |
| Radius  | `borderRadius` 8, `borderRadiusLG` 12                        |                                           |
| Density | `controlHeight` 32                                           |                                           |
| Motion  | antd's `motion*` tokens; reduced motion turns it off         | no component writes a duration or a curve |

No DTCG file and no Style Dictionary: there is one platform (the web) and
one consumer (antd), so a second token format would be a second owner
(`failure-modes.md` #2).

**Owed:** the literals `apps/web/lib/__tests__/design-literals.test.ts`
lists in its baseline: each is moved onto a token, and the baseline only
shrinks.

## 4. Components

antd v6 is the component system; `@dw/ui` adds only the domain-neutral pieces
every context reuses, and does not re-wrap antd primitives:

| Piece                          | File (`packages/typescript/ui/src/`) | Use it for                                               |
| ------------------------------ | ------------------------------------ | -------------------------------------------------------- |
| `AppShell`                     | `app-shell.tsx`                      | the one layout: brand, menu, the page                    |
| `PageHeader`                   | `page-header.tsx`                    | breadcrumb, tags, one `<h1>`, subtitle, actions          |
| `RegionState`, `stateForError` | `region-state.tsx`                   | loading/empty/error/forbidden/not found/conflict/offline |
| `ThemeProvider`                | `theme-provider.tsx`                 | the theme, the locale, the colour mode                   |

In the app: dates through `apps/web/lib/dates.ts`, money through
`apps/web/lib/money.ts`, notices through `App.useApp()`. A piece moves into
`@dw/ui` when a second context needs it, not before.

## 5. Layout and responsive behaviour

- Desktop first, and every page holds at 320 px (WCAG reflow).
- Below `lg` (992 px) the menu is a drawer.
- A wide table scrolls inside its container (`scroll={{ x: 'max-content' }}`),
  its row actions fixed right; the page itself never scrolls sideways.
- **Owed:** the viewport and time-zone projects of ui-quality.md §12; today
  `apps/web/playwright.config.ts` has one Desktop Chrome project.

## 6. Interaction conventions

ui-quality.md §3–§5 and §9–§10 are the rules; the short version:

- Every state for every control, drawn by antd; no `onClick` on a `div`.
- Success after the server's 2xx, never optimistic, for anything that moves a
  gate, a verification or an amount.
- A disabled action says why, in words.
- Routine and reversible: no dialog, undo in the toast. Irreversible: a
  confirm that names what is lost. Approvals show exactly what is approved.
- Verification, correction and approval are never bulk.
- Words: "bạn", never "tôi" for the machine; buttons name the outcome; old
  tone marks ("hủy", "xóa"); no machine codes, scopes or English refusals on
  screen.

## 7. Accessibility

Target: WCAG 2.2 AA. Checked by machine: contrast pairs of the theme
(`apps/web/lib/__tests__/theme-contrast.test.ts`), axe-core on the shared
pieces (`apps/web/components/__tests__/a11y-shared.test.tsx`) and on every
menu page in a browser (`apps/web/e2e/a11y.spec.ts`, needs the stack). Owed
by hand per release: a keyboard-only walk, a screen reader on the main path,
target size and reflow at 320 px.

## 8. Performance

- First-load JS: antd costs about +250 kB on a page with Table, Form, Select
  and DatePicker (accepted in CLAUDE.md). A change that adds more than 50 kB
  to a route's first load names it in its pull request.
- Fonts: self-hosted by `next/font`, Vietnamese subset; no request to Google
  at run time.
- A list that can pass about 200 rows is virtualised; typing in a cell
  answers within 100 ms (ui-quality.md §11).
- **Owed:** a baseline of LCP/INP/CLS and route sizes, labelled lab, not
  field.

## 9. Known exceptions

None recorded. An exception is written here with its reason and the change
that ends it.
