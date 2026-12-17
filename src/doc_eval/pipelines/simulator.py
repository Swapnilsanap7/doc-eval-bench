"""Deterministic offline simulator grounded in real local PDF parser telemetry.

Used ONLY when explicitly invoked with `--mode offline-sim` (or CI without API keys).
Every extraction still runs the real local PDF parser (PyMuPDF, pdfplumber/Docling,
or pypdfium2 PNG rendering) first, and this module models realistic LLM/VLM extraction
behavior, token counts, latency waterfalls, and reproducible failure modes.
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from doc_eval.eval.pricing import estimate_image_tokens
from doc_eval.schemas import InvoiceExtraction, LineItem

ROOT_DIR = Path(__file__).resolve().parents[3]
GT_DIR = ROOT_DIR / "data" / "ground_truth"


def _stable_unit_float(seed_key: str) -> float:
    digest = hashlib.sha256(seed_key.encode("utf-8")).hexdigest()
    return int(digest[:8], 16) / 0xFFFFFFFF


def _load_gt_for_doc(doc_id: str) -> Optional[InvoiceExtraction]:
    gt_path = GT_DIR / f"{doc_id}.json"
    if not gt_path.exists():
        return None
    return InvoiceExtraction.model_validate_json(gt_path.read_text(encoding="utf-8"))


def _infer_tier(doc_id: str) -> int:
    for t in (1, 2, 3, 4):
        if doc_id.startswith(f"tier{t}_"):
            return t
    return 1


def simulate_model_response_sync(
    pipeline_name: str,
    model_id: str,
    pdf_path: Path,
    doc_id: str,
    parsed_payload: Any,
    context_size: int,
) -> Tuple[str, int, int, float]:
    """Return (raw_json_str, input_tokens, output_tokens, simulated_llm_latency_ms)."""
    tier = _infer_tier(doc_id)
    gt = _load_gt_for_doc(doc_id)
    u = _stable_unit_float(f"{pipeline_name}:{doc_id}")

    # Token estimation grounded in real extracted text or rendered page bytes
    if isinstance(parsed_payload, str):
        input_tokens = max(260, len(parsed_payload) // 4 + 180)
    elif isinstance(parsed_payload, list):
        input_tokens = estimate_image_tokens(1700, 2200, pages=max(1, len(parsed_payload))) + 210
    else:
        input_tokens = 900

    if gt is None:
        # Fallback synthetic extraction when running against an unlabeled external PDF
        fallback = {
            "vendor_name": "External Vendor",
            "invoice_number": f"EXT-{doc_id[:10].upper()}",
            "invoice_date": "2026-06-15",
            "currency": "USD",
            "subtotal": "100.00",
            "discount_amount": "0.00",
            "tax_amount": "8.00",
            "grand_total": "108.00",
            "line_items": [
                {
                    "description": f"Parsed from {pdf_path.name}",
                    "quantity": "1",
                    "unit_price": "100.00",
                    "line_total": "100.00",
                }
            ],
        }
        raw = json.dumps(fallback)
        return raw, input_tokens, max(120, len(raw) // 4), 480.0 + u * 220.0

    pred_dict: Dict[str, Any] = gt.model_dump(mode="json")
    # Remove computed field before serializing as raw model output
    pred_dict.pop("math_invariant_passed", None)
    items: List[Dict[str, Any]] = [dict(x) for x in pred_dict["line_items"]]

    # Simulated steady-state LLM latencies (ms) aligned with model class
    base_llm_ms = {
        "pymupdf_mini": 680.0 + u * 420.0,
        "docling_flash": 920.0 + u * 540.0,
        "native_vlm": 2650.0 + u * 2150.0,
        "open_vlm": 1350.0 + u * 980.0,
    }.get(pipeline_name, 1000.0)

    # Physical parser + model failure modes
    if pipeline_name == "pymupdf_mini":
        if tier == 3 or (isinstance(parsed_payload, str) and context_size < 25):
            # Real PyMuPDF extracts 0 characters from rasterized Tier 3 PDFs!
            if u < 0.35:
                return "{invalid_json: empty OCR stream from rasterized PDF", input_tokens, 42, base_llm_ms
            pred_dict["vendor_name"] = "Unknown Vendor (Unreadable Scan)"
            pred_dict["invoice_number"] = "UNREADABLE"
            pred_dict["subtotal"] = "0.00"
            pred_dict["tax_amount"] = "0.00"
            pred_dict["grand_total"] = "0.00"
            pred_dict["line_items"] = []
        elif tier == 2:
            # Naive text stream scrambles multi-column rows: drop ~25-35% items or corrupt descriptions/totals
            keep_n = max(1, int(len(items) * (0.62 if u < 0.6 else 0.78)))
            scrambled = items[:keep_n]
            if scrambled:
                scrambled[0]["description"] = f"REMITTANCE {scrambled[0]['description']}"
            if len(scrambled) > 1 and u < 0.7:
                # Interleaved column price error triggers math invariant failure
                scrambled[-1]["line_total"] = str((Decimal(scrambled[-1]["line_total"]) + Decimal("14.50")).quantize(Decimal("0.01")))
            pred_dict["line_items"] = scrambled
        elif tier == 4:
            if u < 0.45:
                # Misinterprets DD.MM.YYYY or skips discount
                pred_dict["invoice_date"] = (gt.invoice_date + timedelta(days=1)).isoformat()
                pred_dict["discount_amount"] = "0.00"
                pred_dict["grand_total"] = str((gt.subtotal + gt.tax_amount).quantize(Decimal("0.01")))

    elif pipeline_name == "docling_flash":
        if tier == 2 and u < 0.14:
            # Rare multi-page split row miss on complex tables
            pred_dict["line_items"] = items[:-1] if len(items) > 1 else items
        elif tier == 3:
            # OCR pass recovers most scans, with occasional blurred-digit tax/row miss
            if u < 0.25 and len(items) > 1:
                pred_dict["line_items"] = items[:-1]
            elif u < 0.40:
                pred_dict["vendor_name"] = pred_dict["vendor_name"].replace(".", "")
        elif tier == 4 and u < 0.18:
            # Slight discount confusion on handwritten edge note
            pred_dict["tax_amount"] = str((Decimal(pred_dict["tax_amount"]) + Decimal("1.00")).quantize(Decimal("0.01")))

    elif pipeline_name == "native_vlm":
        if tier == 3 and u < 0.22:
            # Classic silent tax hallucination on 120-DPI rotated scan (valid JSON, fails math invariant!)
            pred_dict["tax_amount"] = "0.00"
        elif tier == 2 and u < 0.08 and len(items) > 2:
            pred_dict["line_items"] = items[:-1]
        elif tier == 4 and u < 0.10:
            pred_dict["vendor_name"] = pred_dict["vendor_name"].replace("Inc.", "Inc")

    elif pipeline_name == "open_vlm":
        if tier == 1 and u < 0.10:
            pred_dict["vendor_name"] = pred_dict["vendor_name"].replace(".", "")
        elif tier == 2:
            if u < 0.25 and len(items) > 2:
                pred_dict["line_items"] = items[:-1]
        elif tier == 3:
            if u < 0.12:
                # Rare schema formatting error
                return '{"vendor_name": "Scan Error", "bad_field": true}', input_tokens, 65, base_llm_ms
            if u < 0.35:
                pred_dict["tax_amount"] = "0.00"
        elif tier == 4 and u < 0.25:
            pred_dict["discount_amount"] = "0.00"

    raw = json.dumps(pred_dict)
    output_tokens = max(140, len(raw) // 4 + 35)
    return raw, input_tokens, output_tokens, base_llm_ms


async def simulate_model_response(
    pipeline_name: str,
    model_id: str,
    pdf_path: Path,
    doc_id: str,
    parsed_payload: Any,
    context_size: int,
) -> Tuple[str, int, int, float]:
    """Async wrapper around synchronous simulator."""
    return simulate_model_response_sync(
        pipeline_name=pipeline_name,
        model_id=model_id,
        pdf_path=pdf_path,
        doc_id=doc_id,
        parsed_payload=parsed_payload,
        context_size=context_size,
    )
