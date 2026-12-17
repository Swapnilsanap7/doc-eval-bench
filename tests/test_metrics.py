"""Unit tests for deterministic scoring: Hungarian Line-Item F1, rapidfuzz, and tolerances."""

from __future__ import annotations

import pytest

from doc_eval.eval.metrics import score_extraction
from doc_eval.pipelines.base import ExtractionResult, Telemetry
from doc_eval.schemas import InvoiceExtraction


def _make_invoice(items, vendor="Acme Cloud Systems Inc.", total="500.00"):
    return InvoiceExtraction.model_validate(
        {
            "vendor_name": vendor,
            "invoice_number": "INV-100",
            "invoice_date": "2026-04-01",
            "currency": "USD",
            "subtotal": "500.00",
            "discount_amount": "0.00",
            "tax_amount": "0.00",
            "grand_total": total,
            "line_items": items,
        }
    )


def _wrap_result(pred: InvoiceExtraction | None, first_pass: bool = True) -> ExtractionResult:
    return ExtractionResult(
        doc_id="test_doc",
        prediction=pred,
        raw_response="{}",
        extracted_context_chars=500,
        telemetry=Telemetry(
            pipeline_name="test_pipe",
            model_id="test-model",
            parser_backend="test",
            latency_ms=100.0,
            parse_latency_ms=10.0,
            llm_latency_ms=85.0,
            validate_latency_ms=5.0,
            input_tokens=200,
            output_tokens=100,
            retry_count=0,
            first_pass_valid=first_pass,
            valid_after_retry=pred is not None,
            estimated_cost_usd=0.0001,
            run_mode="offline-sim",
            trace_id="0" * 32,
        ),
    )


def test_hungarian_line_item_f1_is_order_invariant():
    items = [
        {"description": "Kubernetes Nodes", "quantity": "2", "unit_price": "100.00", "line_total": "200.00"},
        {"description": "Object Storage", "quantity": "1", "unit_price": "100.00", "line_total": "100.00"},
        {"description": "Audit Support", "quantity": "4", "unit_price": "50.00", "line_total": "200.00"},
    ]
    gt = _make_invoice(items)
    pred = _make_invoice(list(reversed(items)), vendor="Acme Cloud Systems Inc", total="500.01")
    score = score_extraction(gt, _wrap_result(pred))

    assert score.line_item_f1 == 1.0
    assert score.line_item_precision == 1.0
    assert score.line_item_recall == 1.0
    assert score.critical_exact_match_rate == 1.0
    assert score.vendor_similarity > 0.95


def test_partial_row_omission_avoids_cascading_zero_penalty():
    items = [
        {"description": f"Service Item {i}", "quantity": "1", "unit_price": "100.00", "line_total": "100.00"}
        for i in range(1, 6)
    ]
    gt = _make_invoice(items)
    # Omit row 1 (index 0): naive index comparison would score 0/5 = 0.0, Hungarian scores 4/5 recall -> ~0.8889 F1
    pred = _make_invoice(items[1:])
    score = score_extraction(gt, _wrap_result(pred))

    assert score.line_item_precision == 1.0
    assert score.line_item_recall == 0.8
    assert score.line_item_f1 == pytest.approx(0.8889, abs=0.001)


def test_invalid_schema_returns_zero_scores():
    items = [
        {"description": "Compute", "quantity": "1", "unit_price": "500.00", "line_total": "500.00"}
    ]
    gt = _make_invoice(items)
    score = score_extraction(gt, _wrap_result(None, first_pass=False))

    assert score.schema_valid_final is False
    assert score.line_item_f1 == 0.0
    assert score.math_invariant_passed is False
