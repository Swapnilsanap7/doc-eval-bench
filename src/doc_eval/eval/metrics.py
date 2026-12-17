"""Deterministic evaluation metrics: exact match, rapidfuzz, and Hungarian Line-Item F1."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any, Dict, List, Optional

import numpy as np
from rapidfuzz import fuzz
from scipy.optimize import linear_sum_assignment

from doc_eval.pipelines.base import ExtractionResult
from doc_eval.schemas import InvoiceExtraction, LineItem

NUMERIC_TOLERANCE = Decimal("0.01")
MATCH_SIM_THRESHOLD = 0.65


@dataclass
class DocumentScore:
    schema_valid_first_pass: bool
    schema_valid_after_retry: bool
    schema_valid_final: bool
    critical_field_scores: Dict[str, bool]
    critical_exact_match_rate: float
    vendor_similarity: float
    line_item_precision: float
    line_item_recall: float
    line_item_f1: float
    math_invariant_passed: bool
    field_diffs: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _norm_str(value: str) -> str:
    return " ".join(value.strip().lower().split())


def _decimal_equal(a: Decimal, b: Decimal, tol: Decimal = NUMERIC_TOLERANCE) -> bool:
    return abs(a - b) <= tol


def _line_item_similarity(gt: LineItem, pred: LineItem) -> float:
    desc_sim = fuzz.token_sort_ratio(_norm_str(gt.description), _norm_str(pred.description)) / 100.0
    qty_ok = 1.0 if _decimal_equal(gt.quantity, pred.quantity) else 0.0
    unit_ok = 1.0 if _decimal_equal(gt.unit_price, pred.unit_price) else 0.0
    total_ok = 1.0 if _decimal_equal(gt.line_total, pred.line_total) else 0.0
    return round(0.40 * desc_sim + 0.15 * qty_ok + 0.15 * unit_ok + 0.30 * total_ok, 6)


def _item_to_dict(item: LineItem) -> Dict[str, str]:
    return {
        "description": item.description,
        "quantity": str(item.quantity),
        "unit_price": str(item.unit_price),
        "line_total": str(item.line_total),
    }


def score_extraction(gt: InvoiceExtraction, result: ExtractionResult) -> DocumentScore:
    """Deterministically score an ExtractionResult against validated ground truth."""
    tel = result.telemetry
    pred = result.prediction

    if pred is None:
        empty_critical = {
            "invoice_number": False,
            "invoice_date": False,
            "currency": False,
            "subtotal": False,
            "discount_amount": False,
            "tax_amount": False,
            "grand_total": False,
        }
        return DocumentScore(
            schema_valid_first_pass=tel.first_pass_valid,
            schema_valid_after_retry=tel.valid_after_retry,
            schema_valid_final=False,
            critical_field_scores=empty_critical,
            critical_exact_match_rate=0.0,
            vendor_similarity=0.0,
            line_item_precision=0.0,
            line_item_recall=0.0,
            line_item_f1=0.0,
            math_invariant_passed=False,
            field_diffs={
                "header": {
                    field: {"ground_truth": str(getattr(gt, field)), "predicted": None, "match": False}
                    for field in ["vendor_name", *empty_critical.keys()]
                },
                "math_diagnostics": {"math_invariant_passed": False, "error": tel.error or "Invalid schema"},
                "line_items": [
                    {"gt_item": _item_to_dict(item), "pred_item": None, "match_score": 0.0, "status": "missing"}
                    for item in gt.line_items
                ],
            },
        )

    critical_scores = {
        "invoice_number": _norm_str(gt.invoice_number) == _norm_str(pred.invoice_number),
        "invoice_date": gt.invoice_date == pred.invoice_date,
        "currency": gt.currency.strip().upper() == pred.currency.strip().upper(),
        "subtotal": _decimal_equal(gt.subtotal, pred.subtotal),
        "discount_amount": _decimal_equal(gt.discount_amount, pred.discount_amount),
        "tax_amount": _decimal_equal(gt.tax_amount, pred.tax_amount),
        "grand_total": _decimal_equal(gt.grand_total, pred.grand_total),
    }
    critical_rate = round(sum(1 for ok in critical_scores.values() if ok) / len(critical_scores), 4)
    vendor_sim = round(fuzz.ratio(_norm_str(gt.vendor_name), _norm_str(pred.vendor_name)) / 100.0, 4)

    # Order-invariant Line-Item F1 via Hungarian bipartite matching
    gt_items = gt.line_items
    pred_items = pred.line_items
    n_gt, n_pred = len(gt_items), len(pred_items)
    aligned_items: List[Dict[str, Any]] = []

    if n_gt == 0 and n_pred == 0:
        precision, recall, f1 = 1.0, 1.0, 1.0
    elif n_gt == 0 or n_pred == 0:
        precision, recall, f1 = 0.0, 0.0, 0.0
        for item in gt_items:
            aligned_items.append({"gt_item": _item_to_dict(item), "pred_item": None, "match_score": 0.0, "status": "missing"})
        for item in pred_items:
            aligned_items.append({"gt_item": None, "pred_item": _item_to_dict(item), "match_score": 0.0, "status": "extra"})
    else:
        sim_matrix = np.zeros((n_gt, n_pred), dtype=np.float64)
        for i, gi in enumerate(gt_items):
            for j, pj in enumerate(pred_items):
                sim_matrix[i, j] = _line_item_similarity(gi, pj)

        row_ind, col_ind = linear_sum_assignment(-sim_matrix)
        matched_gt = set()
        matched_pred = set()
        tp = 0.0

        for i, j in zip(row_ind.tolist(), col_ind.tolist()):
            score_ij = float(sim_matrix[i, j])
            if score_ij >= MATCH_SIM_THRESHOLD:
                tp += score_ij
                matched_gt.add(i)
                matched_pred.add(j)
                status = "matched" if score_ij >= 0.98 else "partial"
                aligned_items.append(
                    {
                        "gt_item": _item_to_dict(gt_items[i]),
                        "pred_item": _item_to_dict(pred_items[j]),
                        "match_score": round(score_ij, 4),
                        "status": status,
                    }
                )

        for i in range(n_gt):
            if i not in matched_gt:
                aligned_items.append(
                    {"gt_item": _item_to_dict(gt_items[i]), "pred_item": None, "match_score": 0.0, "status": "missing"}
                )
        for j in range(n_pred):
            if j not in matched_pred:
                aligned_items.append(
                    {"gt_item": None, "pred_item": _item_to_dict(pred_items[j]), "match_score": 0.0, "status": "extra"}
                )

        precision = round(min(1.0, tp / n_pred), 4)
        recall = round(min(1.0, tp / n_gt), 4)
        f1 = round((2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0, 4)

    header_diffs: Dict[str, Any] = {
        "vendor_name": {
            "ground_truth": gt.vendor_name,
            "predicted": pred.vendor_name,
            "match": vendor_sim >= 0.92,
            "similarity": vendor_sim,
        }
    }
    for field, matched in critical_scores.items():
        header_diffs[field] = {
            "ground_truth": str(getattr(gt, field)),
            "predicted": str(getattr(pred, field)),
            "match": matched,
        }

    return DocumentScore(
        schema_valid_first_pass=tel.first_pass_valid,
        schema_valid_after_retry=tel.valid_after_retry,
        schema_valid_final=True,
        critical_field_scores=critical_scores,
        critical_exact_match_rate=critical_rate,
        vendor_similarity=vendor_sim,
        line_item_precision=precision,
        line_item_recall=recall,
        line_item_f1=f1,
        math_invariant_passed=pred.math_invariant_passed,
        field_diffs={
            "header": header_diffs,
            "math_diagnostics": pred.math_diagnostics(),
            "line_items": aligned_items,
        },
    )
