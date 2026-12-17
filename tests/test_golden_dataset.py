"""Validation tests for the 40-PDF stratified Golden Dataset and Ground Truth JSONs."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf

from doc_eval.schemas import InvoiceExtraction

ROOT_DIR = Path(__file__).resolve().parents[1]


def test_manifest_stratification_and_canary_counts():
    manifest = json.loads((ROOT_DIR / "data" / "manifest.json").read_text(encoding="utf-8"))
    docs = manifest["documents"]
    assert len(docs) == 40

    for tier in (1, 2, 3, 4):
        tier_docs = [d for d in docs if d["tier"] == tier]
        assert len(tier_docs) == 10
        assert sum(1 for d in tier_docs if d["is_canary"]) == 3


def test_all_ground_truths_valid_and_tier3_raster_only():
    manifest = json.loads((ROOT_DIR / "data" / "manifest.json").read_text(encoding="utf-8"))
    for doc_meta in manifest["documents"]:
        pdf_path = ROOT_DIR / doc_meta["pdf_path"]
        gt_path = ROOT_DIR / doc_meta["gt_path"]
        assert pdf_path.exists(), f"Missing PDF: {pdf_path}"
        assert gt_path.exists(), f"Missing GT: {gt_path}"

        gt = InvoiceExtraction.model_validate_json(gt_path.read_text(encoding="utf-8"))
        assert gt.math_invariant_passed is True
        assert len(gt.line_items) >= 3

        pdf = pymupdf.open(str(pdf_path))
        text = "".join(page.get_text("text") for page in pdf).strip()
        pdf.close()

        if doc_meta["tier"] == 3:
            assert len(text) == 0, f"Tier 3 scan {doc_meta['doc_id']} must have zero embedded text"
        else:
            assert len(text) > 100, f"Tier {doc_meta['tier']} PDF {doc_meta['doc_id']} should contain digital text"
