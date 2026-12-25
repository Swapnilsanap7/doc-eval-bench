import { ImageResponse } from "next/og";

export const dynamic = "force-static";
export const alt =
  "doc-eval-bench — Document Extraction Benchmark & Eval Harness";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "72px",
          backgroundColor: "#0d0e10",
          color: "#f3f4f6",
          fontFamily: "sans-serif",
        }}
      >
        <div
          style={{
            display: "flex",
            fontSize: 28,
            color: "#10b981",
            letterSpacing: 2,
            textTransform: "uppercase",
          }}
        >
          Measured, not just prompted
        </div>
        <div
          style={{
            display: "flex",
            fontSize: 92,
            fontWeight: 700,
            marginTop: 24,
          }}
        >
          doc-eval-bench
        </div>
        <div
          style={{
            display: "flex",
            fontSize: 40,
            color: "#9ca3af",
            marginTop: 20,
            lineHeight: 1.35,
          }}
        >
          Document extraction benchmark &amp; eval harness — PyMuPDF vs
          Docling vs VLMs on 40 stratified PDFs
        </div>
        <div
          style={{
            display: "flex",
            fontSize: 34,
            color: "#10b981",
            marginTop: 44,
          }}
        >
          Open VLM: 100% line-item F1 on Tier-3 degraded scans
        </div>
      </div>
    ),
    { ...size }
  );
}
