import type { Metadata } from "next";
import { ReactNode } from "react";
import "./globals.css";
import { I18nProvider, LANG_BOOT } from "@/lib/i18n";
import { Provider } from "@/lib/store";
import Shell from "@/components/Shell";

export const metadata: Metadata = { title: "Voice Cloner", description: "Urdu + English voice cloning studio" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    // lang/dir are switched on the client (English | اردو); the boot script sets them before first paint.
    <html lang="en" dir="ltr" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: LANG_BOOT }} />
        {/* Nastaliq for the Urdu interface. A plain stylesheet link (not next/font) so builds never need the network; the font files load only when Urdu text is shown. */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="" />
        <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Nastaliq+Urdu:wght@400;600&display=swap" />
      </head>
      <body><I18nProvider><Provider><Shell>{children}</Shell></Provider></I18nProvider></body>
    </html>
  );
}
