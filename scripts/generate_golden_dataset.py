"""Deterministic generator for the 40-PDF Golden Dataset across 4 difficulty tiers.

Generates:
  - 40 stratified PDFs under data/golden_pdfs/ (10 per tier)
  - 40 validated Pydantic ground-truth JSONs under data/ground_truth/
  - data/manifest.json with tier metadata and 12 canary documents (3 per tier)
"""

from __future__ import annotations

import io
import json
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

from doc_eval.schemas import InvoiceExtraction, LineItem

ROOT_DIR = Path(__file__).resolve().parents[1]
PDF_DIR = ROOT_DIR / "data" / "golden_pdfs"
GT_DIR = ROOT_DIR / "data" / "ground_truth"
MANIFEST_PATH = ROOT_DIR / "data" / "manifest.json"

VENDORS = [
    ("Northstar Cloud Systems Inc.", "440 Market St, San Francisco, CA"),
    ("Vanguard Logistics & Freight Ltd.", "88 Harbor Blvd, Seattle, WA"),
    ("Helios Precision Manufacturing", "1290 Industrial Pkwy, Austin, TX"),
    ("Kestrel Security Advisory LLC", "215 Congress Ave, Boston, MA"),
    ("Meridian Data Infrastructure Corp.", "700 Brickell Ave, Miami, FL"),
    ("Solstice Industrial Supply Co.", "55 Riverfront Way, Chicago, IL"),
    ("Alpenwerk Analytics GmbH", "Bahnhofstrasse 42, Zurich"),
    ("Thames Valley BioLabs Ltd.", "19 Bishopsgate, London"),
    ("Pacific Rim Semiconductors", "301 Orchard Rd, Singapore"),
    ("Boreal Robotics & Sensors Inc.", "1020 Rue Sainte-Catherine, Montreal"),
]

CATALOG_ITEMS = [
    ("Managed Kubernetes Cluster Nodes", "hrs"),
    ("GPU Inference Compute Allocation", "hrs"),
    ("Enterprise SAML SSO Integration", "lot"),
    ("Annual Security & SOC2 Audit Support", "svc"),
    ("High-Throughput Object Storage Tier", "TB"),
    ("Automated ETL Pipeline Maintenance", "hrs"),
    ("Optical Inspection Camera Module", "pcs"),
    ("Thermal Sensor Calibration Kit", "pcs"),
    ("Cross-Region Replication Bandwidth", "GB"),
    ("Dedicated Technical Account Manager", "mos"),
    ("Precision CNC Aluminum Enclosure", "pcs"),
    ("Custom Firmware Validation Suite", "lot"),
    ("Freight Pallet Handling & Customs", "lot"),
    ("On-Site Hardware Commissioning", "hrs"),
]

TIER_META = {
    1: ("Clean digital", "Native computer-generated single-column PDFs with standard fonts"),
    2: ("Complex tables", "Multi-column interleaved blocks, grouped sub-headers, and multi-page splits"),
    3: ("Degraded scans", "110-145 DPI rasterized image-only scans with rotation, shadows, stamps, and JPEG noise"),
    4: ("Edge cases", "Mixed currencies, invoice discounts, tax-exempt items, non-US dates, handwritten notes"),
}

CURRENCY_SYMBOLS = {
    "USD": "$",
    "EUR": "EUR ",
    "GBP": "GBP ",
    "CAD": "CAD ",
    "CHF": "CHF ",
    "AUD": "AUD ",
    "SGD": "SGD ",
    "JPY": "JPY ",
}


def _money(val: Decimal, currency: str = "USD") -> str:
    sym = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    if currency == "JPY":
        return f"{sym}{val.quantize(Decimal('1')):,}"
    return f"{sym}{val.quantize(Decimal('0.01')):,.2f}"


def _build_invoice_data(
    rng: random.Random,
    tier: int,
    idx: int,
) -> Tuple[InvoiceExtraction, Dict[str, Any]]:
    vendor_name, vendor_addr = VENDORS[(tier * 3 + idx) % len(VENDORS)]
    inv_num = f"INV-2026-T{tier}{idx:02d}-{rng.randint(100, 999)}"
    base_date = date(2026, 1, 10) + timedelta(days=rng.randint(0, 300))

    currency = "USD"
    if tier == 4:
        currency = ["EUR", "GBP", "CAD", "CHF", "AUD", "SGD", "JPY", "EUR", "GBP", "CAD"][idx - 1]

    num_items = rng.randint(3, 5) if tier != 2 else rng.randint(6, 9)
    chosen = rng.sample(CATALOG_ITEMS, k=num_items)
    line_items: List[LineItem] = []

    for desc, _unit in chosen:
        if currency == "JPY":
            qty = Decimal(str(rng.randint(1, 12)))
            unit_price = Decimal(str(rng.randint(8000, 45000)))
            line_total = (qty * unit_price).quantize(Decimal("1.00"))
        else:
            qty = Decimal(str(rng.choice([1, 2, 3, 4, 5, 8, 10, 12])))
            cents = rng.choice([0, 25, 50, 75, 95])
            unit_price = Decimal(f"{rng.randint(45, 680)}.{cents:02d}")
            line_total = (qty * unit_price).quantize(Decimal("0.01"))
        line_items.append(
            LineItem(
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                line_total=line_total,
            )
        )

    subtotal = sum((li.line_total for li in line_items), Decimal("0.00"))
    discount_amount = Decimal("0.00")
    if tier == 4 and idx in {1, 2, 4, 5, 7, 8, 10}:
        raw_disc = (subtotal * Decimal("0.05")).quantize(Decimal("0.01"))
        discount_amount = raw_disc if currency != "JPY" else raw_disc.quantize(Decimal("1.00"))

    taxable = subtotal - discount_amount
    if tier == 4 and idx in {3, 6, 9}:
        tax_rate = Decimal("0.00")
    else:
        tax_rate = Decimal(str(rng.choice(["0.06", "0.08", "0.085", "0.10"])))
    tax_amount = (taxable * tax_rate).quantize(Decimal("0.01"))
    if currency == "JPY":
        tax_amount = tax_amount.quantize(Decimal("1.00"))

    grand_total = (taxable + tax_amount).quantize(Decimal("0.01"))

    extraction = InvoiceExtraction(
        vendor_name=vendor_name,
        invoice_number=inv_num,
        invoice_date=base_date,
        currency=currency,
        subtotal=subtotal,
        discount_amount=discount_amount,
        tax_amount=tax_amount,
        grand_total=grand_total,
        line_items=line_items,
    )
    assert extraction.math_invariant_passed, f"Invalid generated math for {inv_num}"

    meta = {
        "vendor_addr": vendor_addr,
        "tax_rate_pct": f"{(tax_rate * 100).normalize()}%",
        "buyer_name": f"Apex Horizon Labs (#{100 + idx})",
    }
    return extraction, meta


def _render_tier1_pdf(pdf_path: Path, inv: InvoiceExtraction, meta: Dict[str, Any]) -> None:
    c = canvas.Canvas(str(pdf_path), pagesize=LETTER)
    w, h = LETTER

    c.setFont("Helvetica-Bold", 18)
    c.drawString(0.75 * inch, h - 0.9 * inch, inv.vendor_name)
    c.setFont("Helvetica", 10)
    c.setFillColor(colors.HexColor("#444444"))
    c.drawString(0.75 * inch, h - 1.12 * inch, meta["vendor_addr"])

    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(w - 0.75 * inch, h - 0.9 * inch, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawRightString(w - 0.75 * inch, h - 1.12 * inch, f"Invoice #: {inv.invoice_number}")
    c.drawRightString(w - 0.75 * inch, h - 1.30 * inch, f"Date: {inv.invoice_date.isoformat()}")
    c.drawRightString(w - 0.75 * inch, h - 1.48 * inch, f"Currency: {inv.currency}")

    c.setFont("Helvetica-Bold", 10)
    c.drawString(0.75 * inch, h - 1.75 * inch, f"Bill To: {meta['buyer_name']}")

    table_data = [["Description", "Qty", "Unit Price", "Line Total"]]
    for item in inv.line_items:
        table_data.append(
            [
                item.description,
                str(item.quantity),
                _money(item.unit_price, inv.currency),
                _money(item.line_total, inv.currency),
            ]
        )

    tbl = Table(table_data, colWidths=[3.4 * inch, 0.7 * inch, 1.35 * inch, 1.35 * inch])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9.5),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d1d5db")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f9fafb")]),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    tw, th = tbl.wrapOn(c, w - 1.5 * inch, h)
    table_y = h - 2.15 * inch - th
    tbl.drawOn(c, 0.75 * inch, table_y)

    summary_y = table_y - 0.45 * inch
    c.setFont("Helvetica", 10)
    c.drawRightString(w - 2.1 * inch, summary_y, "Subtotal:")
    c.drawRightString(w - 0.75 * inch, summary_y, _money(inv.subtotal, inv.currency))
    c.drawRightString(w - 2.1 * inch, summary_y - 16, f"Tax ({meta['tax_rate_pct']}):")
    c.drawRightString(w - 0.75 * inch, summary_y - 16, _money(inv.tax_amount, inv.currency))
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(w - 2.1 * inch, summary_y - 36, "Grand Total:")
    c.drawRightString(w - 0.75 * inch, summary_y - 36, _money(inv.grand_total, inv.currency))

    c.save()


def _render_tier2_pdf(pdf_path: Path, inv: InvoiceExtraction, meta: Dict[str, Any], multi_page: bool) -> None:
    """Complex multi-column layout with interleaved side summary panel & grouped headers."""
    c = canvas.Canvas(str(pdf_path), pagesize=LETTER)
    w, h = LETTER

    # Left header + right side-bar box at overlapping y-coordinates to challenge naive stream extractors
    c.setFont("Helvetica-Bold", 15)
    c.drawString(0.55 * inch, h - 0.75 * inch, inv.vendor_name)
    c.setFont("Helvetica", 8.5)
    c.drawString(0.55 * inch, h - 0.95 * inch, meta["vendor_addr"])
    c.drawString(0.55 * inch, h - 1.15 * inch, f"Client: {meta['buyer_name']}")

    # Side-by-side metadata & totals box on right at same Y range as items top
    box_x = 5.45 * inch
    c.setStrokeColor(colors.HexColor("#374151"))
    c.rect(box_x, h - 2.65 * inch, 2.45 * inch, 1.95 * inch, stroke=1, fill=0)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(box_x + 8, h - 0.92 * inch, "REMITTANCE SUMMARY")
    c.setFont("Helvetica", 8.5)
    c.drawString(box_x + 8, h - 1.15 * inch, f"Invoice No: {inv.invoice_number}")
    c.drawString(box_x + 8, h - 1.32 * inch, f"Issued: {inv.invoice_date.isoformat()}")
    c.drawString(box_x + 8, h - 1.49 * inch, f"Currency: {inv.currency}")
    c.drawString(box_x + 8, h - 1.78 * inch, f"Subtotal: {_money(inv.subtotal, inv.currency)}")
    c.drawString(box_x + 8, h - 1.96 * inch, f"Tax ({meta['tax_rate_pct']}): {_money(inv.tax_amount, inv.currency)}")
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(box_x + 8, h - 2.20 * inch, f"Total Due: {_money(inv.grand_total, inv.currency)}")

    split_idx = len(inv.line_items) // 2 if multi_page else len(inv.line_items)

    def _draw_chunk(items_slice: List[LineItem], start_num: int, y_top: float, width_in: float) -> None:
        rows = [["#", "SKU / Section", "Description", "Qty", "Unit Price", "Line Total"]]
        for offset, item in enumerate(items_slice):
            if offset == 0:
                rows.append(["", "SECTION A", "Core Services & Compute", "", "", ""])
            elif offset == max(1, len(items_slice) // 2):
                rows.append(["", "SECTION B", "Operations & Support", "", "", ""])
            rows.append(
                [
                    str(start_num + offset),
                    f"SKU-{100 + start_num + offset}",
                    item.description,
                    str(item.quantity),
                    _money(item.unit_price, inv.currency),
                    _money(item.line_total, inv.currency),
                ]
            )
        col_widths = [0.32 * inch, 0.88 * inch, (width_in - 3.65) * inch, 0.55 * inch, 0.95 * inch, 0.95 * inch]
        tbl = Table(rows, colWidths=col_widths)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("ALIGN", (3, 0), (-1, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#9ca3af")),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        _tw, th = tbl.wrapOn(c, width_in * inch, h)
        tbl.drawOn(c, 0.55 * inch, y_top - th)

    # First page table sits next to / below overlapping right column to test layout preservation
    _draw_chunk(inv.line_items[:split_idx], 1, h - 1.55 * inch, 4.75 if not multi_page else 4.75)

    if multi_page and split_idx < len(inv.line_items):
        c.showPage()
        c.setFont("Helvetica-Bold", 11)
        c.drawString(0.55 * inch, h - 0.7 * inch, f"{inv.vendor_name} — {inv.invoice_number} (Page 2 of 2)")
        _draw_chunk(inv.line_items[split_idx:], split_idx + 1, h - 1.1 * inch, 7.2)

    c.save()


def _render_tier3_scan_pdf(
    pdf_path: Path,
    inv: InvoiceExtraction,
    meta: Dict[str, Any],
    rng: random.Random,
) -> None:
    """Render clean PDF -> rasterize at 115-145 DPI -> rotate, add noise/stains/stamp -> image-only PDF."""
    buf = io.BytesIO()
    tmp_path = pdf_path.with_suffix(".tmp_clean.pdf")
    _render_tier1_pdf(tmp_path, inv, meta)

    dpi = rng.randint(115, 145)
    doc = pdfium.PdfDocument(str(tmp_path))
    page = doc[0]
    pil_img = page.render(scale=dpi / 72.0).to_pil().convert("RGB")
    doc.close()
    tmp_path.unlink(missing_ok=True)

    # Apply realistic scanner artifacts: slight tilt, uneven shadow, coffee ring/stamp, JPEG compression
    angle = rng.uniform(-8.5, 9.5)
    if abs(angle) < 3.0:
        angle = 5.5
    rotated = pil_img.rotate(angle, expand=True, fillcolor=(241, 239, 233))

    # Diagonal stamp or coffee stain ring
    overlay = Image.new("RGBA", rotated.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = rotated.size
    if rng.random() < 0.5:
        cx, cy = int(w * 0.72), int(h * 0.25)
        r = int(min(w, h) * 0.11)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=(140, 95, 55, 75), width=4)
    else:
        draw.rectangle((int(w * 0.62), int(h * 0.12), int(w * 0.90), int(h * 0.20)), outline=(180, 45, 45, 110), width=3)
        draw.text((int(w * 0.65), int(h * 0.145)), "SCANNED / RECEIVED", fill=(180, 45, 45, 125))

    composited = Image.alpha_composite(rotated.convert("RGBA"), overlay).convert("RGB")

    # Subtle blur + uneven paper shadow gradient + salt/pepper noise
    composited = composited.filter(ImageFilter.GaussianBlur(radius=0.55))
    px = composited.load()
    for y in range(0, h, 2):
        shade = int(12 * (y / max(1, h)))
        for x in range(0, w, 2):
            r0, g0, b0 = px[x, y]
            jitter = rng.randint(-6, 6) - shade
            px[x, y] = (
                max(0, min(255, r0 + jitter)),
                max(0, min(255, g0 + jitter)),
                max(0, min(255, b0 + jitter)),
            )

    # JPEG re-compression artifact pass
    jpeg_buf = io.BytesIO()
    composited.save(jpeg_buf, format="JPEG", quality=rng.randint(48, 65))
    jpeg_buf.seek(0)
    degraded = Image.open(jpeg_buf).convert("RGB")

    # Save strictly as an image-only PDF (zero embedded text layer)
    degraded.save(str(pdf_path), format="PDF", resolution=float(dpi))


def _render_tier4_pdf(pdf_path: Path, inv: InvoiceExtraction, meta: Dict[str, Any], idx: int) -> None:
    """Edge-case PDFs: non-US dates, multi-currency, discounts, tax-exempt notes, handwritten margin notes."""
    c = canvas.Canvas(str(pdf_path), pagesize=LETTER)
    w, h = LETTER

    date_formats = [
        inv.invoice_date.strftime("%d.%m.%Y"),
        inv.invoice_date.strftime("%d/%m/%Y"),
        inv.invoice_date.strftime("%d %b %Y"),
    ]
    printed_date = date_formats[idx % len(date_formats)]

    c.setFont("Helvetica-Bold", 16)
    c.drawString(0.75 * inch, h - 0.85 * inch, inv.vendor_name)
    c.setFont("Helvetica", 9.5)
    c.drawString(0.75 * inch, h - 1.05 * inch, meta["vendor_addr"])

    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(w - 0.75 * inch, h - 0.85 * inch, f"TAX INVOICE ({inv.currency})")
    c.setFont("Helvetica", 9.5)
    c.drawRightString(w - 0.75 * inch, h - 1.05 * inch, f"Ref: {inv.invoice_number}")
    c.drawRightString(w - 0.75 * inch, h - 1.22 * inch, f"Issue Date: {printed_date}")

    table_data = [["Item Description", "Qty", "Unit Rate", "Amount"]]
    for item in inv.line_items:
        table_data.append(
            [
                item.description,
                str(item.quantity),
                _money(item.unit_price, inv.currency),
                _money(item.line_total, inv.currency),
            ]
        )

    tbl = Table(table_data, colWidths=[3.4 * inch, 0.7 * inch, 1.35 * inch, 1.35 * inch])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    _tw, th = tbl.wrapOn(c, w - 1.5 * inch, h)
    table_y = h - 1.9 * inch - th
    tbl.drawOn(c, 0.75 * inch, table_y)

    sy = table_y - 0.4 * inch
    c.setFont("Helvetica", 9.5)
    c.drawRightString(w - 2.2 * inch, sy, "Subtotal:")
    c.drawRightString(w - 0.75 * inch, sy, _money(inv.subtotal, inv.currency))
    offset = 16
    if inv.discount_amount > 0:
        c.drawRightString(w - 2.2 * inch, sy - offset, "Contract Discount:")
        c.drawRightString(w - 0.75 * inch, sy - offset, f"-{_money(inv.discount_amount, inv.currency)}")
        offset += 16
    tax_label = "Tax (EXEMPT - 0%):" if inv.tax_amount == 0 else f"VAT / Tax ({meta['tax_rate_pct']}):"
    c.drawRightString(w - 2.2 * inch, sy - offset, tax_label)
    c.drawRightString(w - 0.75 * inch, sy - offset, _money(inv.tax_amount, inv.currency))
    offset += 20
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(w - 2.2 * inch, sy - offset, "Total Payable:")
    c.drawRightString(w - 0.75 * inch, sy - offset, _money(inv.grand_total, inv.currency))

    # Simulated handwritten margin note in tilted blue ink
    c.saveState()
    c.translate(1.0 * inch, sy - 0.55 * inch)
    c.rotate(4.2)
    c.setFillColor(colors.HexColor("#1d4ed8"))
    c.setFont("Times-Italic", 11)
    note = "Approved by J.M. — verify FX & tax exemption!" if inv.tax_amount == 0 else f"OK to pay in {inv.currency} — R.K."
    c.drawString(0, 0, note)
    c.restoreState()

    c.save()


def generate_all() -> List[Dict[str, Any]]:
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    GT_DIR.mkdir(parents=True, exist_ok=True)

    rng = random.Random(20261211)
    manifest: List[Dict[str, Any]] = []

    for tier in (1, 2, 3, 4):
        tier_name, tier_desc = TIER_META[tier]
        slug = {1: "clean", 2: "tables", 3: "scan", 4: "edge"}[tier]
        for idx in range(1, 11):
            doc_id = f"tier{tier}_{slug}_{idx:02d}"
            inv, meta = _build_invoice_data(rng, tier, idx)

            pdf_path = PDF_DIR / f"{doc_id}.pdf"
            gt_path = GT_DIR / f"{doc_id}.json"

            if tier == 1:
                _render_tier1_pdf(pdf_path, inv, meta)
            elif tier == 2:
                _render_tier2_pdf(pdf_path, inv, meta, multi_page=(idx >= 6))
            elif tier == 3:
                _render_tier3_scan_pdf(pdf_path, inv, meta, rng)
            else:
                _render_tier4_pdf(pdf_path, inv, meta, idx)

            gt_payload = inv.model_dump(mode="json")
            gt_path.write_text(json.dumps(gt_payload, indent=2), encoding="utf-8")

            manifest.append(
                {
                    "doc_id": doc_id,
                    "tier": tier,
                    "tier_name": tier_name,
                    "pdf_path": f"data/golden_pdfs/{doc_id}.pdf",
                    "gt_path": f"data/ground_truth/{doc_id}.json",
                    "is_canary": idx <= 3,
                    "challenge_notes": tier_desc,
                }
            )

    MANIFEST_PATH.write_text(json.dumps({"documents": manifest}, indent=2), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    docs = generate_all()
    print(f"Generated {len(docs)} golden PDFs and ground-truth JSONs at {ROOT_DIR / 'data'}.")
