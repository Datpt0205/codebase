# Tokens and components

## The token chain here

primitive → semantic → component, all inside the antd theme:

- **Primitive and semantic:** antd seed tokens in
  `packages/typescript/ui/src/theme.ts` (`colorPrimary`, `colorBgLayout`,
  `colorText*`, `colorSuccess…Text`, `fontSize`, `borderRadius`,
  `controlHeight`), one seed per colour mode. antd derives the rest
  (`theme.getDesignToken`).
- **Component tokens:** `buildTheme`'s `components` (Layout, Menu, …), only
  where a component genuinely differs from the seeds.
- **Consumers:** `theme.useToken()` in a component, `--ant-*` variables in
  CSS, Tailwind names in `apps/web/app/globals.css` (`@theme inline`), which
  point at `--ant-*` and define nothing.

No DTCG file, no Style Dictionary: one platform, one consumer. A second
format is a second owner.

## Changing a token

1. Change the seed, not a derived value, unless a measured contrast forces
   it; the comment beside the value says why.
2. `theme-contrast.test.ts` measures the named pairs; add the pair when a
   new surface/text combination appears.
3. A new Tailwind name maps to an existing `--ant-*` variable and defines
   nothing of its own.
4. Never change a global token to fix one component; use a component token
   or fix the component.
5. Walk every menu page after, in both colour modes.

## Components

- antd primitives directly; `@dw/ui` holds only domain-neutral pieces
  (DESIGN.md §4) and never re-wraps a primitive.
- A piece moves into `@dw/ui` when a second context needs it (not before).
- Keep domain logic out of presentation: a component takes the decided
  state (allowed, reason, value) as props; the server decides.
- No `onClick` on a `div`/`tr`/`Card`; a row opens through a real `Link`.
- One feedback owner: `App.useApp()`.

## Literals

`apps/web/lib/__tests__/design-literals.test.ts` fails a colour literal, a
type/radius number in a style object, a Tailwind arbitrary value, palette or
type-scale utility, or an easing curve outside the theme's files. Its
`BASELINE` lists what predates the check and only shrinks. A legitimate
exception (data-driven colour of a chart series, a third-party's required
value) goes in `BASELINE` with its reason, never silently.
