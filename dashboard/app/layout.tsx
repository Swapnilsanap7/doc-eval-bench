import type { Metadata, Viewport } from "next";
import Script from "next/script";
import "./globals.css";

const SITE_URL = "https://doc-eval-bench.vercel.app";
const TITLE =
  "doc-eval-bench — Document Extraction Benchmark & Eval Harness";
const DESCRIPTION =
  "Measured document extraction benchmark comparing PyMuPDF, Docling/layout parsing, Native VLM, and Open VLM across 40 stratified PDFs — line-item F1, math invariants, latency and cost per 1k docs. Open VLM scored 100% F1 on Tier-3 degraded scans.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: TITLE,
  description: DESCRIPTION,
  keywords: [
    "document extraction benchmark",
    "invoice extraction",
    "LLM evaluation harness",
    "PyMuPDF",
    "Docling",
    "vision language model",
    "VLM",
    "OCR benchmark",
    "line-item F1",
    "structured extraction",
  ],
  authors: [{ name: "Swapnil Sanap", url: "https://github.com/Swapnilsanap7" }],
  alternates: {
    canonical: "/",
  },
  robots: {
    index: true,
    follow: true,
  },
  openGraph: {
    type: "website",
    url: SITE_URL,
    siteName: "doc-eval-bench",
    title: TITLE,
    description: DESCRIPTION,
    locale: "en_US",
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
  },
};

export const viewport: Viewport = {
  themeColor: "#0d0e10",
};

const jsonLd = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "SoftwareApplication",
      name: "doc-eval-bench",
      url: SITE_URL,
      description: DESCRIPTION,
      applicationCategory: "DeveloperApplication",
      operatingSystem: "Cross-platform",
      author: {
        "@type": "Person",
        name: "Swapnil Sanap",
        url: "https://github.com/Swapnilsanap7",
      },
      codeRepository: "https://github.com/Swapnilsanap7/doc-eval-bench",
      offers: {
        "@type": "Offer",
        price: "0",
        priceCurrency: "USD",
      },
    },
    {
      "@type": "Dataset",
      name: "doc-eval-bench benchmark results",
      url: SITE_URL,
      description:
        "Leaderboard results for document extraction pipelines (PyMuPDF, Docling/layout parsing, Native VLM, Open VLM) evaluated on 40 stratified invoice/PO PDFs across 4 difficulty tiers, scored by Hungarian-aligned line-item F1, schema validity, math invariant pass rate, latency and cost.",
      creator: {
        "@type": "Person",
        name: "Swapnil Sanap",
        url: "https://github.com/Swapnilsanap7",
      },
      distribution: {
        "@type": "DataDownload",
        encodingFormat: "application/json",
        contentUrl: `${SITE_URL}/results.json`,
      },
    },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#0d0e10] text-[#f3f4f6] font-sans antialiased">
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
        <Script
          src="https://www.googletagmanager.com/gtag/js?id=G-KEYHHRDE36"
          strategy="afterInteractive"
        />
        <Script id="google-analytics" strategy="afterInteractive">
          {`window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-KEYHHRDE36');`}
        </Script>
        {children}
      </body>
    </html>
  );
}
