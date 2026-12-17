"""Unit tests for Pydantic v2 InvoiceExtraction schema and deterministic math invariants."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from doc_eval.schemas import InvoiceExtraction, LineItem


def _sample_payload(**overrides):
    base = {
        "vendor_name": "Northstar Cloud Systems Inc.",
        "invoice_number": "INV-2026-001",
        "invoice_date": "2026-05-14",
        "currency": "USD",
        "subtotal": "250.00",
        "discount_amount": "0.00",
        "tax_amount": "20.00",
        "grand_total": "270.00",
        "line_items": [
            {
                "description": "Compute Node Hours",
                "quantity": "2",
                "unit_price": "100.00",
                "line_total": "200.00",
            },
            {
                "description": "Object Storage Tier",
                "quantity": "1",
                "unit_price": "50.00",
                "line_total": "50.00",
            },
        ],
    }
    base.update(overrides)
    return base


def test_valid_invoice_passes_math_invariant():
    inv = InvoiceExtraction.model_validate(_sample_payload())
    assert inv.invoice_date == date(2026, 5, 14)
    assert inv.math_invariant_passed is True


def test_math_invariant_allows_two_cent_rounding_tolerance():
    inv = InvoiceExtraction.model_validate(_sample_payload(grand_total="270.02"))
    assert inv.math_invariant_passed is True


def test_math_invariant_catches_silent_tax_hallucination():
    inv = InvoiceExtraction.model_validate(_sample_payload(tax_amount="0.00", grand_total="270.00"))
    assert inv.math_invariant_passed is False
    diag = inv.math_diagnostics()
    assert diag["subtotal_ok"] is True
    assert diag["total_ok"] is False
    assert Decimal(diag["grand_total_delta"]) == Decimal("20.00")


def test_math_invariant_catches_line_item_sum_mismatch():
    inv = InvoiceExtraction.model_validate(_sample_payload(subtotal="300.00", grand_total="320.00"))
    assert inv.math_invariant_passed is False
    assert inv.math_diagnostics()["subtotal_ok"] is False


def test_discount_reconciliation_passes():
    inv = InvoiceExtraction.model_validate(
        _sample_payload(discount_amount="25.00", tax_amount="18.00", grand_total="243.00")
    )
    assert inv.math_invariant_passed is True


def test_invalid_currency_and_bad_date_fail_validation():
    with pytest.raises(ValidationError):
        InvoiceExtraction.model_validate(_sample_payload(currency="usd"))
    with pytest.raises(ValidationError):
        InvoiceExtraction.model_validate(_sample_payload(invoice_date="14/05/2026"))
    with pytest.raises(ValidationError):
        LineItem(description="", quantity=Decimal("1"), unit_price=Decimal("10"), line_total=Decimal("10"))
