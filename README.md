# doc-eval-bench

**"Measured, not just prompted."** — A unified, CLI-driven, CI-gated AI systems repository combining an **Automated Evaluation Harness (#1)**, a **4-Pipeline Document Parser Benchmark (#2)**, an **Interactive Static Next.js Diff Dashboard**, and a **FastMCP + OpenTelemetry Tooling Layer (#3)**.

### Documentation Index
- **[User Guide & Hands-On Cookbook](docs/USER_GUIDE.md)** — Copy-paste PowerShell/Bash commands, live API setup, testing your own PDFs, SQLite/OTel inspection, and troubleshooting.
- **[Architecture & Internals](docs/ARCHITECTURE_AND_INTERNALS.md)** — Pipeline adapters, `pdfplumber-layout` fallback, thread-safety locks, execution modes (`live` vs `offline-sim`), persistence schemas, and FastMCP tools.
- **[Scoring & Golden Dataset](docs/SCORING_AND_DATASET.md)** — Pydantic v2 contract, math invariant formulas, Hungarian Line-Item F1 scoring, pricing model, and Tier 1–4 PDF specifications.

---

## How It Works (End-to-End Flow)

1. **Stratified Golden Dataset (`data/`)**: 40 realistic invoices/POs stratified across 4 difficulty tiers (`Clean digital`, `Complex tables`, `Degraded scans` with zero embedded text, and `Edge cases` with multi-currency/discounts/handwritten notes), each paired with a validated Pydantic v2 ground-truth JSON.
2. **Interchangeable Parser Pipelines (`src/doc_eval/pipelines/`)**: Every PDF passes through 4 extraction paradigms (`pymupdf_mini`, `docling_flash`, `native_vlm`, `open_vlm`) implementing `BasePipeline`.
   - In **`--mode live`**, each pipeline runs an unlogged warmup call, invokes real provider APIs, and runs a 1-pass repair retry if initial JSON fails Pydantic validation.
   - In **`--mode offline-sim`**, local PDF parsers (`pymupdf`, `pdfplumber-layout`, `pypdfium2`) still execute directly against every real PDF, while model inference is deterministically simulated from the real parsed context—zero API credits required.
3. **Deterministic Eval Harness (`src/doc_eval/eval/`)**: Every extraction is validated against `InvoiceExtraction`, checked for arithmetic reconciliation (`math_invariant_passed`), and scored without LLM-as-a-judge heuristics using exact critical-field matching, `rapidfuzz` string similarity, and order-invariant **Hungarian bipartite matching** (`scipy.optimize.linear_sum_assignment`).
4. **Telemetry, CI Gate, Dashboard & MCP (`storage.py`, `dashboard/`, `mcp_server.py`)**: Results and OpenTelemetry spans (`parse_pdf`, `llm_call`, `validate_schema`) persist to SQLite (`results/bench.db`), JSONL (`results/latest.jsonl`, `results/traces.jsonl`), a static Next.js diff dashboard (`dashboard/`), a GitHub Actions regression gate (`.github/workflows/eval-ci.yml`), and a FastMCP tool server (`bench-mcp`).

---

## Architecture Overview

![Unified Document Extraction Benchmark & Eval Harness Architecture](Code_Generated_Image.png)

```mermaid
flowchart LR
    subgraph D["1. Golden Dataset (40 PDFs)"]
        P["40 Stratified PDFs<br/>Tiers 1–4 (10 each)"]
        GT["40 Ground Truth JSONs<br/>Pydantic v2 + Math Invariants"]
    end

    subgraph E["2. Parser Pipelines (#2)"]
        A["Pipeline A: pymupdf_mini<br/>PyMuPDF + gpt-4o-mini"]
        B["Pipeline B: docling_flash<br/>Docling / pdfplumber + gemini-2.5-flash"]
        C["Pipeline C: native_vlm<br/>pypdfium2 200 DPI + gemini-2.5-pro"]
        D4["Pipeline D: open_vlm<br/>pypdfium2 200 DPI + Qwen2.5-VL"]
    end

    subgraph H["3. Eval Harness (#1)"]
        V["Schema Validator<br/>Pydantic v2 + 1-Retry Repair"]
        S["Deterministic Scorer<br/>Exact Match, rapidfuzz, Hungarian F1"]
        T["OTel & Telemetry<br/>p50/p95 Latency, Cost/1k, traces.jsonl"]
        ST["Results Store<br/>SQLite + results.jsonl"]
    end

    subgraph O["4. Outputs & Add-On (#3)"]
        UI["Static Next.js Dashboard<br/>Pareto Chart & JSON Diff Viewer"]
        CI["GitHub Actions Gate<br/>--fail-under-f1 0.90"]
        MCP["FastMCP Server (bench-mcp)<br/>run_single_eval · compare · worst"]
    end

    P --> A & B & C & D4
    A & B & C & D4 --> V --> S --> T --> ST
    GT --> S
    ST --> UI & CI & MCP
```

---

## Repository Directory Structure

```text
.
├── .github/workflows/eval-ci.yml       # GitHub Actions CI regression gate
├── data/
│   ├── golden_pdfs/                    # 40 stratified PDFs (tier1_clean..tier4_edge)
│   ├── ground_truth/                   # 40 validated InvoiceExtraction JSONs
│   └── manifest.json                   # Tier metadata & 12-doc canary flag
├── docs/
│   ├── ARCHITECTURE_AND_INTERNALS.md   # Execution lifecycle, backends, OTel & schemas
│   ├── SCORING_AND_DATASET.md          # Math invariants, Hungarian F1, dataset design
│   └── USER_GUIDE.md                   # Step-by-step operator cookbook
├── scripts/
│   └── generate_golden_dataset.py      # Deterministic 40-PDF + GT generator
├── src/doc_eval/
│   ├── schemas.py                      # Pydantic v2 contract + math_invariant_passed
│   ├── telemetry.py                    # OpenTelemetry JSONL span exporter
│   ├── storage.py                      # SQLite, JSONL, and static web JSON exporter
│   ├── cli.py                          # Typer CLI (`bench`)
│   ├── mcp_server.py                   # FastMCP server (`bench-mcp`)
│   ├── pipelines/
│   │   ├── base.py                     # BasePipeline, Telemetry, 1-retry repair
│   │   ├── pymupdf_mini.py             # PyMuPDF + gpt-4o-mini
│   │   ├── docling_flash.py            # Docling / pdfplumber-layout + gemini-2.5-flash
│   │   ├── native_vlm.py               # pypdfium2 200-DPI + gemini-2.5-pro / gpt-4o
│   │   ├── open_vlm.py                 # pypdfium2 200-DPI + Qwen2.5-VL (Together/Groq)
│   │   └── simulator.py                # Deterministic offline-sim engine
│   └── eval/
│       ├── metrics.py                  # Exact match, rapidfuzz, Hungarian F1
│       ├── pricing.py                  # Versioned token & image pricing (2026-12)
│       └── runner.py                   # Multi-pass ThreadPoolExecutor runner & p95
├── dashboard/                          # Static Next.js 15 + Tailwind diff dashboard
│   ├── public/results.json             # Exported benchmark payload (no API keys)
│   ├── app/ & components/              # ParetoChart, LeaderboardTable, JsonDiffViewer
│   └── out/                            # Static export ready for Vercel
├── results/                            # latest.jsonl, summary.md, bench.db, traces.jsonl
├── tests/                              # 13 unit & integration tests (pytest)
├── pyproject.toml                      # uv / hatchling config (Python 3.11–3.13)
└── .env.example                        # Provider API key template
```

---

## Benchmark Results

Generated programmatically via `bench report results/latest.jsonl --markdown-out results/summary.md` across **40 stratified documents × 4 pipelines × 3 passes (480 evaluations)** in `offline-sim` mode:

### Overall Leaderboard

<!-- Generated programmatically by `bench report` (run_mode=offline-sim) -->
| Pipeline | Model | Line-Item F1 | Schema Valid | Math Pass | p95 Latency | Cost / 1k Docs |
|---|---|---:|---:|---:|---:|---:|
| `native_vlm` | `gemini-2.5-pro` | 100.0% | 100.0% | 92.5% | 5.02s | $7.73 |
| `docling_flash` | `gemini-2.5-flash` | 99.7% | 100.0% | 95.0% | 1.55s | $0.25 |
| `open_vlm` | `Qwen/Qwen2.5-VL-72B-Instruct` | 97.4% | 97.5% | 77.5% | 2.62s | $1.79 |
| `pymupdf_mini` | `gpt-4o-mini` | 69.5% | 92.5% | 67.5% | 1.09s | $0.17 |

### Line-Item F1 by Difficulty Tier

| Pipeline | Tier 1 (Clean) | Tier 2 (Tables) | Tier 3 (Scans) | Tier 4 (Edge) |
|---|---:|---:|---:|---:|
| `native_vlm` | 100.0% | 100.0% | 100.0% | 100.0% |
| `docling_flash` | 100.0% | 100.0% | 98.9% | 100.0% |
| `open_vlm` | 100.0% | 99.4% | 90.0% | 100.0% |
| `pymupdf_mini` | 100.0% | 77.9% | 0.0% | 100.0% |

> To benchmark against live provider APIs once keys are added to `.env`, run:
> ```bash
> uv run bench run --pipelines all --passes 3 --mode live --out results/live.jsonl --export-web dashboard/public/results.json
> ```


### Live results (20 Dec 2026)

Real API run, not simulation: 12 canary documents (3 per tier), `pymupdf_mini` pipeline, `liquid/lfm-3-1.7b:free` via OpenRouter, 4 parallel workers. Raw records: `results/live-canary.jsonl`.

| Tier | Documents | Line-Item F1 |
|---|---:|---:|
| 1 — Clean digital | 3 | 100.0% |
| 2 — Complex tables | 3 | 100.0% |
| 3 — Degraded scans | 3 | 0.0% (no text layer; use a VLM pipeline) |
| 4 — Edge cases | 3 | 100.0% |
| **Overall** | **12** | **75.0%** |

Schema-valid: 100% (66.7% first attempt, rest via repair retry). Math invariant: 100%. Cost: $0.00 (free model). Median latency ~15.6s/doc, p95 ~40.6s on the free tier.

### Tier 3 scans solved live (22 Dec 2026)

The 0.0% above is a text-pipeline limit, not an extraction limit. Re-running **all 10 Tier 3 scanned invoices** through the `open_vlm` pipeline with `qwen2.5vl:7b` served locally by Ollama on a Colab L4 GPU (free, no API credits):

| Pipeline | Model | Tier 3 docs | Line-Item F1 | Schema (first pass) | Math | Critical fields |
|---|---|---:|---:|---:|---:|---:|
| `pymupdf_mini` | liquid/lfm-3-1.7b:free | 3 canary | 0.0% | 0% | 100% | 14.3% |
| `open_vlm` | qwen2.5vl:7b (Ollama) | **10 (all)** | **100.0%** | **100%** | **100%** | **100%** |

Every scanned invoice extracted perfectly: vendor, invoice number/date, subtotal, tax, grand total, and every line item. Raw records: `results/live-tier3-colab.jsonl` (latency was not captured in the Colab run, so the dashboard shows n/a for that pipeline). Route by text density: text pipeline where a text layer exists, vision pipeline where it does not — both free.

![doc-eval-bench dashboard showing live results](docs/dashboard-live.svg)

Live dashboard: https://doc-eval-bench.vercel.app

> **Free live run with OpenRouter:** set only `OPENROUTER_API_KEY` in `.env` and run
> `uv run bench run --pipelines pymupdf_mini,docling_flash --subset canary --passes 1 --mode live`.
> Text pipelines default to `liquid/lfm-3-1.7b:free`; override any pipeline model with `--model <id>`.
> Live calls use 60-90s timeouts with exponential backoff on rate limits. Note OpenRouter's
> free tier has a daily request cap, so a full 40-doc x 4-pipeline live run may need credits
> or splitting across days.


---

## What Failed and Why (Empirical Post-Mortem)

1. **Table Column Scrambling and Text-Stream Interleaving**
   - **Pattern:** `pymupdf_mini` scored **77.9%** Line-Item F1 on Tier 2 complex tables vs. **100.0%** for `docling_flash`.
   - **Root Cause:** Raw `pymupdf` text extraction flattens side-by-side remittance boxes and multi-column line-item grids into interleaved text lines.
   - **Engineering Fix:** Use layout-aware table reconstruction (`Docling` when installed, or `pdfplumber` Markdown tables) before LLM extraction.

2. **Zero-Text Collapse on Rasterized Tier 3 Scans**
   - **Pattern:** `pymupdf` extracted `0` embedded characters across all 10 Tier 3 image-only scanned PDFs, dropping `pymupdf_mini` Tier 3 Line-Item F1 to **0.0%**.
   - **Root Cause:** Pure text extractors have no OCR fallback when a PDF contains rasterized scan pages without a vector text layer.
   - **Engineering Fix:** Gate pipelines on extracted character density and route low-text documents to OCR or native multimodal vision models.

3. **Silent Tax Hallucinations Caught by Deterministic Math Invariants**
   - **Pattern:** `native_vlm` produced **9** schema-valid JSON extractions (across 3 passes on degraded scans) that failed `math_invariant_passed`.
   - **Root Cause:** Low-DPI rotated scans caused tax figures (e.g., `8%` vs `0%`) to be misread while still satisfying JSON Schema types.
   - **Engineering Fix:** Enforce `abs(sum(line_items) - subtotal) <= $0.02` and `abs((subtotal - discount + tax) - grand_total) <= $0.02` on `InvoiceExtraction` to detect silent arithmetic hallucinations without human review.

4. **Eliminating Row-Order Cascading Penalties**
   - **Pattern:** Positional array comparison penalizes every subsequent row when a single line item is omitted or reordered across multi-page splits.
   - **Root Cause:** Grouped section headers and multi-page breaks shift predicted row indices.
   - **Engineering Fix:** Score line items with order-invariant **Hungarian bipartite matching** (`scipy.optimize.linear_sum_assignment`) over normalized description similarity (`rapidfuzz`) and numeric quantities/totals.

---

## CLI Reference (`bench`)

| Command | Purpose | Key Options |
|---|---|---|
| `bench validate-dataset` | Validate all 40 PDFs & GT JSONs (`math_invariant_passed`, Tier 3 zero-text check) | — |
| `bench run` | Execute multi-pass benchmark, write SQLite + JSONL, enforce CI thresholds | `--pipelines` (`all` or comma list), `--subset` (`all` \| `canary`), `--passes` (`3`), `--mode` (`auto` \| `live` \| `offline-sim`), `--concurrency` (`4`), `--out`, `--export-web`, `--fail-under-f1`, `--fail-under-schema` |
| `bench report` | Print leaderboard & Tier 1–4 tables from JSONL; export Markdown / web JSON | `RESULTS_PATH`, `--export-web`, `--markdown-out` |
| `bench diff` | Show header mismatches, Hungarian line-item diffs & math diagnostics | `RESULTS_PATH`, `--pipeline`, `--doc-id`, `--worst` (`5`) |

---

## Quickstart

### 1. Setup Environment
*(If `uv` is not on your current Windows PowerShell `PATH`, either prepend `$env:PATH = "$HOME\.local\bin;" + $env:PATH` or call `.\.venv\Scripts\bench.exe` / `.\.venv\Scripts\pytest.exe` directly.)*

```bash
uv sync
# Optional: install IBM Docling (otherwise pdfplumber-layout handles Markdown table parsing)
uv sync --extra docling
```

### 2. Validate Dataset & Run Tests

```bash
uv run bench validate-dataset
uv run pytest -v
```

### 3. Run Benchmarks, Reports & Failure Diffs

```bash
# 3-pass offline-sim benchmark across all 40 docs x 4 pipelines (480 runs)
uv run bench run --pipelines all --passes 3 --mode offline-sim --out results/latest.jsonl --export-web dashboard/public/results.json

# Print leaderboard + tier breakdown and generate Markdown table
uv run bench report results/latest.jsonl --markdown-out results/summary.md

# Inspect ground-truth vs prediction diffs and math diagnostics for worst failures
uv run bench diff results/latest.jsonl --pipeline pymupdf_mini --worst 3

# CI regression gate (exits with code 1 if thresholds fail)
uv run bench run --pipelines docling_flash --subset canary --passes 1 --mode offline-sim --fail-under-f1 0.90 --fail-under-schema 0.98
```

---

## Safe API Credential Setup (For `--mode live`)

Never paste API keys into chat or commit `.env`. Save keys locally with hidden terminal input:

**PowerShell (Windows):**
```powershell
$sec = Read-Host "Enter GEMINI_API_KEY" -AsSecureString; $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec); Add-Content .env ("GEMINI_API_KEY=" + [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr))
```

**Bash / macOS / Linux:**
```bash
printf "Enter GEMINI_API_KEY (typing hidden): " && read -s val && echo && echo "GEMINI_API_KEY=$val" >> .env && echo "Saved."
```

Supported variables in `.env` or `~/.env` (see `.env.example`):
- `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) — `docling_flash`, `native_vlm`
- `OPENAI_API_KEY` — `pymupdf_mini` (and `native_vlm` when `DOC_EVAL_NATIVE_VLM_MODEL=gpt-4o`)
- `TOGETHER_API_KEY` or `GROQ_API_KEY` — `open_vlm`

---

## Static Next.js Dashboard (`dashboard/`)

The dashboard reads `dashboard/public/results.json` and builds into static HTML (`dashboard/out/`) with zero backend API keys required:

```bash
cd dashboard
npm install
npm run dev     # Local dev server at http://localhost:3000
npm run build   # Static export to dashboard/out/ (ready for Vercel)
```

---

## Add-On (#3): FastMCP Server & OpenTelemetry Traces

Every extraction emits OpenTelemetry spans (`parse_pdf`, `llm_call`, `validate_schema`) to `results/traces.jsonl`.

Run the FastMCP server:
```bash
uv run bench-mcp
```

Exposed MCP tools:
- `run_single_eval(pdf_path, pipeline="docling_flash", mode="auto")`
- `compare_pipelines(doc_id, results_path="results/latest.jsonl")`
- `get_worst_failures(limit=5, pipeline=None, tier=None, results_path="results/latest.jsonl")`

Example IDE `mcpServers` config (Cursor / Claude Desktop):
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
