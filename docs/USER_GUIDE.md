# Hands-On User Guide

This guide walks through every practical workflow in `doc-eval-bench` from `D:\Project\AI` on Windows PowerShell (with Bash equivalents noted where relevant).

---

## 0. Running Commands in PowerShell

After running `uv sync`, all executables live in `D:\Project\AI\.venv\Scripts\`. You can invoke commands in either of two ways:

- **Option A — Direct `.venv` executable (works in any fresh PowerShell window):**
  ```powershell
  .\.venv\Scripts\bench.exe validate-dataset
  .\.venv\Scripts\pytest.exe -v
  ```
- **Option B — Using `uv run` (add `uv` to your current PowerShell `PATH`):**
  ```powershell
  $env:PATH = "$HOME\.local\bin;" + $env:PATH
  uv run bench validate-dataset
  uv run pytest -v
  ```

---

## 1. Validate the 40-PDF Dataset & Run Tests

Verify that all 40 PDFs, 40 ground-truth JSONs, Tier 3 zero-text invariants, Hungarian F1 math, SQLite/JSONL storage, OpenTelemetry span export, and FastMCP tools work cleanly:

```powershell
.\.venv\Scripts\bench.exe validate-dataset
.\.venv\Scripts\pytest.exe -v
```

Expected output: `Dataset valid: 40 documents (tiers={1: 10, 2: 10, 3: 10, 4: 10}, canary=12)` and `13 passed`.

---

## 2. Run Benchmarks (`offline-sim` Mode — No API Keys Needed)

Run a fast 12-document canary benchmark or the full 480-evaluation (`40 docs × 4 pipelines × 3 passes`) suite:

```powershell
# Fast canary check (12 docs x 2 pipelines = 24 runs)
.\.venv\Scripts\bench.exe run --pipelines docling_flash,pymupdf_mini --subset canary --passes 1 --mode offline-sim --out results/canary.jsonl

# Full benchmark across all 4 pipelines + web dashboard export
.\.venv\Scripts\bench.exe run --pipelines all --passes 3 --mode offline-sim --concurrency 4 --out results/latest.jsonl --export-web dashboard/public/results.json
```

---

## 3. Summarize Results & Inspect Failure Diffs

Generate leaderboard tables, per-tier breakdowns, Markdown snippets, and side-by-side ground-truth vs. prediction diffs:

```powershell
# Print overall + Tier 1-4 tables and save Markdown snippet
.\.venv\Scripts\bench.exe report results/latest.jsonl --markdown-out results/summary.md

# Inspect the 3 worst-scoring documents for pymupdf_mini
.\.venv\Scripts\bench.exe diff results/latest.jsonl --pipeline pymupdf_mini --worst 3

# Inspect a specific document across whichever pipelines ran
.\.venv\Scripts\bench.exe diff results/latest.jsonl --doc-id tier3_scan_02
```

---

## 4. Explore the Interactive Next.js Dashboard

Start the local dashboard server to browse the benchmark visually:

```powershell
npm --prefix dashboard run dev
```

Open `http://localhost:3000` in your browser. Inside the UI you can:
1. Check the **Run mode badge** in the top header (`Offline simulation` vs. `Live API telemetry`).
2. Switch **Difficulty tier** tabs (`All tiers`, `Tier 1`–`Tier 4`) to see how `pymupdf_mini` drops on Tier 2 tables (`77.9%`) and Tier 3 scans (`0.0%`) while `docling_flash` and `native_vlm` hold steady.
3. Click any pipeline node on the **Unit economics Pareto frontier** scatter plot or row in the **Pipeline leaderboard** (note the **Parse / LLM Split** bar) to filter the document list.
4. Inspect failures in the **Document inspector & JSON diff viewer** using `Math failed` / `F1 < 95%` / `Schema failed` filters, view the **Math reconciliation strip** (`∑ items = subtotal - discount + tax = grand_total`), check Hungarian-aligned line items, or toggle **Raw JSON**.

To produce a static build (`dashboard/out/`) ready for Vercel or static hosting:
```powershell
npm --prefix dashboard run build
```

---

## 5. Run Against Real LLM / VLM APIs (`--mode live`)

### Step A: Save API Keys Safely to `.env`
Never paste keys into chat or commit `.env`. Use hidden terminal input in PowerShell:

```powershell
# Gemini key (powers docling_flash and native_vlm)
$sec = Read-Host "Enter GEMINI_API_KEY" -AsSecureString; $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); Add-Content .env ("GEMINI_API_KEY=" + [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr))

# OpenAI key (powers pymupdf_mini, or native_vlm if DOC_EVAL_NATIVE_VLM_MODEL=gpt-4o)
$sec = Read-Host "Enter OPENAI_API_KEY" -AsSecureString; $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); Add-Content .env ("OPENAI_API_KEY=" + [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr))

# Together or Groq key (powers open_vlm)
$sec = Read-Host "Enter GROQ_API_KEY" -AsSecureString; $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); Add-Content .env ("GROQ_API_KEY=" + [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr))
```

### Step B: Run Live Canary or Full Benchmark
You can benchmark just the pipelines whose keys you added (e.g., Gemini only):

```powershell
.\.venv\Scripts\bench.exe run --pipelines docling_flash --subset canary --passes 1 --mode live --out results/live_canary.jsonl --export-web dashboard/public/results.json
```

Or run all 4 pipelines live once all keys are set:
```powershell
.\.venv\Scripts\bench.exe run --pipelines all --passes 3 --mode live --out results/live.jsonl --export-web dashboard/public/results.json
```

Refresh `http://localhost:3000` (or rebuild `dashboard/`) to view your live telemetry.

---

## 6. Test Your Own Invoice PDF

To test any custom invoice PDF using `docling_flash` (change `--mode` to `live` if `GEMINI_API_KEY` is in `.env`, or `offline-sim` to test the local `pdfplumber-layout` parser):

```powershell
.\.venv\Scripts\python.exe -c "import json; from doc_eval.mcp_server import run_single_eval; fn = getattr(run_single_eval, 'fn', run_single_eval); print(json.dumps(fn('C:/path/to/your_invoice.pdf', pipeline='docling_flash', mode='live'), indent=2))"
```

---

## 7. Query SQLite & OpenTelemetry Traces

Inspect historical runs in `results/bench.db`:
```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; conn=sqlite3.connect('results/bench.db'); print(conn.execute('SELECT run_id, run_mode, passes, num_docs FROM runs').fetchall())"
```

Inspect recent OpenTelemetry spans (`parse_pdf`, `llm_call`, `validate_schema`) in `results/traces.jsonl`:
```powershell
Get-Content results/traces.jsonl -Tail 6
```

---

## 8. Connect FastMCP Server (`bench-mcp`) to an IDE Agent

Add to your Cursor / Claude Desktop / MCP client config (using forward slashes or escaped backslashes on Windows):

```json
{
  "mcpServers": {
    "doc-eval-bench": {
      "command": "D:/Project/AI/.venv/Scripts/bench-mcp.exe",
      "args": []
    }
  }
}
```

Once connected, you can ask your IDE agent:
- *"Use `get_worst_failures` on `results/latest.jsonl` for `pymupdf_mini` and explain why Tier 2 failed."*
- *"Compare all pipelines on `tier3_scan_04` using `compare_pipelines`."*
- *"Run `run_single_eval` on `data/golden_pdfs/tier4_edge_01.pdf` with `docling_flash`."*

---

## 9. Troubleshooting

- **`uv : The term 'uv' is not recognized`**: Add `$HOME\.local\bin` to `$env:PATH`, or invoke `.\.venv\Scripts\bench.exe` / `.\.venv\Scripts\pytest.exe` directly.
- **`Cannot run in 'live' mode because credentials are missing`**: Either add the listed provider API key(s) to `.env` or pass `--mode offline-sim`.
- **Dashboard shows stale numbers after a new `bench run`**: Pass `--export-web dashboard/public/results.json` to `bench run` (or `bench report`), then restart `npm --prefix dashboard run dev` or re-run `npm --prefix dashboard run build` (since `app/page.tsx` statically bundles `public/results.json`).
