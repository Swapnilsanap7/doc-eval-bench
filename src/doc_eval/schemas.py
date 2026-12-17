"""Strict Pydantic v2 extraction contract and deterministic math invariant checks."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from pydantic import BaseModel, Field, computed_field


MATH_TOLERANCE = Decimal("0.02")


class LineItem(BaseModel):
    """Single billed line item on an invoice or purchase order."""

    description: str = Field(..., min_length=1, description="Item or service description")
    quantity: Decimal = Field(..., ge=0, description="Billed quantity")
    unit_price: Decimal = Field(..., ge=0, description="Price per unit")
    line_total: Decimal = Field(..., ge=0, description="Total amount for this line item")


class InvoiceExtraction(BaseModel):
    """Canonical extraction contract shared across all parser pipelines."""

    vendor_name: str = Field(..., min_length=1, description="Issuing vendor legal or display name")
    invoice_number: str = Field(..., min_length=1, description="Invoice or PO identifier")
    invoice_date: date = Field(..., description="Normalized ISO-8601 date (YYYY-MM-DD)")
    currency: str = Field(..., pattern=r"^[A-Z]{3}$", description="3-letter ISO-4217 currency code")
    subtotal: Decimal = Field(..., description="Sum of line items before discount and tax")
    discount_amount: Decimal = Field(
        default=Decimal("0.00"),
        ge=0,
        description="Invoice-level discount deducted from subtotal",
    )
    tax_amount: Decimal = Field(
        default=Decimal("0.00"),
        ge=0,
        description="Total tax applied to invoice",
    )
    grand_total: Decimal = Field(..., description="Final payable total (subtotal - discount + tax)")
    line_items: List[LineItem] = Field(..., description="Extracted invoice line items")

    @computed_field
    @property
    def math_invariant_passed(self) -> bool:
        """Verify line items sum to subtotal and subtotal - discount + tax == grand_total."""
        items_sum = sum((item.line_total for item in self.line_items), Decimal("0.00"))
        subtotal_ok = abs(items_sum - self.subtotal) <= MATH_TOLERANCE
        expected_grand = self.subtotal - self.discount_amount + self.tax_amount
        total_ok = abs(expected_grand - self.grand_total) <= MATH_TOLERANCE
        return subtotal_ok and total_ok

    def math_diagnostics(self) -> Dict[str, Any]:
        """Return detailed reconciliation deltas for diffing and failure inspection."""
        items_sum = sum((item.line_total for item in self.line_items), Decimal("0.00"))
        subtotal_delta = self.subtotal - items_sum
        expected_grand = self.subtotal - self.discount_amount + self.tax_amount
        grand_total_delta = self.grand_total - expected_grand
        subtotal_ok = abs(subtotal_delta) <= MATH_TOLERANCE
        total_ok = abs(grand_total_delta) <= MATH_TOLERANCE
        return {
            "items_sum": str(items_sum.quantize(Decimal("0.01"))),
            "subtotal": str(self.subtotal.quantize(Decimal("0.01"))),
            "discount_amount": str(self.discount_amount.quantize(Decimal("0.01"))),
            "tax_amount": str(self.tax_amount.quantize(Decimal("0.01"))),
            "grand_total": str(self.grand_total.quantize(Decimal("0.01"))),
            "expected_grand_total": str(expected_grand.quantize(Decimal("0.01"))),
            "subtotal_delta": str(subtotal_delta.quantize(Decimal("0.01"))),
            "grand_total_delta": str(grand_total_delta.quantize(Decimal("0.01"))),
            "subtotal_ok": subtotal_ok,
            "total_ok": total_ok,
            "math_invariant_passed": subtotal_ok and total_ok,
        }
