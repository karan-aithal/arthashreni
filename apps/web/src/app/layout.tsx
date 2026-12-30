import type { Metadata } from "next";
import localFont from "next/font/local";
import { Shell } from "@/components/Shell";
import { THEME_SCRIPT } from "@/lib/theme";
import "@/styles/globals.scss";

export const metadata: Metadata = { title: "ArthaShreni", description: "Read-only investment decision support (local)" };

// Local files (SIL Open Font License, src/fonts/LICENSE.txt): no request leaves this computer for a font.
const sans = localFont({
  variable: "--sans",
  src: [{ path: "../fonts/IBMPlexSans-Regular.woff2", weight: "400" }, { path: "../fonts/IBMPlexSans-SemiBold.woff2", weight: "600" }],
});
const mono = localFont({
  variable: "--mono",
  src: [{ path: "../fonts/IBMPlexMono-Regular.woff2", weight: "400" }, { path: "../fonts/IBMPlexMono-Medium.woff2", weight: "500" }],
});

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
      <body><Shell>{children}</Shell></body>
    </html>
  );
}
