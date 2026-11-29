import type { Metadata } from "next";
import { ReactNode } from "react";
import "./globals.css";
import { Provider } from "@/lib/store";
import Shell from "@/components/Shell";

export const metadata: Metadata = { title: "Voice Cloner", description: "Urdu + English voice cloning studio" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body><Provider><Shell>{children}</Shell></Provider></body>
    </html>
  );
}
