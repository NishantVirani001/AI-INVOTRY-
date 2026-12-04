import time
import uuid
from datetime import datetime, timedelta
from typing import List, Literal, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
from backend.database import get_db
import backend.models.core as models
from backend.auth_utils import get_optional_current_user

router = APIRouter(prefix="/api/billing", tags=["Billing & Invoicing"])

# ── Server-side cache (20s TTL) ──────────────────────────────────
_billing_cache = {}
_billing_cache_time = 0.0


def invalidate_billing_cache():
    global _billing_cache, _billing_cache_time
    _billing_cache = {}
    _billing_cache_time = 0.0
    try:
        from backend.routers.notifications import invalidate_notifications_cache
        invalidate_notifications_cache()
    except Exception:
        pass
    try:
        from backend.routers.dashboard import invalidate_dashboard_cache
        invalidate_dashboard_cache()
    except Exception:
        pass
    try:
        from backend.routers.reports import invalidate_reports_cache
        invalidate_reports_cache()
    except Exception:
        pass
    try:
        import backend.routers.orders as _orders_mod
        _orders_mod._sales_cache = {}
        _orders_mod._sales_cache_time = 0
    except Exception:
        pass


# ── Pydantic Schemas ─────────────────────────────────────────────

VALID_STATUSES = (
    "draft",
    "awaiting_delivery",
    "pending_approval",
    "unpaid",
    "sent",
    "partial",
    "paid",
    "overdue",
    "cancelled",
)
VALID_BILL_TYPES = ("customer_receivable", "supplier_payable")


class InvoiceItemInput(BaseModel):
    product_id: Optional[str] = None
    sku: Optional[str] = None
    description: Optional[str] = None
    quantity: int = Field(..., gt=0)
    unit_price: Optional[float] = Field(None, ge=0.0)


class InvoiceCreate(BaseModel):
    bill_type: Literal["customer_receivable", "supplier_payable"] = "customer_receivable"
    customer_id: Optional[str] = None
    customer_name: Optional[str] = None
    customer: Optional[str] = None
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    order_id: Optional[str] = None
    purchase_id: Optional[str] = None
    issue_date: Optional[datetime] = None
    due_date: Optional[datetime] = None
    due_days: int = Field(15, ge=0, le=365)
    tax_rate: float = Field(0.0, ge=0.0, le=100.0)
    discount_amount: float = Field(0.0, ge=0.0)
    status: Literal["draft", "sent"] = "sent"
    notes: Optional[str] = None
    items: List[InvoiceItemInput] = Field(..., min_length=1)


class InvoiceFromOrderRequest(BaseModel):
    due_days: int = Field(15, ge=0, le=365)
    tax_rate: float = Field(18.0, ge=0.0, le=100.0)
    discount_amount: float = Field(0.0, ge=0.0)
    status: Literal["draft", "sent"] = "sent"
    notes: Optional[str] = None


class BillFromPurchaseRequest(BaseModel):
    due_days: int = Field(15, ge=0, le=365)
    tax_rate: float = Field(0.0, ge=0.0, le=100.0)
    discount_amount: float = Field(0.0, ge=0.0)
    status: Literal["draft", "sent", "pending_approval"] = "sent"
    notes: Optional[str] = None


class PaymentCreate(BaseModel):
    amount: Optional[float] = Field(None, gt=0.0)
    payment_method: str = "bank_transfer"
    reference_number: Optional[str] = None
    payment_date: Optional[datetime] = None
    notes: Optional[str] = None


class InvoiceItemResponse(BaseModel):
    id: str
    productId: Optional[str] = None
    productName: str = ""
    sku: Optional[str] = None
    description: str
    quantity: int
    unitPrice: float
    taxRate: float = 0.0
    lineTotal: float


class PaymentResponse(BaseModel):
    id: str
    invoiceId: str
    amount: float
    transactionDirection: str = "inflow"
    paymentMethod: str
    referenceNumber: Optional[str] = None
    paymentDate: str
    notes: Optional[str] = None


class InvoiceResponse(BaseModel):
    id: str
    invoiceNumber: str
    receiptNumber: Optional[str] = None
    billType: str = "customer_receivable"
    direction: str = "inflow"
    partyName: str = ""
    orderId: Optional[str] = None
    orderInvoice: Optional[str] = None
    purchaseId: Optional[str] = None
    purchasePo: Optional[str] = None
    customerId: Optional[str] = None
    customerName: str
    supplierId: Optional[str] = None
    supplierName: Optional[str] = None
    issueDate: str
    dueDate: str
    subtotal: float
    taxRate: float
    taxAmount: float
    discountAmount: float
    totalAmount: float
    amountPaid: float
    balanceDue: float
    status: str
    paymentOption: str = "pay_now"
    deliveryStatus: Optional[str] = None
    isOverdue: bool
    daysOverdue: int
    aiRiskScore: int
    riskLabel: str = "Low"
    suggestedPaymentTerms: str = "Net-30 (Standard Open Credit)"
    riskFactors: List[str] = Field(default_factory=list)
    notes: Optional[str] = None
    items: List[InvoiceItemResponse] = Field(default_factory=list)
    payments: List[PaymentResponse] = Field(default_factory=list)


class ReceiptCompanyInfo(BaseModel):
    name: str = "StockPilot Inventory & Supply Chain"
    tagline: str = "Enterprise Operations, Fulfillment & Billing Ledger"
    address: str = "1000 Industrial Parkway, Suite 400, Denver, CO 80202"
    email: str = "billing@stockpilot.io"
    taxId: str = "GSTIN-27STOCKPILOT1Z"


class ReceiptPartyInfo(BaseModel):
    id: Optional[str] = None
    name: str
    roleLabel: str
    email: Optional[str] = None
    phone: Optional[str] = None
    referenceDoc: Optional[str] = None


class BillReceiptResponse(BaseModel):
    company: ReceiptCompanyInfo
    invoiceId: str
    invoiceNumber: str
    receiptNumber: str
    billType: str
    direction: str
    issueDate: str
    dueDate: str
    paymentDate: Optional[str] = None
    paymentMethod: Optional[str] = None
    paymentStatus: str  # PAID, PARTIAL, UNPAID, CANCELLED
    status: str
    party: ReceiptPartyInfo
    aiRiskScore: Optional[int] = None
    riskLabel: Optional[str] = None
    items: List[InvoiceItemResponse] = Field(default_factory=list)
    subtotal: float
    taxRate: float
    taxAmount: float
    discountAmount: float
    totalAmount: float
    amountPaid: float
    balanceDue: float
    payments: List[PaymentResponse] = Field(default_factory=list)
    notes: Optional[str] = None


class ShareEmailRequest(BaseModel):
    to_email: Optional[str] = None


class ShareEmailResponse(BaseModel):
    status: str = "ok"
    message: str
    recipientEmail: str
    invoiceNumber: str


class PayPurchaseAndBillRequest(BaseModel):
    payment_method: str = "bank_transfer"
    reference_number: Optional[str] = None
    notes: Optional[str] = None


class LedgerDailyPoint(BaseModel):
    day: str
    date: str
    moneyIn: float
    moneyOut: float


class LedgerSummaryResponse(BaseModel):
    totalReceivedFromCustomers: float
    pendingCustomerReceivables: float
    overdueCustomerReceivables: float
    customerInvoiceCount: int
    pendingCustomerCount: int
    totalSpentOnSuppliers: float
    pendingSupplierPayables: float
    overdueSupplierPayables: float
    supplierBillCount: int
    pendingSupplierCount: int
    netCashFlow: float
    projectedNetPosition: float
    totalTransactionsCount: int
    dailyCashflow: List[LedgerDailyPoint] = Field(default_factory=list)


class TransactionLedgerItemResponse(BaseModel):
    paymentId: str
    invoiceId: str
    invoiceNumber: str
    billType: str
    direction: str
    partyName: str
    referenceDoc: Optional[str] = None
    amount: float
    paymentMethod: str
    referenceNumber: Optional[str] = None
    paymentDate: str
    notes: Optional[str] = None
    invoiceStatus: str


class PaymentRecordResponse(BaseModel):
    status: str = "ok"
    message: str
    payment: PaymentResponse
    invoice: InvoiceResponse


class OverdueCheckResponse(BaseModel):
    status: str = "ok"
    newlyMarkedCount: int
    totalOverdueCount: int
    overdueInvoiceNumbers: List[str] = Field(default_factory=list)


# ── Helpers ──────────────────────────────────────────────────────

def _generate_invoice_number(db: Session, prefix: str = "BILL") -> str:
    start_num = 2000 if prefix == "PBILL" else 1000
    in_session = {
        getattr(obj, "invoice_number", None)
        for obj in getattr(db, "new", ())
        if isinstance(obj, models.Invoice)
    }
    seq = start_num + db.query(models.Invoice).count() + 1
    candidate = f"{prefix}-{seq}"
    while (
        candidate in in_session
        or db.query(models.Invoice).filter(models.Invoice.invoice_number == candidate).first()
    ):
        seq += 1
        candidate = f"{prefix}-{seq}"
    return candidate


def _generate_receipt_number(db: Session) -> str:
    year = datetime.utcnow().year
    in_session = {
        getattr(obj, "receipt_number", None)
        for obj in getattr(db, "new", ())
        if isinstance(obj, models.Invoice)
    }
    seq = 1000 + db.query(models.Invoice).filter(models.Invoice.receipt_number.isnot(None)).count() + 1
    candidate = f"RCP-{year}-{seq:04d}"
    while (
        candidate in in_session
        or db.query(models.Invoice).filter(models.Invoice.receipt_number == candidate).first()
    ):
        seq += 1
        candidate = f"RCP-{year}-{seq:04d}"
    return candidate


def _extract_item_name_and_sku(it: models.InvoiceItem) -> tuple[str, Optional[str]]:
    name = (getattr(it, "product_name", None) or "").strip()
    sku = (getattr(it, "sku", None) or "").strip() or None
    prod = getattr(it, "product", None)
    if not name and prod:
        name = prod.name
    if not sku and prod:
        sku = prod.sku
    desc = (it.description or "").strip()
    if not sku and "(" in desc and desc.endswith(")"):
        maybe_sku = desc[desc.rfind("(") + 1 : -1].strip()
        if maybe_sku and " " not in maybe_sku:
            sku = maybe_sku
            if not name:
                name = desc[:desc.rfind("(")].strip()
    if not name:
        name = desc or "Line Item"
    return name, sku


def compute_invoice_risk_score(inv: models.Invoice, db: Session, now: Optional[datetime] = None) -> int:
    """Delegates 0-100 payment delinquency risk scoring to billing_ai.score_invoice_risk."""
    from backend.services.billing_ai import score_invoice_risk
    return score_invoice_risk(inv, db, now=now).riskScore


def mark_overdue_invoices(db: Session) -> List[models.Invoice]:
    """
    Finds open ('sent', 'partial') invoices past due_date with balance remaining,
    transitions them to 'overdue', and updates their ai_risk_score.
    """
    now = datetime.utcnow()
    candidates = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.status.in_(["sent", "unpaid", "partial"]),
            models.Invoice.due_date < now,
        )
        .all()
    )

    updated: List[models.Invoice] = []
    for inv in candidates:
        balance = round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2)
        if balance > 0.01:
            inv.status = "overdue"
            inv.ai_risk_score = compute_invoice_risk_score(inv, db, now=now)
            updated.append(inv)

    if updated:
        db.commit()
        invalidate_billing_cache()

    return updated


def format_invoice(inv: models.Invoice, now: Optional[datetime] = None, db: Optional[Session] = None) -> InvoiceResponse:
    now = now or datetime.utcnow()
    total = round(float(inv.total_amount or 0.0), 2)
    paid = round(float(inv.amount_paid or 0.0), 2)
    balance = max(0.0, round(total - paid, 2))
    is_overdue = (
        inv.status == "overdue"
        or (inv.status in ("sent", "unpaid", "partial") and inv.due_date is not None and inv.due_date < now and balance > 0.01)
    )
    days_overdue = max(0, (now - inv.due_date).days) if (is_overdue and inv.due_date) else 0

    risk_score = int(inv.ai_risk_score or 0)
    if db is not None:
        from backend.services.billing_ai import score_invoice_risk
        risk_eval = score_invoice_risk(inv, db, now=now)
        risk_score = risk_eval.riskScore
        risk_label = risk_eval.riskLabel
        suggested_terms = risk_eval.suggestedPaymentTerms
        risk_factors = risk_eval.factors
    else:
        if inv.status in ("paid", "cancelled"):
            risk_label = "Low"
            suggested_terms = "Settled / Closed"
            risk_factors = []
        elif risk_score >= 70:
            risk_label = "High"
            suggested_terms = "50% Upfront Deposit + Net-7 on Balance"
            risk_factors = []
        elif risk_score >= 35:
            risk_label = "Medium"
            suggested_terms = "Net-15 (2% Early-Pay Discount within 5 Days)"
            risk_factors = []
        else:
            risk_label = "Low"
            suggested_terms = "Net-30 (Standard Open Credit)"
            risk_factors = []

    items_out = []
    inv_tax = round(float(inv.tax_rate or 0.0), 2)
    for it in (inv.items or []):
        p_name, p_sku = _extract_item_name_and_sku(it)
        items_out.append(
            InvoiceItemResponse(
                id=it.id,
                productId=it.product_id,
                productName=p_name,
                sku=p_sku,
                description=it.description,
                quantity=int(it.quantity or 0),
                unitPrice=round(float(it.unit_price or 0.0), 2),
                taxRate=round(float(getattr(it, "tax_rate", None) if getattr(it, "tax_rate", None) is not None else inv_tax), 2),
                lineTotal=round(float(it.line_total or 0.0), 2),
            )
        )

    b_type = inv.bill_type or "customer_receivable"
    direction = "outflow" if b_type == "supplier_payable" else "inflow"
    party_name = inv.customer_name or (inv.supplier.name if inv.supplier else (inv.customer.name if inv.customer else "Unknown"))

    payments_out = [
        PaymentResponse(
            id=pmt.id,
            invoiceId=pmt.invoice_id,
            amount=round(float(pmt.amount or 0.0), 2),
            transactionDirection=pmt.transaction_direction or direction,
            paymentMethod=pmt.payment_method or "bank_transfer",
            referenceNumber=pmt.reference_number,
            paymentDate=pmt.payment_date.strftime("%Y-%m-%d %H:%M") if pmt.payment_date else "",
            notes=pmt.notes,
        )
        for pmt in sorted((inv.payments or []), key=lambda x: x.payment_date or datetime.min, reverse=True)
    ]

    return InvoiceResponse(
        id=inv.id,
        invoiceNumber=inv.invoice_number,
        receiptNumber=getattr(inv, "receipt_number", None),
        billType=b_type,
        direction=direction,
        partyName=party_name,
        orderId=inv.order_id,
        orderInvoice=inv.order.invoice if inv.order else None,
        purchaseId=inv.purchase_id,
        purchasePo=inv.purchase_order.po_number if inv.purchase_order else None,
        customerId=inv.customer_id,
        customerName=party_name,
        supplierId=inv.supplier_id,
        supplierName=inv.supplier.name if inv.supplier else (party_name if b_type == "supplier_payable" else None),
        issueDate=inv.issue_date.strftime("%Y-%m-%d") if inv.issue_date else "",
        dueDate=inv.due_date.strftime("%Y-%m-%d") if inv.due_date else "",
        subtotal=round(float(inv.subtotal or 0.0), 2),
        taxRate=round(float(inv.tax_rate or 0.0), 2),
        taxAmount=round(float(inv.tax_amount or 0.0), 2),
        discountAmount=round(float(inv.discount_amount or 0.0), 2),
        totalAmount=total,
        amountPaid=paid,
        balanceDue=balance,
        status=inv.status,
        paymentOption=getattr(inv, "payment_option", None) or "pay_now",
        deliveryStatus=getattr(inv.order, "delivery_status", None) if inv.order else None,
        isOverdue=is_overdue,
        daysOverdue=days_overdue,
        aiRiskScore=risk_score,
        riskLabel=risk_label,
        suggestedPaymentTerms=suggested_terms,
        riskFactors=risk_factors,
        notes=inv.notes,
        items=items_out,
        payments=payments_out,
    )


def _resolve_customer(db: Session, customer_id: Optional[str], customer_name: Optional[str]) -> tuple[Optional[models.Customer], str]:
    cust = None
    if customer_id:
        cust = db.query(models.Customer).filter(models.Customer.id == customer_id).first()
    if not cust and customer_name:
        cust = db.query(models.Customer).filter(models.Customer.name.ilike(customer_name.strip())).first()
    resolved_name = cust.name if cust else (customer_name.strip() if customer_name else "")
    if not resolved_name:
        raise HTTPException(status_code=400, detail="Customer ID or customer name is required.")
    return cust, resolved_name


def _resolve_supplier(db: Session, supplier_id: Optional[str], supplier_name: Optional[str]) -> tuple[Optional[models.Supplier], str]:
    sup = None
    if supplier_id:
        sup = db.query(models.Supplier).filter(models.Supplier.id == supplier_id).first()
    if not sup and supplier_name:
        sup = db.query(models.Supplier).filter(models.Supplier.name.ilike(supplier_name.strip())).first()
    resolved_name = sup.name if sup else (supplier_name.strip() if supplier_name else "")
    if not resolved_name:
        raise HTTPException(status_code=400, detail="Supplier ID or supplier name is required.")
    return sup, resolved_name


def _get_invoice_or_404(invoice_id: str, db: Session) -> models.Invoice:
    inv = (
        db.query(models.Invoice)
        .options(
            joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
            joinedload(models.Invoice.payments),
            joinedload(models.Invoice.customer),
            joinedload(models.Invoice.supplier),
            joinedload(models.Invoice.order),
            joinedload(models.Invoice.purchase_order),
        )
        .filter((models.Invoice.id == invoice_id) | (models.Invoice.invoice_number == invoice_id))
        .first()
    )
    if not inv:
        raise HTTPException(status_code=404, detail=f"Invoice '{invoice_id}' not found.")
    return inv


def build_bill_receipt_response(inv: models.Invoice, db: Session) -> BillReceiptResponse:
    formatted = format_invoice(inv, db=db)
    is_supplier = formatted.billType == "supplier_payable"
    latest_pmt = formatted.payments[0] if formatted.payments else None

    if formatted.status == "cancelled":
        pay_status = "CANCELLED"
    elif formatted.balanceDue <= 0.01 or formatted.status == "paid":
        pay_status = "PAID"
    elif formatted.amountPaid > 0.01 or formatted.status == "partial":
        pay_status = "PARTIAL"
    else:
        pay_status = "UNPAID"

    rcp_num = formatted.receiptNumber or f"RCP-2026-{formatted.invoiceNumber.replace('-', '')[-4:].upper()}"

    if is_supplier:
        party = ReceiptPartyInfo(
            id=formatted.supplierId,
            name=formatted.partyName,
            roleLabel="Supplier",
            email=inv.supplier.email if inv.supplier else None,
            phone=inv.supplier.phone if inv.supplier else None,
            referenceDoc=formatted.purchasePo,
        )
    else:
        party = ReceiptPartyInfo(
            id=formatted.customerId,
            name=formatted.partyName,
            roleLabel="Customer",
            email=inv.customer.email if inv.customer else None,
            phone=inv.customer.phone if inv.customer else None,
            referenceDoc=formatted.orderInvoice,
        )

    return BillReceiptResponse(
        company=ReceiptCompanyInfo(),
        invoiceId=formatted.id,
        invoiceNumber=formatted.invoiceNumber,
        receiptNumber=rcp_num,
        billType=formatted.billType,
        direction=formatted.direction,
        issueDate=formatted.issueDate,
        dueDate=formatted.dueDate,
        paymentDate=latest_pmt.paymentDate if latest_pmt else None,
        paymentMethod=latest_pmt.paymentMethod if latest_pmt else None,
        paymentStatus=pay_status,
        status=formatted.status,
        party=party,
        aiRiskScore=None if is_supplier else formatted.aiRiskScore,
        riskLabel=None if is_supplier else formatted.riskLabel,
        items=formatted.items,
        subtotal=formatted.subtotal,
        taxRate=formatted.taxRate,
        taxAmount=formatted.taxAmount,
        discountAmount=formatted.discountAmount,
        totalAmount=formatted.totalAmount,
        amountPaid=formatted.amountPaid,
        balanceDue=formatted.balanceDue,
        payments=formatted.payments,
        notes=formatted.notes,
    )


def create_supplier_bill_from_purchase(
    po: models.PurchaseOrder,
    db: Session,
    opts: Optional[BillFromPurchaseRequest] = None,
    auto_commit: bool = True,
) -> models.Invoice:
    """Create a supplier_payable Invoice linked to a PurchaseOrder with full itemized lines & receipt #."""
    opts = opts or BillFromPurchaseRequest()
    sup = po.supplier
    if not sup and po.supplier_id:
        sup = db.query(models.Supplier).filter(models.Supplier.id == po.supplier_id).first()
    sup_name = sup.name if sup else "Direct Supplier"

    now = datetime.utcnow()
    issue_dt = now
    due_dt = issue_dt + timedelta(days=opts.due_days)

    bill_id = f"sbill_{uuid.uuid4().hex[:8]}"
    bill_num = _generate_invoice_number(db, prefix="PBILL")
    rcp_num = _generate_receipt_number(db)

    items_to_add: List[models.InvoiceItem] = []
    subtotal = 0.0
    tax_r = float(opts.tax_rate or 0.0)
    if po.items:
        for pi in po.items:
            prod = pi.product or (
                db.query(models.Product).filter(models.Product.id == pi.product_id).first()
                if pi.product_id
                else None
            )
            p_name = prod.name if prod else f"PO {po.po_number} Stock Item"
            p_sku = prod.sku if prod else None
            desc = f"{p_name} ({p_sku})" if p_sku else p_name
            qty = int(pi.quantity or 1)
            unit_c = float(pi.cost or (prod.cost if prod else 0.0) or 0.0)
            line_tot = round(qty * unit_c, 2)
            subtotal += line_tot
            items_to_add.append(
                models.InvoiceItem(
                    id=f"sbii_{uuid.uuid4().hex[:8]}",
                    invoice_id=bill_id,
                    product_id=pi.product_id,
                    product_name=p_name,
                    sku=p_sku,
                    description=desc,
                    quantity=qty,
                    unit_price=unit_c,
                    tax_rate=tax_r,
                    line_total=line_tot,
                )
            )
    else:
        subtotal = round(float(po.total or 0.0), 2)
        items_to_add.append(
            models.InvoiceItem(
                id=f"sbii_{uuid.uuid4().hex[:8]}",
                invoice_id=bill_id,
                product_id=None,
                product_name=f"Stock Procurement ({po.po_number})",
                sku=None,
                description=f"Stock Procurement for {po.po_number}",
                quantity=1,
                unit_price=subtotal,
                tax_rate=tax_r,
                line_total=subtotal,
            )
        )

    subtotal = round(subtotal, 2)
    discount = min(subtotal, round(float(opts.discount_amount or 0.0), 2))
    taxable = max(0.0, subtotal - discount)
    tax_amt = round(taxable * (tax_r / 100.0), 2)
    total_amt = round(taxable + tax_amt, 2)

    new_bill = models.Invoice(
        id=bill_id,
        invoice_number=bill_num,
        receipt_number=rcp_num,
        bill_type="supplier_payable",
        purchase_id=po.id,
        supplier_id=sup.id if sup else None,
        customer_name=sup_name,
        issue_date=issue_dt,
        due_date=due_dt,
        subtotal=subtotal,
        tax_rate=tax_r,
        tax_amount=tax_amt,
        discount_amount=discount,
        total_amount=total_amt,
        amount_paid=0.0,
        balance_due=total_amt,
        status=opts.status,
        notes=opts.notes or f"Supplier payable bill for Purchase Order {po.po_number}",
        created_at=now,
    )
    new_bill.ai_risk_score = compute_invoice_risk_score(new_bill, db, now=now)

    db.add(new_bill)
    db.add_all(items_to_add)
    if auto_commit:
        db.commit()
        invalidate_billing_cache()
    return new_bill


def _resolve_or_create_customer_for_order(db: Session, order: models.Order) -> tuple[Optional[models.Customer], str]:
    raw_name = (order.customer or "Customer").strip() or "Customer"
    cust = db.query(models.Customer).filter(models.Customer.name.ilike(raw_name)).first()
    if not cust:
        cust = db.query(models.Customer).filter(models.Customer.email.ilike(raw_name)).first()
    if not cust:
        slug = "".join(ch for ch in raw_name.lower() if ch.isalnum()) or "customer"
        cust = models.Customer(
            id=f"cu_{uuid.uuid4().hex[:8]}",
            name=raw_name,
            email=f"{slug}_{uuid.uuid4().hex[:4]}@client.local",
            phone="",
            total_orders=0,
            total_spent=0.0,
        )
        db.add(cust)
        db.flush()
    return cust, cust.name


def ensure_invoice_for_order(
    order: models.Order,
    db: Session,
    tax_rate: float = 0.0,
    discount_amount: float = 0.0,
    due_days: int = 15,
    status_val: str = "sent",
    notes: Optional[str] = None,
    auto_commit: bool = True,
) -> models.Invoice:
    """
    Idempotently returns an existing active customer_receivable Invoice for `order`,
    or creates one with full InvoiceItem rows from the Order.
    """
    existing = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.order_id == order.id,
            models.Invoice.status != "cancelled",
            or_(
                models.Invoice.bill_type == "customer_receivable",
                models.Invoice.bill_type.is_(None),
            ),
        )
        .first()
    )
    if existing:
        return existing
    for staged in getattr(db, "new", ()):
        if (
            isinstance(staged, models.Invoice)
            and staged.order_id == order.id
            and staged.status != "cancelled"
            and (staged.bill_type in (None, "customer_receivable"))
        ):
            return staged

    cust, cust_name = _resolve_or_create_customer_for_order(db, order)
    now = datetime.utcnow()
    issue_dt = now
    due_dt = issue_dt + timedelta(days=due_days)

    inv_id = f"bill_{uuid.uuid4().hex[:8]}"
    inv_num = _generate_invoice_number(db, prefix="BILL")
    rcp_num = _generate_receipt_number(db)

    items_to_add: List[models.InvoiceItem] = []
    subtotal = 0.0
    tax_r = float(tax_rate or 0.0)

    order_items = list(order.items or [])
    if not order_items:
        order_items = (
            db.query(models.OrderItem)
            .options(joinedload(models.OrderItem.product))
            .filter(models.OrderItem.order_id == order.id)
            .all()
        )

    if order_items:
        for oi in order_items:
            prod = oi.product or (
                db.query(models.Product).filter(models.Product.id == oi.product_id).first()
                if oi.product_id
                else None
            )
            p_name = prod.name if prod else f"Order {order.invoice} Item"
            p_sku = prod.sku if prod else None
            desc = f"{p_name} ({p_sku})" if p_sku else p_name
            qty = int(oi.quantity or 1)
            unit_p = float(oi.price or 0.0)
            line_tot = round(qty * unit_p, 2)
            subtotal += line_tot
            items_to_add.append(
                models.InvoiceItem(
                    id=f"bii_{uuid.uuid4().hex[:8]}",
                    invoice_id=inv_id,
                    product_id=oi.product_id,
                    product_name=p_name,
                    sku=p_sku,
                    description=desc,
                    quantity=qty,
                    unit_price=unit_p,
                    tax_rate=tax_r,
                    line_total=line_tot,
                )
            )
    else:
        subtotal = round(float(order.total or 0.0), 2)
        items_to_add.append(
            models.InvoiceItem(
                id=f"bii_{uuid.uuid4().hex[:8]}",
                invoice_id=inv_id,
                product_id=None,
                product_name=f"Fulfillment for Order {order.invoice}",
                sku=None,
                description=f"Fulfillment for Order {order.invoice}",
                quantity=1,
                unit_price=subtotal,
                tax_rate=tax_r,
                line_total=subtotal,
            )
        )

    subtotal = round(subtotal, 2)
    discount = min(subtotal, round(float(discount_amount or 0.0), 2))
    taxable = max(0.0, subtotal - discount)
    tax_amt = round(taxable * (tax_r / 100.0), 2)
    total_amt = round(taxable + tax_amt, 2)

    pay_opt = getattr(order, "payment_option", None) or "pay_now"
    deliv_st = getattr(order, "delivery_status", None) or "pending"
    effective_status = status_val
    effective_notes = notes
    if pay_opt == "pay_on_delivery" and deliv_st != "delivered" and status_val in ("sent", "unpaid"):
        effective_status = "awaiting_delivery"
        effective_notes = notes or f"Payable upon receiving product (Order {order.invoice})"
    elif status_val == "sent" and deliv_st == "delivered":
        effective_status = "unpaid"

    new_inv = models.Invoice(
        id=inv_id,
        invoice_number=inv_num,
        receipt_number=rcp_num,
        bill_type="customer_receivable",
        order_id=order.id,
        customer_id=cust.id if cust else None,
        customer_name=cust_name,
        issue_date=issue_dt,
        due_date=due_dt,
        subtotal=subtotal,
        tax_rate=tax_r,
        tax_amount=tax_amt,
        discount_amount=discount,
        total_amount=total_amt,
        amount_paid=0.0,
        balance_due=total_amt,
        status=effective_status,
        payment_option=pay_opt,
        notes=effective_notes or f"Generated from Sales Order {order.invoice}",
        created_at=now,
    )
    new_inv.ai_risk_score = compute_invoice_risk_score(new_inv, db, now=now)

    db.add(new_inv)
    db.add_all(items_to_add)
    if auto_commit:
        db.commit()
        invalidate_billing_cache()
    return new_inv


def _customer_owns_invoice(inv: models.Invoice, user: models.User, db: Session) -> bool:
    if (inv.bill_type or "customer_receivable") == "supplier_payable":
        return False
    u_name = (user.name or "").strip().lower()
    u_email = (user.email or "").strip().lower()
    inv_cust_name = (inv.customer_name or "").strip().lower()
    if u_name and (inv_cust_name == u_name or u_name in inv_cust_name):
        return True
    if u_email and inv_cust_name == u_email:
        return True
    if inv.customer and inv.customer.email and inv.customer.email.strip().lower() == u_email:
        return True
    cust = (
        db.query(models.Customer)
        .filter(
            (models.Customer.email.ilike(user.email))
            | (models.Customer.name.ilike(user.name))
        )
        .first()
    )
    if cust and inv.customer_id and cust.id == inv.customer_id:
        return True
    return False


def _ensure_invoice_access(inv: models.Invoice, current_user: Optional[models.User], db: Session) -> None:
    if current_user and current_user.role == "Customer":
        if not _customer_owns_invoice(inv, current_user, db):
            raise HTTPException(
                status_code=403,
                detail="Access denied: You can only view or pay invoices belonging to your account.",
            )


# ── Endpoints ────────────────────────────────────────────────────

@router.get("/ledger-summary", response_model=LedgerSummaryResponse)
def get_ledger_summary(db: Session = Depends(get_db)):
    """Unified Money In (Customer Receivables) vs Money Out (Supplier Payables) summary."""
    mark_overdue_invoices(db)

    invoices = (
        db.query(models.Invoice)
        .filter(models.Invoice.status != "cancelled")
        .all()
    )

    cust_received = 0.0
    cust_pending = 0.0
    cust_overdue = 0.0
    cust_count = 0
    cust_pending_count = 0

    sup_spent = 0.0
    sup_pending = 0.0
    sup_overdue = 0.0
    sup_count = 0
    sup_pending_count = 0

    for inv in invoices:
        b_type = inv.bill_type or "customer_receivable"
        total = round(float(inv.total_amount or 0.0), 2)
        paid = round(float(inv.amount_paid or 0.0), 2)
        balance = max(0.0, round(total - paid, 2))

        if b_type == "supplier_payable":
            sup_count += 1
            sup_spent += paid
            sup_pending += balance
            if balance > 0.01:
                sup_pending_count += 1
            if inv.status == "overdue":
                sup_overdue += balance
        else:
            cust_count += 1
            cust_received += paid
            cust_pending += balance
            if balance > 0.01:
                cust_pending_count += 1
            if inv.status == "overdue":
                cust_overdue += balance

    tx_count = db.query(models.Payment).count()
    net_cash = round(cust_received - sup_spent, 2)
    projected_net = round((cust_received + cust_pending) - (sup_spent + sup_pending), 2)

    # 7-day daily moneyIn vs moneyOut time-series grouped by Payment.payment_date
    today = datetime.utcnow().date()
    start_dt = datetime.combine(today - timedelta(days=6), datetime.min.time())
    recent_payments = (
        db.query(models.Payment)
        .options(joinedload(models.Payment.invoice))
        .filter(models.Payment.payment_date >= start_dt)
        .all()
    )
    daily_cashflow: List[LedgerDailyPoint] = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        d_str = d.strftime("%Y-%m-%d")
        d_in = 0.0
        d_out = 0.0
        for pmt in recent_payments:
            if not pmt.payment_date:
                continue
            if pmt.payment_date.date() != d:
                continue
            b_t = (pmt.invoice.bill_type if pmt.invoice else None) or "customer_receivable"
            is_out = (pmt.transaction_direction == "outflow") or (b_t == "supplier_payable")
            if is_out:
                d_out += float(pmt.amount or 0.0)
            else:
                d_in += float(pmt.amount or 0.0)
        daily_cashflow.append(
            LedgerDailyPoint(
                day=d.strftime("%a"),
                date=d.strftime("%b %d"),
                moneyIn=round(d_in, 2),
                moneyOut=round(d_out, 2),
            )
        )

    return LedgerSummaryResponse(
        totalReceivedFromCustomers=round(cust_received, 2),
        pendingCustomerReceivables=round(cust_pending, 2),
        overdueCustomerReceivables=round(cust_overdue, 2),
        customerInvoiceCount=cust_count,
        pendingCustomerCount=cust_pending_count,
        totalSpentOnSuppliers=round(sup_spent, 2),
        pendingSupplierPayables=round(sup_pending, 2),
        overdueSupplierPayables=round(sup_overdue, 2),
        supplierBillCount=sup_count,
        pendingSupplierCount=sup_pending_count,
        netCashFlow=net_cash,
        projectedNetPosition=projected_net,
        totalTransactionsCount=tx_count,
        dailyCashflow=daily_cashflow,
    )


@router.get("/transactions", response_model=List[TransactionLedgerItemResponse])
def list_transactions(
    direction: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    """Chronological combined cash ledger of incoming customer payments and outgoing supplier payments."""
    q = (
        db.query(models.Payment)
        .join(models.Invoice, models.Payment.invoice_id == models.Invoice.id)
        .options(
            joinedload(models.Payment.invoice).joinedload(models.Invoice.order),
            joinedload(models.Payment.invoice).joinedload(models.Invoice.purchase_order),
        )
    )

    dir_clean = (direction or "").strip().lower()
    if dir_clean in ("inflow", "in"):
        q = q.filter(
            or_(
                models.Payment.transaction_direction == "inflow",
                models.Invoice.bill_type == "customer_receivable",
                models.Invoice.bill_type.is_(None),
            )
        )
    elif dir_clean in ("outflow", "out"):
        q = q.filter(
            or_(
                models.Payment.transaction_direction == "outflow",
                models.Invoice.bill_type == "supplier_payable",
            )
        )

    rows = q.order_by(models.Payment.payment_date.desc()).limit(limit).all()
    out: List[TransactionLedgerItemResponse] = []
    for pmt in rows:
        inv = pmt.invoice
        b_type = (inv.bill_type if inv else None) or "customer_receivable"
        tx_dir = pmt.transaction_direction or ("outflow" if b_type == "supplier_payable" else "inflow")
        ref_doc = None
        if inv:
            if b_type == "supplier_payable" and inv.purchase_order:
                ref_doc = inv.purchase_order.po_number
            elif inv.order:
                ref_doc = inv.order.invoice

        out.append(
            TransactionLedgerItemResponse(
                paymentId=pmt.id,
                invoiceId=pmt.invoice_id,
                invoiceNumber=inv.invoice_number if inv else "",
                billType=b_type,
                direction=tx_dir,
                partyName=inv.customer_name if inv else "Unknown",
                referenceDoc=ref_doc,
                amount=round(float(pmt.amount or 0.0), 2),
                paymentMethod=pmt.payment_method or "bank_transfer",
                referenceNumber=pmt.reference_number,
                paymentDate=pmt.payment_date.strftime("%Y-%m-%d %H:%M") if pmt.payment_date else "",
                notes=pmt.notes,
                invoiceStatus=inv.status if inv else "paid",
            )
        )
    return out


@router.get("/my-invoices", response_model=List[InvoiceResponse])
def get_my_customer_invoices(
    customer: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """
    Customer-facing Billing & Payments endpoint.
    Automatically ensures invoices exist for Accepted/Completed orders belonging to the
    logged-in customer (or matching `customer` param), and returns only their receivables.
    """
    mark_overdue_invoices(db)

    match_terms: List[str] = []
    cust_ids: List[str] = []

    if current_user and current_user.name:
        match_terms.append(current_user.name.strip())
    if current_user and current_user.email:
        match_terms.append(current_user.email.strip())
    if customer and customer.strip():
        match_terms.append(customer.strip())

    # Deduplicate match terms preserving order
    seen_t = set()
    clean_terms = []
    for t in match_terms:
        low = t.lower()
        if low and low not in seen_t:
            seen_t.add(low)
            clean_terms.append(t)

    if not clean_terms:
        return []

    cust_filters = []
    for t in clean_terms:
        cust_filters.append(models.Customer.name.ilike(t))
        cust_filters.append(models.Customer.email.ilike(t))
    matched_custs = db.query(models.Customer).filter(or_(*cust_filters)).all()
    cust_ids = [c.id for c in matched_custs]
    for c in matched_custs:
        if c.name and c.name.lower() not in seen_t:
            clean_terms.append(c.name)
            seen_t.add(c.name.lower())

    # Backfill invoices for any Accepted/Completed orders belonging to this customer that lack an invoice
    ord_filters = [models.Order.customer.ilike(f"%{t}%") for t in clean_terms]
    cust_orders = (
        db.query(models.Order)
        .options(joinedload(models.Order.items).joinedload(models.OrderItem.product))
        .filter(
            models.Order.status.in_(["Accepted", "delivered", "Completed"]),
            or_(*ord_filters),
        )
        .all()
    )
    created_any = False
    for o in cust_orders:
        has_inv = (
            db.query(models.Invoice.id)
            .filter(
                models.Invoice.order_id == o.id,
                models.Invoice.status != "cancelled",
                or_(
                    models.Invoice.bill_type == "customer_receivable",
                    models.Invoice.bill_type.is_(None),
                ),
            )
            .first()
        )
        if not has_inv:
            ensure_invoice_for_order(o, db, tax_rate=0.0, auto_commit=False)
            created_any = True
    if created_any:
        db.commit()
        invalidate_billing_cache()

    inv_filters = [models.Invoice.customer_name.ilike(f"%{t}%") for t in clean_terms]
    if cust_ids:
        inv_filters.append(models.Invoice.customer_id.in_(cust_ids))

    invoices = (
        db.query(models.Invoice)
        .options(
            joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
            joinedload(models.Invoice.payments),
            joinedload(models.Invoice.customer),
            joinedload(models.Invoice.order),
        )
        .filter(
            models.Invoice.status != "cancelled",
            or_(
                models.Invoice.bill_type == "customer_receivable",
                models.Invoice.bill_type.is_(None),
            ),
            or_(*inv_filters),
        )
        .order_by(models.Invoice.issue_date.desc())
        .all()
    )
    return [format_invoice(inv, db=db) for inv in invoices]


@router.get("/invoices", response_model=List[InvoiceResponse])
def list_invoices(
    status_filter: Optional[str] = Query(None, alias="status"),
    bill_type: Optional[str] = Query(None, alias="bill_type"),
    purchase_id: Optional[str] = Query(None, alias="purchase_id"),
    customer: Optional[str] = Query(None),
    overdue: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    if current_user and current_user.role == "Customer":
        rows = get_my_customer_invoices(customer=customer, db=db, current_user=current_user)
        if status_filter and status_filter.lower() != "all":
            sf = status_filter.strip().lower()
            rows = [r for r in rows if r.status == sf]
        if overdue is True:
            rows = [r for r in rows if r.status == "overdue"]
        elif overdue is False:
            rows = [r for r in rows if r.status != "overdue"]
        return rows

    global _billing_cache, _billing_cache_time
    mark_overdue_invoices(db)

    now_ts = time.time()
    cache_key = f"{(bill_type or '').lower()}:{(purchase_id or '').lower()}:{(status_filter or '').lower()}:{(customer or '').lower()}:{overdue}"
    if (now_ts - _billing_cache_time) < 20.0 and cache_key in _billing_cache:
        return _billing_cache[cache_key]

    query = db.query(models.Invoice).options(
        joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
        joinedload(models.Invoice.payments),
        joinedload(models.Invoice.customer),
        joinedload(models.Invoice.supplier),
        joinedload(models.Invoice.order),
        joinedload(models.Invoice.purchase_order),
    )

    if purchase_id:
        query = query.filter(models.Invoice.purchase_id == purchase_id.strip())

    if bill_type and bill_type.lower() != "all":
        bt = bill_type.strip().lower()
        if bt == "customer_receivable":
            query = query.filter(
                or_(
                    models.Invoice.bill_type == "customer_receivable",
                    models.Invoice.bill_type.is_(None),
                )
            )
        elif bt == "supplier_payable":
            query = query.filter(models.Invoice.bill_type == "supplier_payable")

    if status_filter and status_filter.lower() != "all":
        query = query.filter(models.Invoice.status == status_filter.strip().lower())

    if customer:
        c_term = customer.strip()
        query = query.filter(
            (models.Invoice.customer_id == c_term)
            | (models.Invoice.supplier_id == c_term)
            | (models.Invoice.customer_name.ilike(f"%{c_term}%"))
        )

    if overdue is True:
        query = query.filter(models.Invoice.status == "overdue")
    elif overdue is False:
        query = query.filter(models.Invoice.status != "overdue")

    invoices = query.order_by(models.Invoice.issue_date.desc()).all()
    formatted = [format_invoice(inv, db=db) for inv in invoices]

    _billing_cache[cache_key] = formatted
    _billing_cache_time = now_ts
    return formatted


@router.get("/invoices/{invoice_id}", response_model=InvoiceResponse)
def get_invoice(
    invoice_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    mark_overdue_invoices(db)
    inv = _get_invoice_or_404(invoice_id, db)
    _ensure_invoice_access(inv, current_user, db)
    return format_invoice(inv, db=db)


@router.get("/invoices/{invoice_id}/receipt", response_model=BillReceiptResponse)
def get_invoice_receipt(
    invoice_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """Full structured itemized bill & payment receipt payload for printing/sharing."""
    mark_overdue_invoices(db)
    inv = _get_invoice_or_404(invoice_id, db)
    _ensure_invoice_access(inv, current_user, db)
    if not inv.receipt_number:
        inv.receipt_number = _generate_receipt_number(db)
        db.commit()
        inv = _get_invoice_or_404(inv.id, db)
    return build_bill_receipt_response(inv, db)


@router.post("/invoices/{invoice_id}/share-email", response_model=ShareEmailResponse)
def share_invoice_via_email(
    invoice_id: str,
    background_tasks: BackgroundTasks,
    payload: Optional[ShareEmailRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """Email the formatted HTML itemized invoice/receipt in the background."""
    from backend.services.email_service import send_invoice_receipt_email

    inv = _get_invoice_or_404(invoice_id, db)
    _ensure_invoice_access(inv, current_user, db)
    if not inv.receipt_number:
        inv.receipt_number = _generate_receipt_number(db)
        db.commit()
        inv = _get_invoice_or_404(inv.id, db)

    receipt = build_bill_receipt_response(inv, db)
    recipient = (payload.to_email.strip() if (payload and payload.to_email) else "") or (receipt.party.email or "")
    if not recipient or "@" not in recipient:
        raise HTTPException(
            status_code=400,
            detail=f"No valid email address on file for {receipt.party.name}. Please provide a recipient email.",
        )

    background_tasks.add_task(send_invoice_receipt_email, recipient, receipt.model_dump())
    return ShareEmailResponse(
        status="ok",
        message=f"Itemized receipt for {receipt.invoiceNumber} queued for email delivery to {recipient}.",
        recipientEmail=recipient,
        invoiceNumber=receipt.invoiceNumber,
    )


@router.post("/invoices/from-order/{order_id}", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
def generate_invoice_from_order(
    order_id: str,
    payload: Optional[InvoiceFromOrderRequest] = None,
    db: Session = Depends(get_db),
):
    order = (
        db.query(models.Order)
        .options(joinedload(models.Order.items).joinedload(models.OrderItem.product))
        .filter((models.Order.id == order_id) | (models.Order.invoice == order_id))
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail=f"Order '{order_id}' not found.")

    if order.status in ("Rejected", "Refunded"):
        raise HTTPException(status_code=400, detail=f"Cannot generate invoice for a {order.status} order.")

    existing_active = (
        db.query(models.Invoice)
        .filter(models.Invoice.order_id == order.id, models.Invoice.status != "cancelled")
        .first()
    )
    if existing_active:
        raise HTTPException(
            status_code=400,
            detail=f"An active invoice ({existing_active.invoice_number}) already exists for order {order.invoice}.",
        )

    opts = payload or InvoiceFromOrderRequest()
    cust, cust_name = _resolve_customer(db, None, order.customer)

    now = datetime.utcnow()
    issue_dt = now
    due_dt = issue_dt + timedelta(days=opts.due_days)

    inv_id = f"bill_{uuid.uuid4().hex[:8]}"
    inv_num = _generate_invoice_number(db)

    items_to_add: List[models.InvoiceItem] = []
    subtotal = 0.0
    if order.items:
        for oi in order.items:
            prod = oi.product
            p_name = prod.name if prod else f"Order {order.invoice} Item"
            p_sku = prod.sku if prod else None
            desc = f"{p_name} ({p_sku})" if p_sku else p_name
            qty = int(oi.quantity or 1)
            unit_p = float(oi.price or 0.0)
            line_tot = round(qty * unit_p, 2)
            subtotal += line_tot
            items_to_add.append(
                models.InvoiceItem(
                    id=f"bii_{uuid.uuid4().hex[:8]}",
                    invoice_id=inv_id,
                    product_id=oi.product_id,
                    product_name=p_name,
                    sku=p_sku,
                    description=desc,
                    quantity=qty,
                    unit_price=unit_p,
                    tax_rate=float(opts.tax_rate or 0.0),
                    line_total=line_tot,
                )
            )
    else:
        subtotal = round(float(order.total or 0.0), 2)
        items_to_add.append(
            models.InvoiceItem(
                id=f"bii_{uuid.uuid4().hex[:8]}",
                invoice_id=inv_id,
                product_id=None,
                product_name=f"Fulfillment for Order {order.invoice}",
                sku=None,
                description=f"Fulfillment for Order {order.invoice}",
                quantity=1,
                unit_price=subtotal,
                tax_rate=float(opts.tax_rate or 0.0),
                line_total=subtotal,
            )
        )

    subtotal = round(subtotal, 2)
    discount = min(subtotal, round(float(opts.discount_amount or 0.0), 2))
    taxable = max(0.0, subtotal - discount)
    tax_amt = round(taxable * (float(opts.tax_rate or 0.0) / 100.0), 2)
    total_amt = round(taxable + tax_amt, 2)

    new_inv = models.Invoice(
        id=inv_id,
        invoice_number=inv_num,
        bill_type="customer_receivable",
        order_id=order.id,
        customer_id=cust.id if cust else None,
        customer_name=cust_name,
        issue_date=issue_dt,
        due_date=due_dt,
        subtotal=subtotal,
        tax_rate=float(opts.tax_rate or 0.0),
        tax_amount=tax_amt,
        discount_amount=discount,
        total_amount=total_amt,
        amount_paid=0.0,
        status=opts.status,
        notes=opts.notes or f"Generated from Sales Order {order.invoice}",
        created_at=now,
    )
    new_inv.ai_risk_score = compute_invoice_risk_score(new_inv, db, now=now)

    db.add(new_inv)
    db.add_all(items_to_add)
    db.commit()

    invalidate_billing_cache()
    created = _get_invoice_or_404(inv_id, db)
    return format_invoice(created, db=db)


@router.post("/bills/from-purchase/{purchase_id}", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
def generate_bill_from_purchase(
    purchase_id: str,
    payload: Optional[BillFromPurchaseRequest] = None,
    db: Session = Depends(get_db),
):
    """Auto-generate a Supplier Payable Bill linked to an existing Purchase Order."""
    po = (
        db.query(models.PurchaseOrder)
        .options(
            joinedload(models.PurchaseOrder.supplier),
            joinedload(models.PurchaseOrder.items).joinedload(models.PurchaseOrderItem.product),
        )
        .filter((models.PurchaseOrder.id == purchase_id) | (models.PurchaseOrder.po_number == purchase_id))
        .first()
    )
    if not po:
        raise HTTPException(status_code=404, detail=f"Purchase order '{purchase_id}' not found.")

    existing_active = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.purchase_id == po.id,
            models.Invoice.status != "cancelled",
        )
        .first()
    )
    if existing_active:
        raise HTTPException(
            status_code=400,
            detail=f"An active supplier bill ({existing_active.invoice_number}) already exists for PO {po.po_number}.",
        )

    new_bill = create_supplier_bill_from_purchase(po, db, opts=payload, auto_commit=True)
    created = _get_invoice_or_404(new_bill.id, db)
    return format_invoice(created, db=db)


@router.post("/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
def create_standalone_invoice(payload: InvoiceCreate, db: Session = Depends(get_db)):
    is_supplier = payload.bill_type == "supplier_payable"

    cust = None
    sup = None
    linked_order_id = None
    linked_purchase_id = None

    if is_supplier:
        raw_sup = payload.supplier_name or payload.customer_name or payload.customer
        sup, party_name = _resolve_supplier(db, payload.supplier_id, raw_sup)
        if payload.purchase_id:
            po = db.query(models.PurchaseOrder).filter(
                (models.PurchaseOrder.id == payload.purchase_id) | (models.PurchaseOrder.po_number == payload.purchase_id)
            ).first()
            if not po:
                raise HTTPException(status_code=404, detail=f"Linked purchase order '{payload.purchase_id}' not found.")
            linked_purchase_id = po.id
    else:
        raw_name = payload.customer_name or payload.customer
        cust, party_name = _resolve_customer(db, payload.customer_id, raw_name)
        if payload.order_id:
            order = db.query(models.Order).filter(
                (models.Order.id == payload.order_id) | (models.Order.invoice == payload.order_id)
            ).first()
            if not order:
                raise HTTPException(status_code=404, detail=f"Linked order '{payload.order_id}' not found.")
            linked_order_id = order.id

    now = datetime.utcnow()
    issue_dt = payload.issue_date or now
    due_dt = payload.due_date or (issue_dt + timedelta(days=payload.due_days))
    if due_dt < issue_dt:
        raise HTTPException(status_code=400, detail="Due date cannot be earlier than issue date.")

    inv_id = f"{'sbill' if is_supplier else 'bill'}_{uuid.uuid4().hex[:8]}"
    inv_num = _generate_invoice_number(db, prefix="PBILL" if is_supplier else "BILL")

    items_to_add: List[models.InvoiceItem] = []
    subtotal = 0.0
    for item_in in payload.items:
        prod = None
        lookup_key = item_in.product_id or item_in.sku
        if lookup_key:
            prod = db.query(models.Product).filter(
                (models.Product.id == lookup_key) | (models.Product.sku == lookup_key)
            ).first()
            if not prod and item_in.unit_price is None:
                raise HTTPException(status_code=404, detail=f"Product '{lookup_key}' not found.")

        default_unit = float(prod.cost if is_supplier else prod.price) if prod else 0.0
        unit_price = float(item_in.unit_price) if item_in.unit_price is not None else default_unit
        p_name = prod.name if prod else ((item_in.description or "").strip() or "Line Item")
        p_sku = prod.sku if prod else item_in.sku
        desc = (item_in.description or "").strip() or (f"{p_name} ({p_sku})" if p_sku else p_name)
        line_total = round(item_in.quantity * unit_price, 2)
        subtotal += line_total

        items_to_add.append(
            models.InvoiceItem(
                id=f"bii_{uuid.uuid4().hex[:8]}",
                invoice_id=inv_id,
                product_id=prod.id if prod else None,
                product_name=p_name,
                sku=p_sku,
                description=desc,
                quantity=item_in.quantity,
                unit_price=unit_price,
                tax_rate=float(payload.tax_rate or 0.0),
                line_total=line_total,
            )
        )

    subtotal = round(subtotal, 2)
    discount = min(subtotal, round(float(payload.discount_amount or 0.0), 2))
    taxable = max(0.0, subtotal - discount)
    tax_amt = round(taxable * (float(payload.tax_rate or 0.0) / 100.0), 2)
    total_amt = round(taxable + tax_amt, 2)

    initial_status = payload.status
    if initial_status == "sent" and due_dt < now and total_amt > 0:
        initial_status = "overdue"

    new_inv = models.Invoice(
        id=inv_id,
        invoice_number=inv_num,
        bill_type=payload.bill_type,
        order_id=linked_order_id,
        purchase_id=linked_purchase_id,
        customer_id=cust.id if cust else None,
        supplier_id=sup.id if sup else None,
        customer_name=party_name,
        issue_date=issue_dt,
        due_date=due_dt,
        subtotal=subtotal,
        tax_rate=float(payload.tax_rate or 0.0),
        tax_amount=tax_amt,
        discount_amount=discount,
        total_amount=total_amt,
        amount_paid=0.0,
        balance_due=total_amt,
        status=initial_status,
        notes=payload.notes,
        created_at=now,
    )
    new_inv.ai_risk_score = compute_invoice_risk_score(new_inv, db, now=now)

    db.add(new_inv)
    db.add_all(items_to_add)
    db.commit()

    invalidate_billing_cache()
    created = _get_invoice_or_404(inv_id, db)
    return format_invoice(created, db=db)


@router.post("/invoices/{invoice_id}/payments", response_model=PaymentRecordResponse, status_code=status.HTTP_201_CREATED)
@router.post("/invoices/{invoice_id}/pay", response_model=PaymentRecordResponse, status_code=status.HTTP_201_CREATED)
def record_payment(
    invoice_id: str,
    payload: Optional[PaymentCreate] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    inv = _get_invoice_or_404(invoice_id, db)
    _ensure_invoice_access(inv, current_user, db)

    if inv.status == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot record payment on a cancelled invoice.")
    if inv.status == "paid":
        raise HTTPException(status_code=400, detail=f"Invoice {inv.invoice_number} is already fully paid.")

    balance_due = round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2)
    pay_amount = (
        round(float(payload.amount), 2)
        if (payload is not None and payload.amount is not None)
        else balance_due
    )
    if pay_amount <= 0.0:
        raise HTTPException(status_code=400, detail="Payment amount must be greater than zero.")
    if pay_amount > balance_due + 0.01:
        raise HTTPException(
            status_code=400,
            detail=f"Payment amount (₹{pay_amount:.2f}) exceeds remaining balance due (₹{balance_due:.2f}).",
        )

    pmt_dt = (payload.payment_date if payload else None) or datetime.utcnow()
    b_type = inv.bill_type or "customer_receivable"
    tx_dir = "outflow" if (b_type == "supplier_payable") else "inflow"
    pmt_method = (payload.payment_method.strip() if (payload and payload.payment_method) else "") or "bank_transfer"
    pmt_ref = (
        payload.reference_number.strip()
        if (payload and payload.reference_number)
        else f"REF-{uuid.uuid4().hex[:6].upper()}"
    )
    paid_cust_id = None
    if b_type != "supplier_payable":
        paid_cust_id = (
            current_user.id
            if (current_user and current_user.role == "Customer")
            else inv.customer_id
        ) or inv.customer_id
    new_pmt = models.Payment(
        id=f"pay_{uuid.uuid4().hex[:8]}",
        invoice_id=inv.id,
        amount=pay_amount,
        transaction_direction=tx_dir,
        transaction_type=b_type,
        paid_by_customer_id=paid_cust_id,
        payment_method=pmt_method,
        reference_number=pmt_ref,
        payment_date=pmt_dt,
        notes=payload.notes if payload else None,
    )
    db.add(new_pmt)

    new_paid = round(float(inv.amount_paid or 0.0) + pay_amount, 2)
    total_amt = round(float(inv.total_amount or 0.0), 2)
    remaining_bal = max(0.0, round(total_amt - new_paid, 2))
    if remaining_bal <= 0.01:
        inv.amount_paid = total_amt
        inv.balance_due = 0.0
        inv.status = "paid"
        inv.paid_date = pmt_dt
    else:
        inv.amount_paid = new_paid
        inv.balance_due = remaining_bal
        inv.status = "partial"

    if not inv.receipt_number:
        inv.receipt_number = _generate_receipt_number(db)

    inv.ai_risk_score = compute_invoice_risk_score(inv, db)

    # Sync linked Customer Order status & payment_status inside the same transaction
    order_ref = None
    if inv.order_id and b_type == "customer_receivable":
        linked_order = db.query(models.Order).filter(models.Order.id == inv.order_id).first()
        if linked_order:
            order_ref = linked_order.invoice
            if inv.status == "paid":
                linked_order.payment_status = "paid"
                if linked_order.status in ("Pending", "Accepted", "delivered"):
                    linked_order.status = "Completed"
                if (getattr(inv, "payment_option", None) or "pay_now") == "pay_on_delivery":
                    linked_order.delivery_status = "delivered"
            elif inv.status == "partial":
                linked_order.payment_status = "partial"

    db.commit()

    try:
        from backend.routers.notifications import clear_invoice_dismissed, add_payment_notification
        clear_invoice_dismissed(inv.id)
        if b_type != "supplier_payable":
            add_payment_notification(
                payment_id=new_pmt.id,
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                customer_name=inv.customer_name,
                amount=new_pmt.amount,
                order_invoice=order_ref,
            )
    except Exception:
        pass
    invalidate_billing_cache()

    refreshed = _get_invoice_or_404(inv.id, db)
    pmt_resp = PaymentResponse(
        id=new_pmt.id,
        invoiceId=new_pmt.invoice_id,
        amount=new_pmt.amount,
        transactionDirection=tx_dir,
        paymentMethod=new_pmt.payment_method,
        referenceNumber=new_pmt.reference_number,
        paymentDate=new_pmt.payment_date.strftime("%Y-%m-%d %H:%M"),
        notes=new_pmt.notes,
    )
    return PaymentRecordResponse(
        status="ok",
        message=f"Payment of ₹{new_pmt.amount:,.2f} recorded for {refreshed.invoice_number} (Receipt {refreshed.receipt_number}). Status: {refreshed.status}.",
        payment=pmt_resp,
        invoice=format_invoice(refreshed, db=db),
    )


@router.post("/purchases/{purchase_id}/pay-and-bill", response_model=BillReceiptResponse)
def pay_purchase_and_generate_receipt(
    purchase_id: str,
    payload: Optional[PayPurchaseAndBillRequest] = None,
    db: Session = Depends(get_db),
):
    """
    One-click Purchase Order settlement: gets or creates the itemized Supplier Bill
    for the PO, records full outgoing payment for any remaining balance, assigns a
    unique receipt number (RCP-YYYY-XXXX), and returns the full BillReceiptResponse.
    """
    po = (
        db.query(models.PurchaseOrder)
        .options(
            joinedload(models.PurchaseOrder.supplier),
            joinedload(models.PurchaseOrder.items).joinedload(models.PurchaseOrderItem.product),
        )
        .filter((models.PurchaseOrder.id == purchase_id) | (models.PurchaseOrder.po_number == purchase_id))
        .first()
    )
    if not po:
        raise HTTPException(status_code=404, detail=f"Purchase order '{purchase_id}' not found.")

    bill = (
        db.query(models.Invoice)
        .filter(models.Invoice.purchase_id == po.id, models.Invoice.status != "cancelled")
        .first()
    )
    if not bill:
        bill = create_supplier_bill_from_purchase(po, db, opts=BillFromPurchaseRequest(), auto_commit=False)
        db.flush()

    if not bill.receipt_number:
        bill.receipt_number = _generate_receipt_number(db)

    opts = payload or PayPurchaseAndBillRequest()
    balance_due = max(0.0, round(float(bill.total_amount or 0.0) - float(bill.amount_paid or 0.0), 2))
    if balance_due > 0.01 and bill.status != "paid":
        pmt_dt = datetime.utcnow()
        new_pmt = models.Payment(
            id=f"pay_{uuid.uuid4().hex[:8]}",
            invoice_id=bill.id,
            amount=balance_due,
            transaction_direction="outflow",
            transaction_type="supplier_payable",
            payment_method=(opts.payment_method or "bank_transfer").strip(),
            reference_number=opts.reference_number.strip() if opts.reference_number else f"ACH-{uuid.uuid4().hex[:6].upper()}",
            payment_date=pmt_dt,
            notes=opts.notes or f"Full payment for Purchase Order {po.po_number}",
        )
        db.add(new_pmt)
        bill.amount_paid = round(float(bill.total_amount or 0.0), 2)
        bill.balance_due = 0.0
        bill.status = "paid"
        bill.paid_date = pmt_dt
        bill.ai_risk_score = 0

    db.commit()
    try:
        from backend.routers.notifications import clear_invoice_dismissed
        clear_invoice_dismissed(bill.id)
    except Exception:
        pass
    invalidate_billing_cache()

    refreshed = _get_invoice_or_404(bill.id, db)
    return build_bill_receipt_response(refreshed, db)


@router.post("/invoices/check-overdue", response_model=OverdueCheckResponse)
def check_and_mark_overdue(db: Session = Depends(get_db)):
    newly_marked = mark_overdue_invoices(db)
    all_overdue = db.query(models.Invoice).filter(models.Invoice.status == "overdue").all()
    return OverdueCheckResponse(
        status="ok",
        newlyMarkedCount=len(newly_marked),
        totalOverdueCount=len(all_overdue),
        overdueInvoiceNumbers=[inv.invoice_number for inv in all_overdue],
    )


@router.put("/invoices/{invoice_id}/send", response_model=InvoiceResponse)
def send_invoice(invoice_id: str, db: Session = Depends(get_db)):
    inv = _get_invoice_or_404(invoice_id, db)
    if inv.status == "cancelled":
        raise HTTPException(status_code=400, detail="Cannot send a cancelled invoice.")
    if inv.status == "paid":
        return format_invoice(inv, db=db)
    if inv.status == "draft":
        now = datetime.utcnow()
        inv.status = "overdue" if (inv.due_date and inv.due_date < now and (inv.total_amount - inv.amount_paid) > 0.01) else "sent"
        inv.ai_risk_score = compute_invoice_risk_score(inv, db, now=now)
        db.commit()
        invalidate_billing_cache()
    return format_invoice(_get_invoice_or_404(inv.id, db), db=db)


@router.put("/invoices/{invoice_id}/cancel", response_model=InvoiceResponse)
def cancel_invoice(invoice_id: str, db: Session = Depends(get_db)):
    inv = _get_invoice_or_404(invoice_id, db)
    if inv.status == "paid":
        raise HTTPException(status_code=400, detail="Cannot cancel a fully paid invoice.")
    inv.status = "cancelled"
    inv.ai_risk_score = 0
    db.commit()
    invalidate_billing_cache()
    return format_invoice(_get_invoice_or_404(inv.id, db), db=db)
