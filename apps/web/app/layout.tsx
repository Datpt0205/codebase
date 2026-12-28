import type { Metadata } from "next";
import { connection } from "next/server";
import localFont from "next/font/local";
import type { ReactNode } from "react";
import { THEME_ROOT_CLASS } from "@dw/ui/theme-class";
import { AppFrame } from "../components/app-frame";
import { UiRoot } from "../components/ui-root";
import { AuthProvider } from "../lib/auth/auth-context";
import "./globals.css";

/**
 * The type the theme names (`FONT_VARIABLE` in @dw/ui): Inter (Indigo Pulse), kept in `./fonts` (OFL; the variable face, 400 to 700, in
 * three subsets) and served from this app, so neither a page nor the build
 * asks Google for anything: the build's fetch from fonts.gstatic.com failed
 * one build in three (CI) and needs the site's CA behind its
 * TLS-inspecting gateway.
 *
 * One loader per subset, each declared with its `unicode-range`, and the
 * theme lists the three in turn: a browser downloads a subset only when the
 * page holds a character in its range, so Vietnamese text loads Latin and the
 * Vietnamese file, never Latin Extended. No adjusted fallback face: one would
 * cover every character and stop the list at the first subset.
 * The variable names are literals because next/font accepts nothing else;
 * `components/__tests__/theme.test.ts` compares them with the theme's.
 */
const interLatin = localFont({
  src: "./fonts/inter-latin.woff2",
  weight: "400 700",
  display: "swap",
  adjustFontFallback: false,
  declarations: [
    {
      prop: "unicode-range",
      value:
        "U+0000-00FF, U+0131, U+0152-0153, U+02BB-02BC, U+02C6, U+02DA, U+02DC, U+0304, U+0308, U+0329, U+2000-206F, U+20AC, U+2122, U+2191, U+2193, U+2212, U+2215, U+FEFF, U+FFFD",
    },
  ],
  variable: "--font-dw-sans",
});
const interVietnamese = localFont({
  src: "./fonts/inter-vietnamese.woff2",
  weight: "400 700",
  display: "swap",
  adjustFontFallback: false,
  declarations: [
    {
      prop: "unicode-range",
      value:
        "U+0102-0103, U+0110-0111, U+0128-0129, U+0168-0169, U+01A0-01A1, U+01AF-01B0, U+0300-0301, U+0303-0304, U+0308-0309, U+0323, U+0329, U+1EA0-1EF9, U+20AB",
    },
  ],
  variable: "--font-dw-sans-vi",
});
const interLatinExt = localFont({
  src: "./fonts/inter-latin-ext.woff2",
  weight: "400 700",
  display: "swap",
  adjustFontFallback: false,
  declarations: [
    {
      prop: "unicode-range",
      value:
        "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF",
    },
  ],
  variable: "--font-dw-sans-ext",
});
const jetBrainsMono = localFont({
  src: [
    { path: "./fonts/jetbrains-mono-400.woff2", weight: "400" },
    { path: "./fonts/jetbrains-mono-500.woff2", weight: "500" },
  ],
  display: "swap",
  variable: "--font-dw-mono",
});

export const metadata: Metadata = {
  title: "Digital Worker Platform",
  description:
    "Không gian làm việc của worker: duyệt, tri thức, bộ nhớ và nhật ký kiểm toán",
};

export default async function RootLayout({
  children,
}: {
  children: ReactNode;
}) {
  // Every page renders per request: the CSP nonce (middleware.ts) is minted
  // per request, and a page prerendered at build time would carry none, so
  // its scripts would be refused.
  await connection();
  return (
    <html
      lang="vi"
      className={`${THEME_ROOT_CLASS} ${interLatin.variable} ${interVietnamese.variable} ${interLatinExt.variable} ${jetBrainsMono.variable}`}
    >
      <body className="min-h-screen bg-background antialiased">
        {/* Sign-in outside the theme: a theme change can remount everything
            under it (antd's motion switch, `initKeycloak`), and the session
            must not be part of that. AuthProvider draws nothing of antd's. */}
        <AuthProvider>
          <UiRoot>
            <AppFrame>{children}</AppFrame>
          </UiRoot>
        </AuthProvider>
      </body>
    </html>
  );
}
