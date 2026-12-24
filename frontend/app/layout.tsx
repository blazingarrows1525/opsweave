import "./globals.css";
import type { Metadata, Viewport } from "next";
import { Archivo, Martian_Mono } from "next/font/google";

const archivo = Archivo({ subsets: ["latin"], axes: ["wdth"], variable: "--font-archivo", display: "swap" });
const martian = Martian_Mono({ subsets: ["latin"], axes: ["wdth"], variable: "--font-martian", display: "swap", preload: false });

export const metadata: Metadata = {
  title: { default: "OpsWeave: find what broke, with proof", template: "%s | OpsWeave" },
  description:
    "OpsWeave reads your metrics, logs and traces, names the service that failed and shows its evidence. When the evidence is thin, it says so.",
};

export const viewport: Viewport = { themeColor: "#05070d" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${archivo.variable} ${martian.variable} dark`}>
      <body className="font-sans antialiased bg-ops-bg text-ops-text selection:bg-ops-accent selection:text-black">{children}</body>
    </html>
  );
}
