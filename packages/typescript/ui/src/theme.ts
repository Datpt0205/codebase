"use client";

// A client module although it holds no component: building the theme calls
// into antd, which is client code. Without the line above, a server component
// importing anything from the @dw/ui index (a Card, say) would evaluate it on
// the server, and `next build` fails that page ("getDesignToken is not a
// function").
import { theme, type ThemeConfig } from "antd";
import {
  FONT_VARIABLE,
  PAGE_BACKGROUND,
  PRIMARY_COLOR,
  SIDEBAR_THEME_CLASS,
  THEME_ROOT_CLASS,
} from "./theme-class";

/**
 * The seeds: Indigo Pulse with Inter (DESIGN.md "Direction"), from
 * its token registry (`tokens-indigo.json`), its justified additions (`tokens-additions.json`) and
 * its "smaller" overrides (`tokens-owner-overrides.json`); the prototype's
 * README maps each to the antd token it seeds. The registry is a record of
 * the decision, not a second owner: nothing reads it at build or run time
 * (DESIGN.md "Tokens"). `theme.test.ts` measures every pair named below.
 */
const seed: ThemeConfig["token"] = {
  // Violet: action and selection only. White on it is 6.69:1; as text it is
  // 6.69:1 on white and 6.03:1 on the page.
  colorPrimary: PRIMARY_COLOR,
  // Hover and press go darker (the registry's primaryHover, then hero).
  colorPrimaryHover: "#5733a7",
  colorPrimaryActive: "#412788",
  // primarySoft: selection, the person's chat bubble (primary text 5.67:1).
  colorPrimaryBg: "#f0e9ff",
  // surface3: hover on a selected row (primary text 5.56:1).
  colorPrimaryBgHover: "#ece8f8",
  // The focus ring is drawn in this colour (the registry's focus): 6.03:1 on
  // the page, so far above the 3:1 a ring needs.
  colorPrimaryBorder: PRIMARY_COLOR,
  colorPrimaryBorderHover: "#5733a7",
  colorPrimaryText: PRIMARY_COLOR,
  colorPrimaryTextHover: "#5733a7",
  colorPrimaryTextActive: "#412788",
  colorLink: PRIMARY_COLOR,
  colorLinkHover: "#5733a7",
  colorLinkActive: "#412788",
  colorInfo: "#285fc0",
  colorInfoText: "#285fc0",
  colorInfoBg: "#eaf0ff",
  colorInfoBorder: "#b8cbf0",
  // The registry's status colours are dark enough to be text on their tints
  // (4.80, 5.33 and 5.38:1), so one step serves text, icon and fill.
  colorSuccess: "#087953",
  colorSuccessText: "#087953",
  colorSuccessBg: "#e2f6e9",
  colorSuccessBorder: "#a6d9bf",
  colorWarning: "#94530a",
  colorWarningText: "#94530a",
  colorWarningBg: "#fff0d5",
  colorWarningBorder: "#ecc98f",
  colorError: "#ae3154",
  colorErrorText: "#ae3154",
  colorErrorBg: "#fde9f1",
  colorErrorBorder: "#efb3c6",
  colorTextBase: "#26213e",
  colorText: "#26213e",
  // muted, subtle: 6.52:1 and 5.13:1 on the page.
  colorTextSecondary: "#5b5274",
  colorTextTertiary: "#6c627f",
  // Disabled text only: the control border's violet-grey, 3.15:1 on the page.
  colorTextQuaternary: "#8e84a8",
  colorBgLayout: PAGE_BACKGROUND,
  colorBgContainer: "#ffffff",
  // A field's outline is what shows where to type (WCAG 1.4.11): the
  // registry's border #e2ddf0 is 1.33:1, so it stays the structural line and
  // the additions' controlBorder outlines fields: 3.49:1 on white, 3.15:1 on
  // the page.
  colorBorder: "#8e84a8",
  colorBorderSecondary: "#e2ddf0",
  colorSplit: "#e2ddf0",
  // Fills in the hue of the muted text, translucent so they sit on any surface.
  colorFill: "rgba(91, 82, 116, 0.16)",
  colorFillSecondary: "rgba(91, 82, 116, 0.1)",
  colorFillTertiary: "rgba(91, 82, 116, 0.06)",
  colorFillQuaternary: "rgba(91, 82, 116, 0.03)",
  // Self-hosted by next/font in the root layout (no request to Google at run
  // time): three subsets of one face, each declared with its unicode-range,
  // so a page of Latin text never downloads the Vietnamese file. The names
  // after them are the fallback before they load.
  fontFamily: `var(${FONT_VARIABLE.sans}), var(${FONT_VARIABLE.sansVietnamese}), var(${FONT_VARIABLE.sansLatinExt}), Inter, "Segoe UI", Arial, sans-serif`,
  fontFamilyCode: `var(${FONT_VARIABLE.mono}), "JetBrains Mono", ui-monospace, SFMono-Regular, Consolas, monospace`,
  // Body 12px, the floor, so body and small text differ by colour and weight
  // only ("chữ giảm xuống 12px"). Titles 13/14/16/18: panel
  // titles, dialog titles, the title on a phone, the page title.
  fontSize: 12,
  fontSizeSM: 12,
  fontSizeLG: 14,
  fontSizeXL: 16,
  fontSizeHeading1: 18,
  fontSizeHeading2: 16,
  fontSizeHeading3: 14,
  fontSizeHeading4: 13,
  fontSizeHeading5: 13,
  // Controls 8 (buttons too, not pills), panels 12, tags 4.
  borderRadius: 8,
  borderRadiusLG: 12,
  borderRadiusSM: 4,
  borderRadiusXS: 4,
  // Controls 30, small 26 (still above the 24px target, WCAG 2.5.8). `sizeStep` 3 takes 4px off every padding step, as before.
  controlHeight: 30,
  controlHeightSM: 26,
  sizeStep: 3,
  // The registry's shadows: low under a raised surface, overlay under a
  // floating one.
  boxShadowTertiary: "0 1px 3px rgba(0, 0, 0, 0.07)",
  boxShadowSecondary: "0 12px 48px rgba(0, 0, 0, 0.2)",
};

const derived = theme.getDesignToken({ token: seed });

/** The navbar's height: the sticky bar over the page (`globals.css` pads the
 * page's scroll by the same 52px, WCAG 2.4.11); the docked chat sits under it. */
export const SHELL_BAR_HEIGHT = 52;

/** A panel's corner: the registry's radius.panel (18), Card's and a list panel's. */
export const PANEL_RADIUS = 18;

/** The sidebar: 200px, folding to a 60px rail of icons. */
export const SIDEBAR_WIDTH = 200;
export const SIDEBAR_COLLAPSED_WIDTH = 60;
/** The sidebar's rows stand this far in from each side. */
const MENU_ITEM_MARGIN_INLINE = 8;

/**
 * The dark violet sidebar, the registry's navigation tokens. Every text pair
 * is measured in `theme.test.ts`: text 12.94:1 and muted 7.90:1 on the
 * sidebar, the page on screen 8.43:1 on its row. The focus ring inside it is
 * the palette's accentBright (the additions' focusOnDark): violet is 2.27:1
 * on this background, accentBright 9.75:1, and 6.44:1 on the selected row.
 */
export const SIDEBAR = {
  bg: "#292044",
  text: "#f0eaff",
  muted: "#c0b5e1",
  active: "#4b3678",
  activeText: "#f3e7ff",
  border: "#493b68",
  focus: "#8dd9ff",
  /** A row under the pointer: the text colour, faint. */
  hover: "rgba(240, 234, 255, 0.08)",
  /** A count beside a page: the text colour, faint, on any row. */
  count: "rgba(240, 234, 255, 0.16)",
} as const;

/**
 * The status tag tones: a tint, the text drawn on it, and a border only where
 * the tone has one. `machine` (teal-blue) is a value DW read that nobody has
 * checked, never violet and never green (the additions' valueState); only a
 * person's check is `ok`. `unk` (the unknown state) is dashed and means
 * nothing else. `theme.test.ts` measures every text-on-tint pair, composited
 * on both surfaces where the tint is translucent.
 */
export const STATUS_TONES = {
  ok: { bg: seed.colorSuccessBg!, fg: seed.colorSuccessText!, border: null },
  err: { bg: seed.colorErrorBg!, fg: seed.colorErrorText!, border: null },
  warn: { bg: seed.colorWarningBg!, fg: seed.colorWarningText!, border: null },
  // Warm like a warning, outlined: provisional, not a problem.
  gold: {
    bg: seed.colorWarningBg!,
    fg: seed.colorWarningText!,
    border: seed.colorWarningBorder!,
  },
  pri: { bg: seed.colorInfoBg!, fg: seed.colorInfoText!, border: null },
  geek: { bg: seed.colorPrimaryBg!, fg: PRIMARY_COLOR, border: null },
  machine: { bg: "#e1f4ff", fg: "#006c9f", border: null },
  unk: { bg: "#f8f6fc", fg: seed.colorTextSecondary!, border: "#6c627f" },
  gray: { bg: seed.colorFill!, fg: seed.colorTextSecondary!, border: null },
  grayStrong: { bg: seed.colorFill!, fg: seed.colorText!, border: null },
  outline: {
    bg: "transparent",
    fg: seed.colorTextSecondary!,
    border: seed.colorBorder!,
  },
} as const;

export type StatusTone = keyof typeof STATUS_TONES;

/** The tag's shape: the registry's xs corner for a status and a code alike. */
export const STATUS_TAG_SHAPE = {
  radius: 4,
  codeRadius: 4,
  weight: 600,
  codeWeight: 500,
  paddingInline: 8,
} as const;

/**
 * The "Hỏi DW" chat's tokens (the additions' `component.chat`): Ant Design X
 * draws it as it always has (keep the chat's UX and
 * functions, apply the design), and these are the only things Indigo
 * changes in it. `AssistantChat` reads the bubbles' and chips' colours from
 * here and hands `chatTheme` to its `XProvider`.
 */
export const CHAT = {
  userBubbleBg: seed.colorPrimaryBg!,
  userBubbleBorder: "#c0b5e1",
  userBubbleText: seed.colorText!,
  assistantBubbleBg: PAGE_BACKGROUND,
  assistantBubbleBorder: seed.colorBorderSecondary!,
  assistantBubbleText: seed.colorText!,
  avatarBg: PRIMARY_COLOR,
  metaText: seed.colorTextSecondary!,
  promptBg: seed.colorPrimaryBg!,
  promptBorder: "#c0b5e1",
  promptText: PRIMARY_COLOR,
  rowCurrentBg: seed.colorPrimaryBg!,
  /** Sender's outline: 3:1 like every field (Ant Design X's own is ~1.1:1). */
  composerBorder: seed.colorBorder!,
  bubbleRadius: 12,
  bubbleCornerRadius: 4,
} as const;

/** The chat's theme, for its `XProvider`: only what `CHAT` changes. */
export const chatTheme = {
  components: {
    // Bubble draws its corner at twice `borderRadius`, the avatar's corner at
    // `borderRadiusXS`.
    Bubble: {
      borderRadius: CHAT.bubbleRadius / 2,
      borderRadiusXS: CHAT.bubbleCornerRadius,
    },
    Sender: { colorBorderInput: CHAT.composerBorder },
  },
} as const;

/**
 * The sidebar's own theme (and the drawer's below `lg`), nested inside the
 * app's: antd's dark algorithm seeded from the sidebar's colours, so the
 * brand, the workspace switch, the menu, its counts and the fold all read
 * dark tokens without a colour of their own. Focus is accentBright here.
 */
export const sidebarTheme: ThemeConfig = {
  cssVar: { key: SIDEBAR_THEME_CLASS },
  algorithm: theme.darkAlgorithm,
  token: {
    colorPrimary: PRIMARY_COLOR,
    colorBgBase: SIDEBAR.bg,
    colorBgContainer: SIDEBAR.bg,
    colorBgLayout: SIDEBAR.bg,
    colorTextBase: SIDEBAR.text,
    colorText: SIDEBAR.text,
    colorTextSecondary: SIDEBAR.muted,
    colorTextTertiary: SIDEBAR.muted,
    colorTextDescription: SIDEBAR.muted,
    colorBorder: SIDEBAR.muted,
    colorBorderSecondary: SIDEBAR.border,
    colorSplit: SIDEBAR.border,
    colorPrimaryBorder: SIDEBAR.focus,
    colorFill: SIDEBAR.count,
    colorFillSecondary: SIDEBAR.count,
    colorFillTertiary: SIDEBAR.hover,
    colorFillQuaternary: SIDEBAR.hover,
  },
  components: {
    Layout: { siderBg: SIDEBAR.bg },
    // The drawer below lg is the sidebar, on the sidebar's colour.
    Drawer: { colorBgElevated: SIDEBAR.bg },
    Menu: {
      darkItemBg: SIDEBAR.bg,
      darkSubMenuItemBg: SIDEBAR.bg,
      darkPopupBg: SIDEBAR.bg,
      darkItemColor: SIDEBAR.text,
      darkItemHoverColor: SIDEBAR.text,
      darkItemHoverBg: SIDEBAR.hover,
      darkItemSelectedBg: SIDEBAR.active,
      darkItemSelectedColor: SIDEBAR.activeText,
      darkGroupTitleColor: SIDEBAR.muted,
      itemHeight: 32,
      itemMarginBlock: 2,
      itemMarginInline: MENU_ITEM_MARGIN_INLINE,
      itemBorderRadius: 8,
      subMenuItemBorderRadius: 8,
      itemPaddingInline: 12,
      iconMarginInlineEnd: 12,
      // The folded menu fills the rail rather than being its 60px: when the
      // pages outgrow the window the rail scrolls, its scrollbar takes 8px,
      // and a fixed-width menu then overflowed sideways.
      collapsedWidth: "100%",
      // The page on screen is marked by antd's own bar as well as its fill,
      // so not by colour alone.
      activeBarWidth: 2,
      activeBarHeight: 0,
      activeBarBorderWidth: 0,
      // With an active bar antd widens every row to the full menu
      // (`calc(100% + activeBarBorderWidth)`) and still adds itemMarginInline:
      // each row stood 8px past the sidebar, which scrolled sideways, folded
      // or not. The rows keep antd's own inset width instead.
      // `itemWidth` is antd 6.6.5's internal token (not in its types);
      // screens.spec.ts "folded sidebar" goes red if an upgrade drops it.
      ...({
        itemWidth: `calc(100% - ${2 * MENU_ITEM_MARGIN_INLINE}px)`,
      } as Record<string, string>),
    },
  },
};

/**
 * The one owner of colour, type, radius and motion (CLAUDE.md "Web UI").
 *
 * Nothing else defines a colour: Tailwind's colours are these variables, and a
 * screen reads `theme.useToken()` or `--ant-*`.
 * `apps/web/components/__tests__/theme.test.ts` measures every contrast pair
 * the UI rules name, and checks that every variable `globals.css` maps exists.
 */
export const appTheme: ThemeConfig = {
  cssVar: { key: THEME_ROOT_CLASS },
  token: {
    ...seed,
    // antd's description text (`Typography type="secondary"`, help and empty
    // texts) reads the tertiary step: subtle, 5.13:1 on the page.
    colorTextDescription: seed.colorTextTertiary,
    // A placeholder is an example, read: subtle, never the disabled step.
    colorTextPlaceholder: seed.colorTextTertiary,
  },
  components: {
    // The bar over the page: white, a line under it (the registry's topbar).
    Layout: {
      headerBg: derived.colorBgContainer,
      headerHeight: SHELL_BAR_HEIGHT,
      headerPadding: "0 20px",
      bodyBg: derived.colorBgLayout,
      siderBg: SIDEBAR.bg,
    },
    // A light menu (a dropdown's, a page's own): rounded rows, the selected
    // one on the primary tint. The sidebar's is `sidebarTheme`'s.
    Menu: {
      itemBg: "transparent",
      subMenuItemBg: "transparent",
      horizontalItemSelectedBg: "transparent",
      horizontalLineHeight: "46px",
      itemColor: seed.colorTextSecondary,
      itemHoverColor: seed.colorText,
      itemHoverBg: seed.colorFillTertiary,
      itemSelectedBg: derived.colorPrimaryBg,
      itemSelectedColor: derived.colorPrimary,
      itemActiveBg: seed.colorFillSecondary,
      itemHeight: 32,
      itemMarginBlock: 2,
      itemMarginInline: 8,
      itemBorderRadius: 8,
      subMenuItemBorderRadius: 8,
      itemPaddingInline: 12,
      iconMarginInlineEnd: 10,
      activeBarHeight: 2,
      activeBarBorderWidth: 0,
    },
    // 8px corners like every control (not pills); labels
    // semibold, as the registry's buttons.
    Button: {
      fontWeight: 600,
      primaryShadow: "none",
      defaultShadow: "none",
      dangerShadow: "none",
    },
    // A panel: the registry's 18px corner, its title at the heading size.
    Card: {
      borderRadiusLG: PANEL_RADIUS,
      headerFontSize: 13,
      headerFontSizeSM: 13,
      headerHeightSM: 36,
    },
    // Rows 40px: 10px above and below a 12px line.
    // An empty list or table says something the reader needs: subtle, never
    // the disabled step antd draws it in.
    List: { colorTextDisabled: seed.colorTextTertiary },
    // antd wraps both in a Spin, whose class states the theme's variables
    // again: without this one, the two beside it never reach the words.
    Spin: { colorTextDisabled: seed.colorTextTertiary },
    Table: {
      colorTextDisabled: seed.colorTextTertiary,
      headerBg: "#f8f6fc",
      headerColor: seed.colorTextSecondary,
      headerSplitColor: "transparent",
      cellPaddingBlock: 10,
      cellPaddingInline: 12,
      cellPaddingBlockSM: 8,
      cellPaddingInlineSM: 10,
      // Opaque: a fixed column's cells take this colour on hover, and a
      // translucent one lets the scrolled cells beneath show through (the
      // master data's "Xem" under a long heading).
      // The registry's surface2.
      rowHoverBg: "#f8f6fc",
      footerBg: derived.colorBgContainer,
      footerColor: seed.colorTextTertiary,
    },
    // A filter's tabs: on the secondary surface, the one chosen white and violet.
    Segmented: {
      trackBg: "#f8f6fc",
      itemSelectedBg: derived.colorBgContainer,
      itemSelectedColor: derived.colorPrimary,
      itemColor: seed.colorTextSecondary,
      itemHoverColor: seed.colorText,
      trackPadding: 2,
    },
    Tabs: {
      itemColor: seed.colorTextSecondary,
      itemSelectedColor: derived.colorPrimary,
      itemHoverColor: seed.colorText,
      inkBarColor: derived.colorPrimary,
    },
    // A field under the pointer darkens to the muted text (the registry's).
    Input: { hoverBorderColor: seed.colorTextSecondary },
    InputNumber: { hoverBorderColor: seed.colorTextSecondary },
    Select: { hoverBorderColor: seed.colorTextSecondary },
    DatePicker: { hoverBorderColor: seed.colorTextSecondary },
    // An antd `Tag` with a status colour writes its text in that colour on
    // the colour's own tint; the registry's are made for text (`StatusTag`
    // reads the same pairs from `STATUS_TONES`).
    Tag: {
      colorSuccess: seed.colorSuccessText,
      colorWarning: seed.colorWarningText,
      colorError: seed.colorErrorText,
    },
    Breadcrumb: {
      fontSize: 12,
      itemColor: seed.colorTextSecondary,
      linkColor: seed.colorTextSecondary,
      lastItemColor: seed.colorText,
      separatorColor: seed.colorTextTertiary,
    },
  },
};
