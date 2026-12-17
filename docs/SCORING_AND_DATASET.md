# Scoring Methodology and Golden Dataset

This document specifies the Pydantic v2 extraction contract, deterministic evaluation metrics, pricing model, and the 40-PDF stratified dataset.

---

## 1. Strict Extraction Schema (`src/doc_eval/schemas.py`)

Every pipeline must emit JSON conforming to `InvoiceExtraction`:

| Field | Type & Constraint | Description |
|---|---|---|
| `vendor_name` | `str` (`min_length=1`) | Issuing vendor display or legal name |
| `invoice_number` | `str` (`min_length=1`) | Invoice or purchase order identifier |
| `invoice_date` | `date` (`YYYY-MM-DD`) | Normalized ISO-8601 issue date |
| `currency` | `str` (`^[A-Z]{3}$`) | 3-letter ISO-4217 code (`USD`, `EUR`, `GBP`, `JPY`, etc.) |
| `subtotal` | `Decimal` | Sum of line-item totals before discount and tax |
| `discount_amount` | `Decimal` (`>= 0`, default `0.00`) | Invoice-level discount deducted from subtotal |
| `tax_amount` | `Decimal` (`>= 0`, default `0.00`) | Invoice tax / VAT amount |
| `grand_total` | `Decimal` | Final payable total |
| `line_items` | `List[LineItem]` | Line items (`description`, `quantity`, `unit_price`, `line_total`) |

### Deterministic Math Invariants
`InvoiceExtraction.math_invariant_passed` is a `@computed_field` acting as an unsupervised hallucination detector (`MATH_TOLERANCE = Decimal("0.02")`):

$$\text{subtotal\_ok} = \left|\sum_{i} \text{line\_total}_i - \text{subtotal}\right| \le 0.02$$

$$\text{total\_ok} = \left|(\text{subtotal} - \text{discount\_amount} + \text{tax\_amount}) - \text{grand\_total}\right| \le 0.02$$

$$\text{math\_invariant\_passed} = \text{subtotal\_ok} \land \text{total\_ok}$$

`math_diagnostics()` exposes `items_sum`, `expected_grand_total`, `subtotal_delta`, and `grand_total_delta` for CLI diffing and the dashboard Math Reconciliation Strip.

---

## 2. Deterministic Scoring Metrics (`src/doc_eval/eval/metrics.py`)

1. **Schema Validity (`schema_valid_first_pass` & `schema_valid_final`)**
   - Tracks whether raw model output parses cleanly into `InvoiceExtraction` on the first attempt, and whether a single automated repair pass in `live` mode recovers malformed outputs.
   - If `prediction is None`, all accuracy metrics score `0.0`.

2. **Critical Field Exact Match (`critical_exact_match_rate`)**
   - Evaluates 7 fields: `invoice_number` (case/whitespace normalized), `invoice_date` (exact `date`), `currency` (uppercase ISO code), and numeric fields `subtotal`, `discount_amount`, `tax_amount`, `grand_total` within `NUMERIC_TOLERANCE = Decimal("0.01")`.

3. **Vendor String Similarity (`vendor_similarity`)**
   - Normalized Levenshtein ratio via `rapidfuzz.fuzz.ratio(norm(gt.vendor_name), norm(pred.vendor_name)) / 100.0`. Header diff marks a match when `vendor_similarity >= 0.92`.

4. **Order-Invariant Line-Item F1 (`line_item_f1`)**
   - Naive positional list indexing assigns `0%` to every subsequent row whenever a single item is omitted or reordered.
   - Instead, `score_extraction()` constructs an $N_{\text{gt}} \times N_{\text{pred}}$ pairwise similarity matrix where each pair $(i, j)$ is scored as:
     $$\text{sim}(i, j) = 0.40 \cdot \frac{\text{token\_sort\_ratio}(\text{desc}_i, \text{desc}_j)}{100} + 0.15 \cdot \mathbb{I}(\text{qty}) + 0.15 \cdot \mathbb{I}(\text{unit\_price}) + 0.30 \cdot \mathbb{I}(\text{line\_total})$$
     (with `0.01` numeric tolerance).
   - `scipy.optimize.linear_sum_assignment(-sim_matrix)` finds the optimal 1-to-1 bipartite alignment.
   - Aligned pairs with $\text{sim}(i, j) \ge 0.65$ (`MATCH_SIM_THRESHOLD`) contribute to true positives (`tp += sim_ij`), yielding:
     $$\text{Precision} = \min\left(1, \frac{\text{tp}}{N_{\text{pred}}}\right), \quad \text{Recall} = \min\left(1, \frac{\text{tp}}{N_{\text{gt}}}\right), \quad \text{F1} = \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$$

5. **Latency & Unit Economics (`src/doc_eval/eval/pricing.py`)**
   - `p50_latency_ms` and `p95_latency_ms` are computed via `numpy.percentile` across all logged passes (after an unlogged warmup call in `live` mode).
   - `PRICING_TABLE_VERSION = "2026-12"` maps per-1M input/output token rates (USD) and estimates vision tile tokens via `estimate_image_tokens()`, scaling batch spend to `cost_per_1k_docs_usd`.

---

## 3. Golden Dataset Design (`scripts/generate_golden_dataset.py`)

The dataset contains **40 stratified PDFs** (`10` per tier) in `data/golden_pdfs/`, **40 verified JSON ground truths** in `data/ground_truth/`, and `data/manifest.json` (generated deterministically with `random.Random(20261211)`). Twelve documents (`idx <= 3` in each tier) are tagged `is_canary: true` for fast CI gating.

| Tier | Slug Pattern | Count | Characteristics | What It Tests |
|---|---|---:|---|---|
| **Tier 1** | `tier1_clean_01`..`10` | 10 | Native single-column digital PDFs (`reportlab`), USD, 3–5 line items | Accuracy ceiling; fast text extractors should match VLMs at lowest cost |
| **Tier 2** | `tier2_tables_01`..`10` | 10 | Side-by-side remittance summary box overlapping table Y-range, grouped `SECTION A/B` headers, 6–9 items, multi-page splits on `06`–`10` | Exposes naive text-stream scrambling (`pymupdf`) vs. table-aware parsing (`docling` / `pdfplumber`) |
| **Tier 3** | `tier3_scan_01`..`10` | 10 | Rasterized at 115–145 DPI via `pypdfium2`, rotated `-8.5°` to `+9.5°`, coffee stains or `SCANNED / RECEIVED` stamps, Gaussian blur/noise, JPEG quality 48–65, saved as image-only PDFs (`0` embedded text chars) | Breaks pure text extractors completely; tests OCR and native multimodal VLMs |
| **Tier 4** | `tier4_edge_01`..`10` | 10 | Currencies (`EUR`, `GBP`, `CAD`, `CHF`, `AUD`, `SGD`, `JPY`), invoice-level `discount_amount`, tax-exempt (`0%`) invoices, non-US dates (`DD.MM.YYYY`, `DD/MM/YYYY`, `DD Mon YYYY`), tilted blue handwritten margin notes | Schema normalization (ISO dates/currencies), discount math invariants, distraction resistance |

### Adding Your Own PDFs & Ground Truths
1. Place new PDFs in `data/golden_pdfs/<doc_id>.pdf`.
2. Create matching JSON files in `data/ground_truth/<doc_id>.json` conforming to `InvoiceExtraction`.
3. Add entries to `data/manifest.json` (`doc_id`, `tier`, `tier_name`, `pdf_path`, `gt_path`, `is_canary`, `challenge_notes`).
4. Run `uv run bench validate-dataset` to verify schema compliance and 100% `math_invariant_passed`.
