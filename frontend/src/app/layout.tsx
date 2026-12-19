import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ContextOS — Context Reliability & Validation Inspector",
  description:
    "Inspect retrieved context packages, trace source provenance, and verify freshness, duplicates, contradictions, and evidence coverage.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
