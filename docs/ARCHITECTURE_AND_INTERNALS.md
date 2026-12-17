# Architecture and Internals

This document explains the internal execution flow, pipeline adapters, concurrency model, execution modes, OpenTelemetry tracing, persistence schemas, and FastMCP server internals for `doc-eval-bench`.

---

## 1. End-to-End Execution Lifecycle

Every document evaluation follows a deterministic 5-stage pipeline defined in `src/doc_eval/pipelines/base.py` and orchestrated by `src/doc_eval/eval/runner.py`:

```text
PDF File (data/golden_pdfs/*.pdf or external path)
   │
   ▼  [1] Local PDF Parsing (Span: parse_pdf)
       ├─ pymupdf_mini   -> pymupdf.open() -> raw text stream
       ├─ docling_flash  -> Docling DocumentConverter (or pdfplumber-layout Markdown tables)
       ├─ native_vlm     -> pypdfium2 200-DPI PNG page bytes
       └─ open_vlm       -> pypdfium2 200-DPI PNG page bytes
   │
   ▼  [2] Structured Extraction (Span: llm_call)
       ├─ live mode:       Calls provider SDK (OpenAI / Google GenAI / Together / Groq)
       └─ offline-sim:     Calls simulator.simulate_model_response_sync() using real parsed context
   │
   ▼  [3] Schema Validation + 1-Retry Repair (Span: validate_schema)
       ├─ strip_json_fences() -> InvoiceExtraction.model_validate_json()
       └─ If invalid in live mode: 1 repair call passing Pydantic ValidationError back to model
   │
   ▼  [4] Deterministic Scoring & Math Invariants (eval/metrics.py)
       ├─ Schema validity (first-pass & post-retry)
       ├─ Critical exact match (7 fields, $0.01 numeric tolerance)
       ├─ Vendor similarity (rapidfuzz.fuzz.ratio)
       ├─ Order-invariant Line-Item F1 (Hungarian bipartite matching)
       └─ math_invariant_passed (<= $0.02 subtotal & grand_total reconciliation)
   │
   ▼  [5] Persistence & Consumption Layers
       ├─ SQLite (results/bench.db: runs + evaluations tables)
       ├─ JSONL (results/latest.jsonl)
       ├─ OpenTelemetry Spans (results/traces.jsonl)
       ├─ Static Web Payload (dashboard/public/results.json -> Next.js UI)
       ├─ GitHub Actions CI Gate (--fail-under-f1 / --fail-under-schema)
       └─ FastMCP IDE Server (bench-mcp)
```

---

## 2. The Four Interchangeable Parser Pipelines

All pipelines inherit from `BasePipeline` (`src/doc_eval/pipelines/base.py`) and register in `PIPELINE_REGISTRY` (`src/doc_eval/pipelines/__init__.py`):

| Pipeline ID | Class & File | Default Model | Local Parser Backend | Live Credential Env Var |
|---|---|---|---|---|
| `pymupdf_mini` | `PyMuPDFMiniPipeline` (`src/doc_eval/pipelines/pymupdf_mini.py`) | `gpt-4o-mini` | `pymupdf` (`page.get_text("text")`) | `OPENAI_API_KEY` |
| `docling_flash` | `DoclingFlashPipeline` (`src/doc_eval/pipelines/docling_flash.py`) | `gemini-2.5-flash` | `docling` (optional extra) or `pdfplumber-layout` Markdown tables | `GEMINI_API_KEY` or `GOOGLE_API_KEY` |
| `native_vlm` | `NativeVLMPipeline` (`src/doc_eval/pipelines/native_vlm.py`) | `gemini-2.5-pro` (overridable via `DOC_EVAL_NATIVE_VLM_MODEL`) | `pypdfium2-200dpi` PNG renderer | `GEMINI_API_KEY` / `GOOGLE_API_KEY` (or `OPENAI_API_KEY` if `gpt-*`) |
| `open_vlm` | `OpenVLMPipeline` (`src/doc_eval/pipelines/open_vlm.py`) | `Qwen/Qwen2.5-VL-72B-Instruct` (or `meta-llama/llama-4-scout-17b-16e-instruct` on Groq) | `pypdfium2-200dpi` PNG renderer | `TOGETHER_API_KEY` or `GROQ_API_KEY` |

### Optional IBM `docling` vs. `pdfplumber-layout` Fallback
Full IBM `docling` pulls large PyTorch model weights, so it is declared as an optional extra (`uv sync --extra docling`) in `pyproject.toml`. At runtime, `DoclingFlashPipeline._parse_document_sync()` attempts to import `docling.document_converter.DocumentConverter`. When `docling` is not installed, it falls back cleanly to `pdfplumber` (`extract_text(layout=True)` + `extract_tables()` formatted into Markdown tables) and records `parser_backend = "pdfplumber-layout"` in telemetry so every run explicitly documents which backend produced the extraction.

### Concurrency & Thread-Safety Design
`run_benchmark_sync()` in `src/doc_eval/eval/runner.py` uses `concurrent.futures.ThreadPoolExecutor(max_workers=concurrency)` rather than `asyncio.new_event_loop()` so benchmarks execute reliably even inside restricted Windows sandboxes where loopback `socketpair()` calls are blocked. Because native C/C++ PDF libraries (`pypdfium2` and `pymupdf`) are not thread-safe for concurrent document handles, `render_pdf_to_png_bytes()` (`_PDFIUM_LOCK`) and `_extract_pymupdf_text()` (`_PYMUPDF_LOCK`) serialize C-level PDF access via `threading.Lock()`.

---

## 3. Execution Modes (`auto`, `live`, `offline-sim`)

`resolve_execution_mode()` (`src/doc_eval/eval/runner.py`) enforces strict honesty between real API runs and simulated runs:

- **`--mode live`**: Verifies `has_live_credentials()` for every selected pipeline, executes 1 unlogged warmup call per pipeline (to prevent cold-start p95 latency skew), and invokes real provider SDKs (`openai.OpenAI` and `google.genai.Client`). Raises a `RuntimeError` immediately if any required key is missing.
- **`--mode auto`** (CLI default): Selects `live` if all selected pipelines have valid API keys in `.env` or `~/.env`; otherwise raises an explicit error telling you which keys are missing and how to pass `--mode offline-sim`. It never silently falls back to simulation.
- **`--mode offline-sim`**: Still executes the **real local PDF parsers** (`pymupdf`, `pdfplumber-layout`, `pypdfium2`) on every PDF, then invokes `simulate_model_response_sync()` (`src/doc_eval/pipelines/simulator.py`) to model realistic provider latencies, token estimates, and physical failure boundaries (e.g., `pymupdf_mini` collapsing when `extracted_context_chars < 25` on Tier 3 raster scans, column-interleaving on Tier 2 tables, and occasional silent tax misreads on Tier 3 scans). Every record, database row, JSONL line, and dashboard badge is stamped `"run_mode": "offline-sim"`.

---

## 4. Telemetry & Persistence Schemas

### OpenTelemetry Waterfall (`results/traces.jsonl`)
Configured in `src/doc_eval/telemetry.py` using `TracerProvider` and a thread-safe `JsonlSpanExporter` (honoring `DOC_EVAL_TRACES_PATH`). Each document run emits a root span `pipeline.<name>` with three child spans:
- `parse_pdf`: local PDF parsing duration
- `llm_call`: model inference duration (or simulated LLM latency)
- `validate_schema`: Pydantic v2 parsing and repair duration

Example trace record:
```json
{
  "trace_id": "4e1c9d...",
  "span_id": "a91b3f...",
  "parent_span_id": "10f8a2...",
  "name": "parse_pdf",
  "duration_ms": 62.418,
  "status": "UNSET",
  "attributes": {"doc_id": "tier2_tables_01", "pipeline": "docling_flash"}
}
```

### SQLite Database (`results/bench.db`)
Managed by `save_sqlite()` in `src/doc_eval/storage.py`:
- **`runs`**: `(run_id TEXT PRIMARY KEY, created_at TEXT, run_mode TEXT, subset TEXT, passes INTEGER, num_docs INTEGER)`
- **`evaluations`**: `(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT, pass_idx INTEGER, doc_id TEXT, tier INTEGER, pipeline_name TEXT, model_id TEXT, line_item_f1 REAL, critical_exact_match REAL, schema_valid_final INTEGER, math_invariant_passed INTEGER, latency_ms REAL, estimated_cost_usd REAL, record_json TEXT)`

### JSONL (`results/latest.jsonl`) & Static Web Export (`dashboard/public/results.json`)
- Each line in `results/latest.jsonl` stores the full evaluation object (`run_id`, `run_mode`, `pass_idx`, `doc_id`, `tier`, `tier_name`, `pipeline_name`, `model_id`, `extracted_context_chars`, `ground_truth`, `prediction`, `score`, `telemetry`, `field_diffs`).
- `build_web_payload()` aggregates `leaderboard`, `tier_matrix`, `pareto_points`, `post_mortem` findings, and deduplicated `evaluations` into `dashboard/public/results.json` for static Next.js rendering with zero runtime API keys.

---

## 5. FastMCP Tool Server (`src/doc_eval/mcp_server.py`)

Exposes `FastMCP("doc-eval-bench")` via the `bench-mcp` entrypoint with 3 tools for IDE agents:

1. `run_single_eval(pdf_path: str, pipeline: str = "docling_flash", mode: str = "auto") -> dict`
   Runs extraction on any PDF path. If a matching `data/ground_truth/<stem>.json` exists, automatically scores the prediction and returns `score` + `ground_truth_matched: true`.
2. `compare_pipelines(doc_id: str, results_path: str = "results/latest.jsonl") -> dict`
   Returns a side-by-side comparison of every benchmarked pipeline for `doc_id` sorted by `line_item_f1`, including missed header fields and line-item issue counts.
3. `get_worst_failures(limit: int = 5, pipeline: str | None = None, tier: int | None = None, results_path: str = "results/latest.jsonl") -> list[dict]`
   Returns the lowest-scoring documents with `math_diagnostics`, `header_mismatches`, and `line_item_issues`.
