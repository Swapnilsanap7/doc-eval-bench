import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "doc-eval-bench — Document Extraction Benchmark & Eval Harness",
  description:
    "Measured document extraction benchmark comparing PyMuPDF, Docling/layout parsing, Native VLM, and Open VLM across 40 stratified PDFs.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#0d0e10] text-[#f3f4f6] font-sans antialiased">
        {children}
      </body>
    </html>
  );
}
