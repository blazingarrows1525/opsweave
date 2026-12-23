// globals.css declares the CSS layer order, so it must load before React Flow's styles.
import "./globals.css";
import "@xyflow/react/dist/style.css";
import type { Metadata } from "next";
import { AppShell } from "@/components/app-shell";
import { Providers } from "@/components/providers";

export const metadata: Metadata = {
  title: "OpsWeave — Evidence-Gated Incident Intelligence",
  description: "Multimodal microservice root-cause investigation platform",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="font-sans antialiased">
        <Providers>
          <AppShell>{children}</AppShell>
        </Providers>
      </body>
    </html>
  );
}