import base64
import io
import json
import os
import re
import zlib
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
import backend.models.core as models
from backend.schemas.billing_ai import (
    BillingAnomaliesResponse,
    BillingAnomalyItem,
    CashFlowBucket,
    CashFlowForecastResponse,
    ExtractedLineItem,
    InvoiceRiskScoreResult,
    OpenInvoiceProjection,
    ParsedInvoiceResponse,
    ReconciliationDiscrepancy,
)

try:
    from PIL import Image
except ImportError:
    Image = None

try:
    import pytesseract
except ImportError:
    pytesseract = None

try:
    from groq import Groq
except ImportError:
    Groq = None


# ---------------------------------------------------------------------------
# 1. Invoice & Receipt OCR / Extraction + Auto-Reconciliation
# ---------------------------------------------------------------------------

def _extract_pdf_text(file_bytes: bytes) -> Tuple[str, str]:
    """
    Extracts text from PDF bytes using pypdf/fitz/pdfplumber if installed,
    or falls back to pure-Python PDF stream decompression & Tj/TJ parsing.
    """
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(io.BytesIO(file_bytes))
            text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
            if text:
                return text, f"{mod_name}_pdf_parser"
        except Exception:
            pass

    try:
        import pdfplumber  # type: ignore
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            text = "\n".join((page.extract_text() or "") for page in pdf.pages).strip()
            if text:
                return text, "pdfplumber_pdf_parser"
    except Exception:
        pass

    # Pure-Python PDF text stream extractor (handles raw & FlateDecode streams)
    chunks: List[str] = []

    def _decode_tj_blocks(raw_str: str) -> None:
        # Extract literal strings inside (...) before Tj/TJ operators
        for m in re.finditer(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)\s*Tj", raw_str):
            txt = m.group(1).replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
            if txt.strip():
                chunks.append(txt)
        for arr_m in re.finditer(r"\[(.*?)\]\s*TJ", raw_str, re.DOTALL):
            parts = re.findall(r"\(([^()\\]*(?:\\.[^()\\]*)*)\)", arr_m.group(1))
            joined = "".join(p.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\") for p in parts)
            if joined.strip():
                chunks.append(joined)

    # First scan uncompressed stream segments
    raw_latin = file_bytes.decode("latin-1", errors="ignore")
    _decode_tj_blocks(raw_latin)

    # Also decompress any FlateDecode compressed streams
    for stream_match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", file_bytes, re.DOTALL):
        stream_data = stream_match.group(1)
        try:
            decompressed = zlib.decompress(stream_data).decode("latin-1", errors="ignore")
            _decode_tj_blocks(decompressed)
        except Exception:
            continue

    extracted = "\n".join(chunks).strip()
    return extracted, "builtin_pdf_stream_parser"


def _extract_image_text(file_bytes: bytes, content_type: str) -> Tuple[str, str, List[str]]:
    """Extracts text from an uploaded image via Tesseract OCR or Groq Vision if available."""
    warnings: List[str] = []
    if Image is not None:
        try:
            img = Image.open(io.BytesIO(file_bytes))
            img.verify()
        except Exception:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid image.")

    if pytesseract is not None and Image is not None:
        try:
            img = Image.open(io.BytesIO(file_bytes))
            txt = (pytesseract.image_to_string(img) or "").strip()
            if txt:
                return txt, "tesseract_ocr", warnings
        except Exception:
            warnings.append("Local Tesseract OCR binary unavailable; attempted fallback extraction.")

    # Optional Groq Vision extraction when API key is configured
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if Groq is not None and api_key and "your_" not in api_key:
        try:
            b64 = base64.b64encode(file_bytes).decode("ascii")
            mime = content_type if content_type.startswith("image/") else "image/png"
            client = Groq(api_key=api_key)
            resp = client.chat.completions.create(
                model=os.getenv("GROQ_VISION_MODEL", "meta-llama/llama-4-scout-17b-16e-instruct"),
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    "Extract all visible invoice/receipt text verbatim, preserving vendor/customer name, "
                                    "invoice number, issue/due dates, line items (SKU, name, qty, unit price, line total), "
                                    "tax, discount, and total amount."
                                ),
                            },
                            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
                        ],
                    }
                ],
                temperature=0.0,
                max_tokens=900,
            )
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return txt, "groq_vision_ocr", warnings
        except Exception:
            warnings.append("Cloud vision OCR unavailable or rate-limited.")

    warnings.append("No OCR engine extracted text from this image. Install Tesseract or upload a text-based PDF.")
    return "", "image_metadata_only", warnings


def _parse_date_str(raw: Optional[str]) -> Optional[str]:
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_text_to_fields(raw_text: str) -> Dict[str, Any]:
    """Deterministic regex + structural parser for invoice/receipt text."""
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

    # Invoice Number
    inv_num = None
    inv_m = re.search(
        r"(?:invoice\s*(?:no|number|#)|bill\s*(?:no|#)|receipt\s*(?:no|#))\s*[:#-]?\s*([A-Z0-9\-]+)",
        raw_text,
        re.IGNORECASE,
    )
    if inv_m:
        inv_num = inv_m.group(1).strip()
    else:
        code_m = re.search(r"\b((?:BILL|INV|PO|REC)-\d+)\b", raw_text, re.IGNORECASE)
        if code_m:
            inv_num = code_m.group(1).upper()

    # Party Name & Type
    party_name = ""
    party_type = "unknown"
    cust_m = re.search(r"(?:bill\s*to|customer|client|sold\s*to)\s*[:\-]\s*(.+)", raw_text, re.IGNORECASE)
    vend_m = re.search(r"(?:vendor|supplier|from)\s*[:\-]\s*(.+)", raw_text, re.IGNORECASE)
    if cust_m:
        party_name = cust_m.group(1).strip().splitlines()[0][:80]
        party_type = "customer"
    elif vend_m:
        party_name = vend_m.group(1).strip().splitlines()[0][:80]
        party_type = "vendor"
    elif lines:
        party_name = lines[0][:80]

    # Issue & Due Dates
    issue_m = re.search(
        r"(?:issue\s*date|invoice\s*date|date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})",
        raw_text,
        re.IGNORECASE,
    )
    due_m = re.search(
        r"(?:due\s*date|payment\s*due)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|[A-Za-z]{3,9}\s+\d{1,2},\s*\d{4})",
        raw_text,
        re.IGNORECASE,
    )
    issue_date = _parse_date_str(issue_m.group(1)) if issue_m else None
    due_date = _parse_date_str(due_m.group(1)) if due_m else None

    # Line items parsing: supports formats like:
    # "PWR-2201 | 18V Cordless Drill | 4 | 89.99 | 359.96"
    # "4x 18V Cordless Drill (PWR-2201) @ 89.99 = 359.96"
    # "18V Cordless Drill  4  89.99  359.96"
    line_items: List[ExtractedLineItem] = []
    for ln in lines:
        if any(k in ln.lower() for k in ("subtotal", "tax", "discount", "total amount", "grand total", "balance due", "invoice", "due date")):
            continue

        m_at = re.match(
            r"^(\d+)\s*[xX]\s+(.+?)\s*(?:\(([A-Z0-9\-]+)\))?\s*@\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)\s*(?:=\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?))?$",
            ln,
        )
        if m_at:
            qty = int(m_at.group(1))
            desc = m_at.group(2).strip()
            sku = m_at.group(3)
            unit_p = float(m_at.group(4).replace(",", ""))
            line_tot = float(m_at.group(5).replace(",", "")) if m_at.group(5) else round(qty * unit_p, 2)
            line_items.append(ExtractedLineItem(sku=sku, description=desc, quantity=qty, unitPrice=unit_p, lineTotal=line_tot))
            continue

        m_pipe = re.match(
            r"^(?:([A-Z]{2,5}-\d+)\s*\|\s*)?(.+?)\s*\|\s*(\d+)\s*\|\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)\s*\|\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)$",
            ln,
        )
        if m_pipe:
            sku = m_pipe.group(1)
            desc = m_pipe.group(2).strip()
            qty = int(m_pipe.group(3))
            unit_p = float(m_pipe.group(4).replace(",", ""))
            line_tot = float(m_pipe.group(5).replace(",", ""))
            line_items.append(ExtractedLineItem(sku=sku, description=desc, quantity=qty, unitPrice=unit_p, lineTotal=line_tot))
            continue

        m_cols = re.match(
            r"^(?:([A-Z]{2,5}-\d+)\s+)?([A-Za-z][A-Za-z0-9\s\-\(\)\.\/]{2,}?)\s{2,}(\d+)\s+[₹$]?\s*([\d,]+(?:\.\d{1,2})?)\s+[₹$]?\s*([\d,]+(?:\.\d{1,2})?)$",
            ln,
        )
        if m_cols:
            sku = m_cols.group(1)
            desc = m_cols.group(2).strip()
            qty = int(m_cols.group(3))
            unit_p = float(m_cols.group(4).replace(",", ""))
            line_tot = float(m_cols.group(5).replace(",", ""))
            line_items.append(ExtractedLineItem(sku=sku, description=desc, quantity=qty, unitPrice=unit_p, lineTotal=line_tot))

    def _num_after(pattern: str) -> Optional[float]:
        m = re.search(pattern, raw_text, re.IGNORECASE)
        if not m:
            return None
        try:
            return float(m.group(1).replace(",", ""))
        except ValueError:
            return None

    subtotal = _num_after(r"sub\s*total\s*[:\-]?\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)")
    discount = _num_after(r"discount\s*[:\-]?\s*-?\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)") or 0.0
    tax_rate = _num_after(r"(?:tax|gst|vat)\s*\(?\s*([\d.]+)\s*%") or 0.0
    tax_amount = _num_after(r"(?:tax|gst|vat)(?:\s*\([^)]+\))?\s*(?:amount)?\s*[:\-]\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)")
    total_amount = _num_after(r"(?:grand\s*total|total\s*amount|amount\s*due|total)\s*[:\-]?\s*[₹$]?\s*([\d,]+(?:\.\d{1,2})?)")

    if subtotal is None and line_items:
        subtotal = round(sum(it.lineTotal for it in line_items), 2)
    subtotal = subtotal or 0.0

    if tax_amount is None and tax_rate > 0 and subtotal > 0:
        tax_amount = round(max(0.0, subtotal - discount) * (tax_rate / 100.0), 2)
    tax_amount = tax_amount or 0.0

    if total_amount is None:
        total_amount = round(max(0.0, subtotal - discount) + tax_amount, 2)
    if tax_rate == 0.0 and tax_amount > 0 and subtotal > discount:
        tax_rate = round((tax_amount / (subtotal - discount)) * 100.0, 2)

    return {
        "party_name": party_name or "Unknown Party",
        "party_type": party_type,
        "invoice_number": inv_num,
        "issue_date": issue_date,
        "due_date": due_date,
        "line_items": line_items,
        "subtotal": round(subtotal, 2),
        "tax_rate": round(tax_rate, 2),
        "tax_amount": round(tax_amount, 2),
        "discount_amount": round(discount, 2),
        "total_amount": round(total_amount, 2),
    }


def _reconcile_against_records(
    parsed: Dict[str, Any],
    db: Session,
) -> Tuple[Optional[str], Optional[str], Optional[str], str, List[ReconciliationDiscrepancy]]:
    """
    Matches extracted invoice against existing Order or PurchaseOrder records
    and flags quantity, unit price, or total discrepancies.
    """
    discrepancies: List[ReconciliationDiscrepancy] = []
    inv_num = (parsed.get("invoice_number") or "").strip()
    party = (parsed.get("party_name") or "").strip()
    line_items: List[ExtractedLineItem] = parsed.get("line_items") or []

    matched_order: Optional[models.Order] = None
    matched_po: Optional[models.PurchaseOrder] = None

    if inv_num:
        matched_order = (
            db.query(models.Order)
            .options(joinedload(models.Order.items).joinedload(models.OrderItem.product))
            .filter(models.Order.invoice.ilike(inv_num))
            .first()
        )
        if not matched_order:
            matched_po = (
                db.query(models.PurchaseOrder)
                .options(joinedload(models.PurchaseOrder.items).joinedload(models.PurchaseOrderItem.product), joinedload(models.PurchaseOrder.supplier))
                .filter(models.PurchaseOrder.po_number.ilike(inv_num))
                .first()
            )

    # Secondary match via customer/supplier name if no direct reference match
    if not matched_order and not matched_po and party and party != "Unknown Party":
        matched_order = (
            db.query(models.Order)
            .options(joinedload(models.Order.items).joinedload(models.OrderItem.product))
            .filter(models.Order.customer.ilike(f"%{party}%"))
            .order_by(models.Order.date.desc())
            .first()
        )
        if not matched_order:
            matched_po = (
                db.query(models.PurchaseOrder)
                .options(joinedload(models.PurchaseOrder.items).joinedload(models.PurchaseOrderItem.product), joinedload(models.PurchaseOrder.supplier))
                .join(models.Supplier, models.PurchaseOrder.supplier_id == models.Supplier.id)
                .filter(models.Supplier.name.ilike(f"%{party}%"))
                .order_by(models.PurchaseOrder.date.desc())
                .first()
            )

    if not matched_order and not matched_po:
        # Even without an Order/PO match, compare line items to Product catalog prices if SKU/name matches
        products = db.query(models.Product).all()
        for item in line_items:
            prod = next(
                (p for p in products if (item.sku and p.sku.lower() == item.sku.lower()) or p.name.lower() in item.description.lower()),
                None,
            )
            if prod and item.unitPrice > 0 and abs(item.unitPrice - prod.price) > max(0.5, prod.price * 0.05):
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        itemDescription=item.description,
                        sku=prod.sku,
                        issueType="PRICE_MISMATCH",
                        invoiceValue=item.unitPrice,
                        expectedValue=round(float(prod.price), 2),
                        variance=round(item.unitPrice - float(prod.price), 2),
                        message=f"Unit price ₹{item.unitPrice:.2f} differs from catalog price ₹{prod.price:.2f} for {prod.sku}.",
                    )
                )
        status_str = "discrepancy_found" if discrepancies else "unmatched"
        return None, None, None, status_str, discrepancies

    if matched_order:
        rec_type, rec_id, rec_ref = "order", matched_order.id, matched_order.invoice
        expected_total = float(matched_order.total or 0.0)
        ref_items = [
            {
                "sku": oi.product.sku if oi.product else None,
                "name": oi.product.name if oi.product else "",
                "qty": int(oi.quantity or 0),
                "price": float(oi.price or 0.0),
            }
            for oi in matched_order.items
        ]
    else:
        rec_type, rec_id, rec_ref = "purchase_order", matched_po.id, matched_po.po_number
        expected_total = float(matched_po.total or 0.0)
        ref_items = [
            {
                "sku": poi.product.sku if poi.product else None,
                "name": poi.product.name if poi.product else "",
                "qty": int(poi.quantity or 0),
                "price": float(poi.cost or 0.0),
            }
            for poi in matched_po.items
        ]

    for item in line_items:
        match = next(
            (
                ri for ri in ref_items
                if (item.sku and ri["sku"] and item.sku.lower() == ri["sku"].lower())
                or (ri["name"] and (ri["name"].lower() in item.description.lower() or item.description.lower() in ri["name"].lower()))
            ),
            None,
        )
        if not match:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    itemDescription=item.description,
                    sku=item.sku,
                    issueType="UNMATCHED_ITEM",
                    invoiceValue=item.lineTotal,
                    expectedValue=0.0,
                    variance=item.lineTotal,
                    message=f"Item '{item.description}' not found on {rec_ref}.",
                )
            )
            continue

        if item.quantity != match["qty"]:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    itemDescription=item.description,
                    sku=match["sku"] or item.sku,
                    issueType="QUANTITY_MISMATCH",
                    invoiceValue=float(item.quantity),
                    expectedValue=float(match["qty"]),
                    variance=float(item.quantity - match["qty"]),
                    message=f"Quantity {item.quantity} differs from {rec_ref} quantity {match['qty']}.",
                )
            )
        if abs(item.unitPrice - match["price"]) > 0.05:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    itemDescription=item.description,
                    sku=match["sku"] or item.sku,
                    issueType="PRICE_MISMATCH",
                    invoiceValue=item.unitPrice,
                    expectedValue=round(match["price"], 2),
                    variance=round(item.unitPrice - match["price"], 2),
                    message=f"Unit price ₹{item.unitPrice:.2f} differs from {rec_ref} price ₹{match['price']:.2f}.",
                )
            )

    extracted_total = float(parsed.get("total_amount") or 0.0)
    if expected_total > 0 and extracted_total > 0 and abs(extracted_total - expected_total) > 0.5:
        # Note: order totals are pre-tax in orders.py; compare against subtotal if tax was applied
        subtotal = float(parsed.get("subtotal") or 0.0)
        if abs(subtotal - expected_total) > 0.5:
            discrepancies.append(
                ReconciliationDiscrepancy(
                    itemDescription=f"{rec_ref} Total",
                    sku=None,
                    issueType="TOTAL_MISMATCH",
                    invoiceValue=extracted_total,
                    expectedValue=round(expected_total, 2),
                    variance=round(extracted_total - expected_total, 2),
                    message=f"Extracted amount ₹{extracted_total:.2f} differs from {rec_ref} total ₹{expected_total:.2f}.",
                )
            )

    recon_status = "discrepancy_found" if discrepancies else "matched"
    return rec_type, rec_id, rec_ref, recon_status, discrepancies


def parse_uploaded_invoice(
    file_bytes: bytes,
    filename: str,
    content_type: str,
    db: Session,
) -> ParsedInvoiceResponse:
    """
    Extracts structured invoice fields from an uploaded PDF, image, or text receipt
    and auto-reconciles line items against existing Order / PurchaseOrder records.
    """
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    lower_name = (filename or "").lower()
    ct = (content_type or "").lower()
    warnings: List[str] = []

    if lower_name.endswith(".pdf") or "pdf" in ct:
        raw_text, method = _extract_pdf_text(file_bytes)
        if not raw_text:
            warnings.append("PDF contained no extractable text layer (scanned PDF without OCR).")
    elif any(lower_name.endswith(ext) for ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp")) or ct.startswith("image/"):
        raw_text, method, img_warnings = _extract_image_text(file_bytes, ct)
        warnings.extend(img_warnings)
    elif lower_name.endswith(".txt") or ct.startswith("text/"):
        raw_text = file_bytes.decode("utf-8", errors="ignore").strip()
        method = "plain_text_parser"
    else:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format. Please upload a PDF, PNG/JPG/WEBP image, or TXT invoice.",
        )

    parsed = _parse_text_to_fields(raw_text) if raw_text else {
        "party_name": "Unknown Party",
        "party_type": "unknown",
        "invoice_number": None,
        "issue_date": None,
        "due_date": None,
        "line_items": [],
        "subtotal": 0.0,
        "tax_rate": 0.0,
        "tax_amount": 0.0,
        "discount_amount": 0.0,
        "total_amount": 0.0,
    }

    rec_type, rec_id, rec_ref, recon_status, discrepancies = _reconcile_against_records(parsed, db)

    # Confidence heuristic based on extracted fields completeness
    signals = [
        bool(raw_text),
        bool(parsed["invoice_number"]),
        parsed["party_name"] != "Unknown Party",
        bool(parsed["issue_date"] or parsed["due_date"]),
        len(parsed["line_items"]) > 0,
        parsed["total_amount"] > 0,
    ]
    confidence = round(sum(1 for s in signals if s) / len(signals), 2)

    return ParsedInvoiceResponse(
        filename=filename or "uploaded_invoice",
        contentType=content_type or "application/octet-stream",
        extractionMethod=method,
        extractionConfidence=confidence,
        vendorOrCustomerName=parsed["party_name"],
        partyType=parsed["party_type"],
        invoiceNumber=parsed["invoice_number"],
        issueDate=parsed["issue_date"],
        dueDate=parsed["due_date"],
        lineItems=parsed["line_items"],
        subtotal=parsed["subtotal"],
        taxRate=parsed["tax_rate"],
        taxAmount=parsed["tax_amount"],
        discountAmount=parsed["discount_amount"],
        totalAmount=parsed["total_amount"],
        matchedRecordType=rec_type,
        matchedRecordId=rec_id,
        matchedReference=rec_ref,
        reconciliationStatus=recon_status,
        discrepancies=discrepancies,
        warnings=warnings,
        rawTextPreview=raw_text[:500],
    )


# ---------------------------------------------------------------------------
# 2. Late Payment Risk Scoring (0-100 Score, Label, Suggested Payment Terms)
# ---------------------------------------------------------------------------

def score_invoice_risk(
    invoice: models.Invoice,
    db: Session,
    now: Optional[datetime] = None,
) -> InvoiceRiskScoreResult:
    """
    Computes a 0-100 Delay Risk Score, risk label (Low, Medium, High), and suggested
    payment terms using customer payment history, past overdue frequency, and invoice size.
    """
    if invoice.status in ("paid", "cancelled"):
        return InvoiceRiskScoreResult(
            riskScore=0,
            riskLabel="Low",
            suggestedPaymentTerms="Settled / Closed",
            factors=["Invoice is already settled or cancelled."],
        )

    now = now or datetime.utcnow()
    total = float(invoice.total_amount or 0.0)
    paid = float(invoice.amount_paid or 0.0)
    balance = max(0.0, total - paid)
    factors: List[str] = []

    if total <= 0.0 or balance <= 0.0:
        return InvoiceRiskScoreResult(
            riskScore=0,
            riskLabel="Low",
            suggestedPaymentTerms="Net-30",
            factors=["No outstanding balance due."],
        )

    # Component 1: Balance exposure ratio (0-22 pts)
    balance_ratio = min(1.0, balance / total)
    score = balance_ratio * 22.0

    # Component 2: Due date proximity / days overdue (0-42 pts)
    if invoice.due_date:
        days_delta = (now - invoice.due_date).days
        if days_delta > 0:
            due_pts = min(42.0, 20.0 + days_delta * 1.6)
            score += due_pts
            factors.append(f"Invoice is {days_delta} day(s) past due date")
        elif days_delta >= -3:
            score += 12.0
            factors.append("Due within 3 days")
        elif days_delta >= -7:
            score += 6.0

    is_supplier = (getattr(invoice, "bill_type", None) == "supplier_payable")

    # Component 3: Payment history & past overdue frequency (0-26 pts)
    hist_q = db.query(models.Invoice).options(joinedload(models.Invoice.payments))
    if is_supplier:
        hist_q = hist_q.filter(models.Invoice.bill_type == "supplier_payable")
        if invoice.supplier_id:
            hist_q = hist_q.filter(models.Invoice.supplier_id == invoice.supplier_id)
        else:
            hist_q = hist_q.filter(models.Invoice.customer_name.ilike(invoice.customer_name))
    else:
        hist_q = hist_q.filter(
            or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None))
        )
        if invoice.customer_id:
            hist_q = hist_q.filter(models.Invoice.customer_id == invoice.customer_id)
        else:
            hist_q = hist_q.filter(models.Invoice.customer_name.ilike(invoice.customer_name))
    prior_invoices = [hi for hi in hist_q.all() if hi.id != invoice.id and hi.status != "cancelled"]

    if prior_invoices:
        overdue_count = sum(1 for hi in prior_invoices if hi.status in ("overdue", "partial"))
        overdue_freq = overdue_count / len(prior_invoices)
        hist_pts = overdue_freq * 18.0

        # Check average days late on paid/partial invoices
        late_days: List[int] = []
        for hi in prior_invoices:
            if hi.due_date and hi.payments:
                latest_pmt = max((p.payment_date for p in hi.payments if p.payment_date), default=None)
                if latest_pmt and latest_pmt > hi.due_date:
                    late_days.append((latest_pmt - hi.due_date).days)
        if late_days:
            avg_late = sum(late_days) / len(late_days)
            hist_pts += min(8.0, avg_late * 0.5)
            factors.append(f"Historical average delay of {avg_late:.1f}d on late payments")

        if overdue_count > 0:
            factors.append(f"{overdue_count}/{len(prior_invoices)} prior invoice(s) overdue or partial")
        score += hist_pts
    else:
        # Slight new-customer credit uncertainty
        score += 8.0
        factors.append("Limited prior invoice payment history for customer")

    # Component 4: Invoice size relative to catalog/customer baseline (0-12 pts)
    all_totals = [
        float(row[0])
        for row in db.query(models.Invoice.total_amount).filter(models.Invoice.total_amount > 0).all()
    ]
    baseline_size = (sum(all_totals) / len(all_totals)) if all_totals else 500.0
    size_ratio = total / max(100.0, baseline_size)
    if size_ratio >= 2.0:
        score += 12.0
        factors.append(f"High-value exposure ({size_ratio:.1f}x average invoice size)")
    elif size_ratio >= 1.25:
        score += 6.0

    if invoice.status == "draft":
        score = min(score, 30.0)

    final_score = max(0, min(100, int(round(score))))
    if is_supplier:
        if final_score >= 70:
            risk_label = "High"
            terms = "Immediate Vendor Settlement Recommended"
        elif final_score >= 35:
            risk_label = "Medium"
            terms = "Schedule Vendor Payout Before Due Date"
        else:
            risk_label = "Low"
            terms = "Standard Net Vendor Terms"
    elif final_score >= 70:
        risk_label = "High"
        terms = "50% Upfront Deposit + Net-7 on Balance"
    elif final_score >= 35:
        risk_label = "Medium"
        terms = "Net-15 (2% Early-Pay Discount within 5 Days)"
    else:
        risk_label = "Low"
        terms = "Net-30 (Standard Open Credit)"

    if not factors:
        factors.append("Strong customer payment track record and current status")

    return InvoiceRiskScoreResult(
        riskScore=final_score,
        riskLabel=risk_label,
        suggestedPaymentTerms=terms,
        factors=factors,
    )


# ---------------------------------------------------------------------------
# 3. Billing Anomaly & Duplicate Detector
# ---------------------------------------------------------------------------

def detect_billing_anomalies(db: Session) -> BillingAnomaliesResponse:
    """
    Scans invoices for:
    - Duplicate billing (matching customer, similar amount within 2%, issue dates within 5 days, or shared order)
    - Tax calculation mismatches or subtotal/total inconsistencies
    - Unusual unit price deviations vs catalog Product prices
    """
    invoices = (
        db.query(models.Invoice)
        .options(joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product))
        .filter(models.Invoice.status != "cancelled")
        .order_by(models.Invoice.issue_date.desc())
        .all()
    )
    products = {p.id: p for p in db.query(models.Product).all()}

    anomalies: List[BillingAnomalyItem] = []
    seen_dup_pairs = set()

    # 1. Duplicate Billing Detection
    for i, inv_a in enumerate(invoices):
        for inv_b in invoices[i + 1 :]:
            pair_key = tuple(sorted([inv_a.id, inv_b.id]))
            if pair_key in seen_dup_pairs:
                continue

            type_a = inv_a.bill_type or "customer_receivable"
            type_b = inv_b.bill_type or "customer_receivable"
            if type_a != type_b:
                continue

            same_order = bool(inv_a.order_id and inv_b.order_id and inv_a.order_id == inv_b.order_id)
            same_purchase = bool(inv_a.purchase_id and inv_b.purchase_id and inv_a.purchase_id == inv_b.purchase_id)
            same_cust = inv_a.customer_name.strip().lower() == inv_b.customer_name.strip().lower()
            tot_a = float(inv_a.total_amount or 0.0)
            tot_b = float(inv_b.total_amount or 0.0)
            similar_amt = tot_a > 0 and abs(tot_a - tot_b) <= max(1.0, tot_a * 0.02)
            close_dates = (
                inv_a.issue_date is not None
                and inv_b.issue_date is not None
                and abs((inv_a.issue_date - inv_b.issue_date).days) <= 5
            )

            if same_order or same_purchase or (same_cust and similar_amt and close_dates):
                seen_dup_pairs.add(pair_key)
                anomalies.append(
                    BillingAnomalyItem(
                        id=f"anom_dup_{inv_a.id}_{inv_b.id}",
                        type="DUPLICATE_INVOICE",
                        severity="high",
                        invoiceId=inv_a.id,
                        invoiceNumber=inv_a.invoice_number,
                        customerName=inv_a.customer_name,
                        relatedInvoiceNumber=inv_b.invoice_number,
                        amountInvolved=round(tot_a, 2),
                        message=(
                            f"Potential duplicate billing: {inv_a.invoice_number} (₹{tot_a:,.2f}) and "
                            f"{inv_b.invoice_number} (₹{tot_b:,.2f}) for {inv_a.customer_name}."
                        ),
                    )
                )

    # 2. Tax Mismatches & 3. Unit Price Deviations
    for inv in invoices:
        subtotal = float(inv.subtotal or 0.0)
        discount = float(inv.discount_amount or 0.0)
        tax_rate = float(inv.tax_rate or 0.0)
        tax_amount = float(inv.tax_amount or 0.0)
        total_amount = float(inv.total_amount or 0.0)

        taxable = max(0.0, subtotal - discount)
        expected_tax = round(taxable * (tax_rate / 100.0), 2)
        expected_total = round(taxable + expected_tax, 2)

        if abs(tax_amount - expected_tax) > 0.50 or abs(total_amount - expected_total) > 0.50:
            anomalies.append(
                BillingAnomalyItem(
                    id=f"anom_tax_{inv.id}",
                    type="TAX_MISMATCH",
                    severity="high" if abs(total_amount - expected_total) > 5.0 else "medium",
                    invoiceId=inv.id,
                    invoiceNumber=inv.invoice_number,
                    customerName=inv.customer_name,
                    amountInvolved=round(abs(total_amount - expected_total), 2),
                    message=(
                        f"{inv.invoice_number}: Total ₹{total_amount:,.2f} / Tax ₹{tax_amount:,.2f} "
                        f"mismatches expected Total ₹{expected_total:,.2f} / Tax ₹{expected_tax:,.2f} ({tax_rate}%)."
                    ),
                )
            )

        is_sup_bill = (inv.bill_type == "supplier_payable")
        for item in inv.items:
            prod = item.product or (products.get(item.product_id) if item.product_id else None)
            ref_price = float(prod.cost if is_sup_bill else prod.price) if prod else 0.0
            if prod and ref_price > 0:
                deviation_ratio = abs(float(item.unit_price or 0.0) - ref_price) / ref_price
                if deviation_ratio > 0.20:
                    anomalies.append(
                        BillingAnomalyItem(
                            id=f"anom_price_{inv.id}_{item.id}",
                            type="PRICE_DEVIATION",
                            severity="high" if deviation_ratio > 0.40 else "medium",
                            invoiceId=inv.id,
                            invoiceNumber=inv.invoice_number,
                            customerName=inv.customer_name,
                            amountInvolved=round(abs((item.unit_price - ref_price) * item.quantity), 2),
                            message=(
                                f"{inv.invoice_number}: '{item.description}' billed at ₹{item.unit_price:.2f} "
                                f"vs catalog {'cost' if is_sup_bill else 'price'} ₹{ref_price:.2f} ({deviation_ratio * 100:.0f}% deviation)."
                            ),
                        )
                    )

    high_count = sum(1 for a in anomalies if a.severity == "high")
    return BillingAnomaliesResponse(
        status="active",
        generatedAt=datetime.utcnow().isoformat(),
        totalInvoicesScanned=len(invoices),
        anomalyCount=len(anomalies),
        highSeverityCount=high_count,
        anomalies=anomalies,
    )


# ---------------------------------------------------------------------------
# 4. 30 / 60 / 90-Day Accounts Receivable Cash-Flow Forecast
# ---------------------------------------------------------------------------

def forecast_cash_inflow(db: Session) -> CashFlowForecastResponse:
    """
    Projects expected cash collections over 30, 60, and 90 days based on open invoices
    adjusted by each customer's historical payment delay pattern and AI risk score.
    """
    now = datetime.utcnow()
    all_invoices = (
        db.query(models.Invoice)
        .options(joinedload(models.Invoice.payments))
        .filter(
            models.Invoice.status != "cancelled",
            or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
        )
        .all()
    )

    # Compute historical payment delay (in days relative to due_date) per customer
    delays_by_customer: Dict[str, List[int]] = {}
    global_delays: List[int] = []

    for inv in all_invoices:
        if inv.due_date and inv.payments:
            latest_pmt = max((p.payment_date for p in inv.payments if p.payment_date), default=None)
            if latest_pmt:
                delay = (latest_pmt - inv.due_date).days
                key = inv.customer_name.strip().lower()
                delays_by_customer.setdefault(key, []).append(delay)
                global_delays.append(delay)

    default_global_delay = int(round(sum(global_delays) / len(global_delays))) if global_delays else 2

    open_invoices = [
        inv for inv in all_invoices
        if inv.status in ("sent", "unpaid", "awaiting_delivery", "partial", "overdue")
        and (float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0)) > 0.01
    ]

    projections: List[OpenInvoiceProjection] = []
    total_open = 0.0
    weighted_delay_sum = 0.0

    for inv in open_invoices:
        balance = round(max(0.0, float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0)), 2)
        total_open += balance

        cust_key = inv.customer_name.strip().lower()
        cust_delays = delays_by_customer.get(cust_key)
        if cust_delays:
            expected_delay = int(round(sum(cust_delays) / len(cust_delays)))
        else:
            # Estimate delay from risk score when customer has no prior payment history
            expected_delay = max(0, int(round((inv.ai_risk_score or 20) / 10.0)) - 1) if global_delays == [] else default_global_delay

        due_dt = inv.due_date or now
        expected_dt = due_dt + timedelta(days=expected_delay)
        # If expected date is already in the past for an overdue invoice, assume collection attempt over next 7-21d based on risk
        if expected_dt < now:
            expected_dt = now + timedelta(days=max(5, int((inv.ai_risk_score or 30) / 4)))

        risk_score = int(inv.ai_risk_score or 0)
        # Collection probability decays gently with high delinquency risk
        collection_prob = round(max(0.45, min(0.99, 1.0 - (risk_score / 220.0))), 2)
        expected_amt = round(balance * collection_prob, 2)
        weighted_delay_sum += balance * expected_delay

        projections.append(
            OpenInvoiceProjection(
                invoiceId=inv.id,
                invoiceNumber=inv.invoice_number,
                customerName=inv.customer_name,
                status=inv.status,
                dueDate=due_dt.strftime("%Y-%m-%d"),
                expectedCollectionDate=expected_dt.strftime("%Y-%m-%d"),
                expectedDelayDays=expected_delay,
                balanceDue=balance,
                expectedCollectionAmount=expected_amt,
                collectionProbability=collection_prob,
                riskScore=risk_score,
            )
        )

    projections.sort(key=lambda x: x.expectedCollectionDate)

    # Compute Open Supplier Payables (Money Out) due by horizon
    open_payables = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.bill_type == "supplier_payable",
            models.Invoice.status.in_(["pending_approval", "draft", "sent", "unpaid", "partial", "overdue"]),
        )
        .all()
    )
    total_open_payables = 0.0
    payable_items: List[Tuple[str, float]] = []
    for sb in open_payables:
        bal = round(max(0.0, float(sb.total_amount or 0.0) - float(sb.amount_paid or 0.0)), 2)
        if bal > 0.01:
            total_open_payables += bal
            due_str = (sb.due_date or (now + timedelta(days=15))).strftime("%Y-%m-%d")
            payable_items.append((due_str, bal))

    # Compute trailing daily customer cash-inflow run-rate from recent settled sales/payments
    cutoff_30d = now - timedelta(days=30)
    recent_inflows = (
        db.query(models.Payment)
        .join(models.Invoice, models.Payment.invoice_id == models.Invoice.id)
        .filter(
            models.Payment.payment_date >= cutoff_30d,
            or_(
                models.Payment.transaction_direction == "inflow",
                models.Invoice.bill_type == "customer_receivable",
                models.Invoice.bill_type.is_(None),
            ),
        )
        .all()
    )
    inflow_30d_sum = sum(float(p.amount or 0.0) for p in recent_inflows)
    if inflow_30d_sum <= 0.01:
        inflow_30d_sum = sum(
            float(inv.amount_paid or 0.0)
            for inv in all_invoices
            if (inv.issue_date is None or inv.issue_date >= cutoff_30d)
        )
    daily_inflow_rate = inflow_30d_sum / 30.0 if inflow_30d_sum > 0 else 0.0

    buckets: List[CashFlowBucket] = []
    for horizon in (30, 60, 90):
        cutoff = now + timedelta(days=horizon)
        cutoff_str = cutoff.strftime("%Y-%m-%d")

        contracted_due = sum(p.balanceDue for p in projections if p.dueDate <= cutoff_str)
        in_horizon = [p for p in projections if p.expectedCollectionDate <= cutoff_str]
        expected_col = sum(p.expectedCollectionAmount for p in in_horizon)
        low_col = sum(p.expectedCollectionAmount * max(0.65, p.collectionProbability - 0.10) for p in in_horizon)
        high_col = sum(p.balanceDue for p in in_horizon)
        sup_due = sum(amt for due_s, amt in payable_items if due_s <= cutoff_str)
        proj_sales = round(expected_col + (daily_inflow_rate * horizon * 0.85), 2)

        buckets.append(
            CashFlowBucket(
                horizonDays=horizon,
                label=f"Next {horizon} Days",
                contractedDue=round(contracted_due, 2),
                expectedCollection=round(expected_col, 2),
                riskAdjustedLow=round(low_col, 2),
                riskAdjustedHigh=round(high_col, 2),
                projectedSalesInflow=proj_sales,
                supplierPayablesDue=round(sup_due, 2),
                invoiceCount=len(in_horizon),
            )
        )

    total_expected_90d = buckets[-1].expectedCollection if buckets else 0.0
    projected_baseline_90d = buckets[-1].projectedSalesInflow if buckets else 0.0
    weighted_avg_delay = round(weighted_delay_sum / total_open, 1) if total_open > 0 else 0.0

    return CashFlowForecastResponse(
        status="active",
        generatedAt=now.isoformat(),
        totalOpenReceivables=round(total_open, 2),
        totalOpenPayables=round(total_open_payables, 2),
        totalExpected90d=round(total_expected_90d, 2),
        projectedBaselineInflow90d=round(projected_baseline_90d, 2),
        weightedAvgDelayDays=weighted_avg_delay,
        buckets=buckets,
        projections=projections,
    )
