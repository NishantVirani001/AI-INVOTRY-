import math
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.orm import Session, joinedload

import backend.models.core as models
from backend.services.forecasting import get_inventory_risks

DEFAULT_SUPPLIER_TAX_RATE = 18.0


def _generate_po_number(db: Session) -> str:
    in_session = {
        getattr(obj, "po_number", None)
        for obj in getattr(db, "new", ())
        if isinstance(obj, models.PurchaseOrder)
    }
    seq = 5580 + db.query(models.PurchaseOrder).count() + 1
    candidate = f"PO-{seq}"
    while (
        candidate in in_session
        or db.query(models.PurchaseOrder).filter(models.PurchaseOrder.po_number == candidate).first()
    ):
        seq += 1
        candidate = f"PO-{seq}"
    return candidate


def _invalidate_all_procurement_caches():
    try:
        from backend.routers.billing import invalidate_billing_cache
        invalidate_billing_cache()
    except Exception:
        pass
    try:
        from backend.routers.purchases import invalidate_purchases_cache
        invalidate_purchases_cache()
    except Exception:
        pass
    try:
        from backend.routers.dashboard import invalidate_dashboard_cache
        invalidate_dashboard_cache()
    except Exception:
        pass
    try:
        from backend.routers.products import invalidate_products_cache
        invalidate_products_cache()
    except Exception:
        pass
    try:
        from backend.routers.notifications import invalidate_notifications_cache
        invalidate_notifications_cache()
    except Exception:
        pass


def format_procurement_request(req: models.AgentReorderRequest, db: Session) -> Dict[str, Any]:
    prod = req.product
    sup = req.supplier
    po = req.purchase_order
    bill = req.bill

    bill_items = []
    if bill and bill.items:
        for it in bill.items:
            bill_items.append({
                "id": it.id,
                "productId": it.product_id,
                "productName": it.product_name or (it.product.name if it.product else it.description),
                "sku": it.sku or (it.product.sku if it.product else None),
                "description": it.description,
                "quantity": int(it.quantity or 0),
                "unitPrice": round(float(it.unit_price or 0.0), 2),
                "taxRate": round(float(it.tax_rate or 0.0), 2),
                "lineTotal": round(float(it.line_total or 0.0), 2),
            })

    cur_stock = int(prod.quantity if prod else req.current_stock or 0)
    stock_badge = "OUT OF STOCK" if cur_stock <= 0 else ("LOW STOCK" if cur_stock <= int(req.reorder_point or 10) else "RECOVERED")

    return {
        "id": req.id,
        "productId": req.product_id,
        "sku": prod.sku if prod else "",
        "productName": prod.name if prod else "Product",
        "supplierId": req.supplier_id,
        "supplierName": sup.name if sup else (bill.customer_name if bill else "Direct Supplier"),
        "supplierEmail": sup.email if sup else None,
        "supplierPhone": sup.phone if sup else None,
        "purchaseId": req.purchase_id,
        "poNumber": po.po_number if po else None,
        "poStatus": po.status if po else None,
        "billId": req.bill_id,
        "billNumber": bill.invoice_number if bill else None,
        "receiptNumber": bill.receipt_number if bill else None,
        "billStatus": bill.status if bill else None,
        "currentStock": cur_stock,
        "draftedAtStock": int(req.current_stock or 0),
        "reorderPoint": int(req.reorder_point or 10),
        "stockBadge": stock_badge,
        "recommendedQty": int(req.recommended_qty or 0),
        "unitCost": round(float(req.unit_cost or 0.0), 2),
        "taxAmount": round(float(req.tax_amount or 0.0), 2),
        "totalAmount": round(float(req.total_amount or 0.0), 2),
        "aiReasoning": req.ai_reasoning,
        "status": req.status,
        "createdAt": req.created_at.strftime("%Y-%m-%d %H:%M") if req.created_at else "",
        "approvedBy": req.approved_by,
        "approvedAt": req.approved_at.strftime("%Y-%m-%d %H:%M") if req.approved_at else None,
        "items": bill_items,
    }


def _dispatch_admin_summary_emails(db: Session, created_summaries: List[Dict[str, Any]], background_tasks: Optional[BackgroundTasks]):
    if not created_summaries:
        return
    try:
        from backend.services.email_service import send_procurement_summary_email
        admin_users = db.query(models.User).filter(models.User.role.in_(["Admin", "Manager"])).all()
        admin_emails = sorted({u.email.strip() for u in admin_users if u.email and "@" in u.email})
        if not admin_emails:
            return
        for email in admin_emails:
            if background_tasks is not None:
                background_tasks.add_task(send_procurement_summary_email, email, created_summaries)
            else:
                send_procurement_summary_email(email, created_summaries)
    except Exception:
        pass


def run_autonomous_reorder_scan(
    db: Session,
    background_tasks: Optional[BackgroundTasks] = None,
    product_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Scans catalog stock via forecasting telemetry, creates draft POs + itemized Supplier Bills
    (status='pending_approval') + AgentReorderRequest records (status='pending_admin_approval')
    for any product out-of-stock or at/below dynamic reorder point, skipping items with open requests.
    """
    from backend.routers.billing import BillFromPurchaseRequest, create_supplier_bill_from_purchase
    from backend.routers.notifications import add_procurement_approval_notification

    risks = get_inventory_risks(db)
    risk_by_id = {item.productId: item for item in (risks.allItems or [])}

    prod_q = db.query(models.Product).options(joinedload(models.Product.supplier_obj))
    if product_ids:
        prod_q = prod_q.filter(models.Product.id.in_(product_ids))
    products = prod_q.all()

    open_req_pids = {
        row[0]
        for row in db.query(models.AgentReorderRequest.product_id)
        .filter(models.AgentReorderRequest.status == "pending_admin_approval")
        .all()
    }

    fallback_sup = db.query(models.Supplier).first()
    if not fallback_sup:
        fallback_sup = models.Supplier(
            id=f"s_{uuid.uuid4().hex[:6]}",
            name="Primary Hardware Supply Co.",
            contact="Procurement Desk",
            email="orders@primarysupply.local",
            phone="",
            rating=4.6,
        )
        db.add(fallback_sup)
        db.flush()

    created_models: List[models.AgentReorderRequest] = []
    skipped_existing = 0
    healthy_count = 0
    now = datetime.utcnow()

    for p in products:
        risk = risk_by_id.get(p.id)
        stock_qty = int(p.quantity or 0)
        dyn_rop = max(int(risk.dynamicReorderPoint if risk else 0), int(p.reorder_level or 10))

        if stock_qty > 0 and stock_qty > dyn_rop:
            healthy_count += 1
            continue

        if p.id in open_req_pids:
            skipped_existing += 1
            continue

        daily_p50 = float(risk.dailyDemandP50 if risk else 0.0)
        safety_stk = float(risk.safetyStock if risk else (p.safety_stock or 5))
        lead_days = int(risk.leadTimeDays if risk else 5)
        days_left = risk.daysUntilStockout if risk else (0 if stock_qty == 0 else None)

        demand_14d = int(math.ceil(max(daily_p50, 0.25) * 14.0 + safety_stk))
        rec_qty = max(
            int(risk.recommendedOrderQty if risk else 0),
            demand_14d - max(0, stock_qty),
            max(10, dyn_rop * 2 - max(0, stock_qty)),
            5,
        )

        sup = p.supplier_obj or fallback_sup
        unit_cost = round(float(p.cost or (float(p.price or 10.0) * 0.6) or 10.0), 2)
        subtotal = round(unit_cost * rec_qty, 2)
        tax_amt = round(subtotal * (DEFAULT_SUPPLIER_TAX_RATE / 100.0), 2)
        total_amt = round(subtotal + tax_amt, 2)

        if stock_qty <= 0:
            reasoning = (
                f"Stock is 0 units (OUT OF STOCK; dynamic ROP is {dyn_rop}); "
                f"14-day demand forecast ({daily_p50:.1f}/day, {lead_days}d supplier lead time) "
                f"recommends immediate replenishment of {rec_qty} units."
            )
        else:
            d_txt = f"{days_left} day{'s' if days_left != 1 else ''}" if days_left is not None else f"{lead_days} days"
            reasoning = (
                f"Stock is {stock_qty} units (below dynamic ROP of {dyn_rop}); "
                f"7-day demand forecast ({daily_p50:.1f}/day) predicts stockout in {d_txt}."
            )

        po_id = f"pu_{uuid.uuid4().hex[:8]}"
        po_num = _generate_po_number(db)
        new_po = models.PurchaseOrder(
            id=po_id,
            po_number=po_num,
            supplier_id=sup.id,
            total=total_amt,
            status="awaiting_payment_approval",
            date=now,
        )
        db.add(new_po)

        po_item = models.PurchaseOrderItem(
            id=f"poi_{uuid.uuid4().hex[:8]}",
            po_id=po_id,
            product_id=p.id,
            quantity=rec_qty,
            cost=unit_cost,
        )
        db.add(po_item)
        new_po.items = [po_item]
        new_po.supplier = sup
        db.flush()

        bill_opts = BillFromPurchaseRequest(
            due_days=15,
            tax_rate=DEFAULT_SUPPLIER_TAX_RATE,
            discount_amount=0.0,
            status="pending_approval",
            notes=f"AI Procurement Agent Draft ({po_num}) — {reasoning}",
        )
        new_bill = create_supplier_bill_from_purchase(new_po, db, opts=bill_opts, auto_commit=False)

        req_id = f"proc_{uuid.uuid4().hex[:8]}"
        req_row = models.AgentReorderRequest(
            id=req_id,
            product_id=p.id,
            supplier_id=sup.id,
            purchase_id=new_po.id,
            bill_id=new_bill.id,
            current_stock=stock_qty,
            reorder_point=dyn_rop,
            recommended_qty=rec_qty,
            unit_cost=unit_cost,
            tax_amount=tax_amt,
            total_amount=total_amt,
            ai_reasoning=reasoning,
            status="pending_admin_approval",
            created_at=now,
        )
        db.add(req_row)
        open_req_pids.add(p.id)
        created_models.append(req_row)

    if created_models:
        db.commit()
    else:
        return {
            "status": "ok",
            "createdCount": 0,
            "skippedExistingCount": skipped_existing,
            "healthyCount": healthy_count,
            "createdRequests": [],
            "message": (
                f"Scan complete: {skipped_existing} existing pending approval(s), "
                f"{healthy_count} healthy SKU(s). No new drafts needed."
            ),
        }

    created_ids = [r.id for r in created_models]
    refreshed = (
        db.query(models.AgentReorderRequest)
        .options(
            joinedload(models.AgentReorderRequest.product),
            joinedload(models.AgentReorderRequest.supplier),
            joinedload(models.AgentReorderRequest.purchase_order),
            joinedload(models.AgentReorderRequest.bill).joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
        )
        .filter(models.AgentReorderRequest.id.in_(created_ids))
        .all()
    )
    created_summaries = [format_procurement_request(r, db) for r in refreshed]

    for summary in created_summaries:
        try:
            add_procurement_approval_notification(
                request_id=summary["id"],
                product_name=summary["productName"],
                total_amount=summary["totalAmount"],
                supplier_name=summary["supplierName"],
                recommended_qty=summary["recommendedQty"],
            )
        except Exception:
            pass

    _dispatch_admin_summary_emails(db, created_summaries, background_tasks)
    _invalidate_all_procurement_caches()

    return {
        "status": "ok",
        "createdCount": len(created_summaries),
        "skippedExistingCount": skipped_existing,
        "healthyCount": healthy_count,
        "createdRequests": created_summaries,
        "message": (
            f"AI Agent drafted {len(created_summaries)} reorder request"
            f"{'s' if len(created_summaries) != 1 else ''} awaiting Admin payment approval."
        ),
    }


def list_procurement_requests(db: Session, status_filter: Optional[str] = None) -> Dict[str, Any]:
    q = (
        db.query(models.AgentReorderRequest)
        .options(
            joinedload(models.AgentReorderRequest.product),
            joinedload(models.AgentReorderRequest.supplier),
            joinedload(models.AgentReorderRequest.purchase_order),
            joinedload(models.AgentReorderRequest.bill).joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
        )
        .order_by(models.AgentReorderRequest.created_at.desc())
    )
    all_rows = q.all()
    pending_count = sum(1 for r in all_rows if r.status == "pending_admin_approval")
    approved_count = sum(1 for r in all_rows if r.status == "approved_and_paid")
    rejected_count = sum(1 for r in all_rows if r.status == "rejected")

    filtered = all_rows
    if status_filter and status_filter.strip().lower() != "all":
        sf = status_filter.strip().lower()
        filtered = [r for r in all_rows if (r.status or "").lower() == sf]

    return {
        "pendingCount": pending_count,
        "approvedCount": approved_count,
        "rejectedCount": rejected_count,
        "totalCount": len(all_rows),
        "requests": [format_procurement_request(r, db) for r in filtered],
    }


def approve_and_pay_procurement_request(
    request_id: str,
    db: Session,
    admin_user: Optional[models.User] = None,
    payment_method: str = "bank_transfer",
    reference_number: Optional[str] = None,
    receive_stock_immediately: bool = False,
    background_tasks: Optional[BackgroundTasks] = None,
) -> Dict[str, Any]:
    from backend.routers.billing import _generate_receipt_number, _get_invoice_or_404, build_bill_receipt_response
    from backend.routers.notifications import clear_procurement_notification
    from backend.services.email_service import send_invoice_receipt_email

    if admin_user and admin_user.role == "Customer":
        raise HTTPException(status_code=403, detail="Only Admin or Manager users can approve supplier payments.")

    req = (
        db.query(models.AgentReorderRequest)
        .options(
            joinedload(models.AgentReorderRequest.product),
            joinedload(models.AgentReorderRequest.supplier),
            joinedload(models.AgentReorderRequest.purchase_order).joinedload(models.PurchaseOrder.items),
            joinedload(models.AgentReorderRequest.bill),
        )
        .filter(models.AgentReorderRequest.id == request_id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="Procurement reorder request not found.")
    if req.status == "rejected":
        raise HTTPException(status_code=400, detail="Cannot approve a rejected reorder request.")

    now = datetime.utcnow()
    approver_name = admin_user.name if admin_user else "Admin"

    if req.status != "approved_and_paid":
        req.status = "approved_and_paid"
        req.approved_by = approver_name
        req.approved_at = now

    bill = req.bill
    if bill:
        if not bill.receipt_number:
            bill.receipt_number = _generate_receipt_number(db)
        balance_due = max(0.0, round(float(bill.total_amount or 0.0) - float(bill.amount_paid or 0.0), 2))
        if balance_due > 0.01 and bill.status != "paid":
            new_pmt = models.Payment(
                id=f"pay_{uuid.uuid4().hex[:8]}",
                invoice_id=bill.id,
                amount=balance_due,
                transaction_direction="outflow",
                transaction_type="supplier_payable",
                payment_method=(payment_method or "bank_transfer").strip(),
                reference_number=(reference_number.strip() if reference_number else f"AI-PO-{uuid.uuid4().hex[:6].upper()}"),
                payment_date=now,
                notes=f"Admin approved AI reorder {req.id} ({approver_name})",
            )
            db.add(new_pmt)
            bill.amount_paid = round(float(bill.total_amount or 0.0), 2)
            bill.balance_due = 0.0
            bill.status = "paid"
            bill.paid_date = now
            bill.ai_risk_score = 0

    po = req.purchase_order
    if po:
        if receive_stock_immediately and po.status != "Received":
            po.status = "Received"
            for item in (po.items or []):
                prod = db.query(models.Product).filter(models.Product.id == item.product_id).first()
                if prod:
                    prod.quantity = int(prod.quantity or 0) + int(item.quantity or 0)
                    db.add(
                        models.InventoryTransaction(
                            id=f"tx_{uuid.uuid4().hex[:8]}",
                            product_id=prod.id,
                            type="stock-in",
                            quantity_change=int(item.quantity or 0),
                            timestamp=now,
                            notes=f"AI Reorder {po.po_number} approved, paid & received",
                        )
                    )
        elif po.status != "Received":
            po.status = "ordered"

    db.commit()
    clear_procurement_notification(req.id)
    _invalidate_all_procurement_caches()

    receipt_payload = None
    if bill:
        refreshed_bill = _get_invoice_or_404(bill.id, db)
        receipt_obj = build_bill_receipt_response(refreshed_bill, db)
        receipt_payload = receipt_obj.model_dump() if hasattr(receipt_obj, "model_dump") else receipt_obj.dict()

    supplier_email = (req.supplier.email or "").strip() if req.supplier else ""
    email_sent = False
    if supplier_email and receipt_payload:
        try:
            if background_tasks is not None:
                background_tasks.add_task(send_invoice_receipt_email, supplier_email, receipt_payload)
                email_sent = True
            else:
                email_sent = bool(send_invoice_receipt_email(supplier_email, receipt_payload))
        except Exception:
            email_sent = False

    refreshed_req = (
        db.query(models.AgentReorderRequest)
        .options(
            joinedload(models.AgentReorderRequest.product),
            joinedload(models.AgentReorderRequest.supplier),
            joinedload(models.AgentReorderRequest.purchase_order),
            joinedload(models.AgentReorderRequest.bill).joinedload(models.Invoice.items).joinedload(models.InvoiceItem.product),
        )
        .filter(models.AgentReorderRequest.id == req.id)
        .first()
    )

    po_num = po.po_number if po else ""
    bill_num = bill.invoice_number if bill else ""
    return {
        "status": "ok",
        "message": (
            f"Approved & paid ₹{float(req.total_amount or 0.0):,.2f} for {po_num} ({bill_num}). "
            + (f"Receipt emailed to {supplier_email}." if supplier_email else "Purchase Order finalized.")
        ),
        "request": format_procurement_request(refreshed_req, db),
        "receipt": receipt_payload,
        "emailSentTo": supplier_email or None,
        "emailDispatched": email_sent,
    }


def reject_procurement_request(
    request_id: str,
    db: Session,
    admin_user: Optional[models.User] = None,
    reason: Optional[str] = None,
) -> Dict[str, Any]:
    from backend.routers.notifications import clear_procurement_notification

    if admin_user and admin_user.role == "Customer":
        raise HTTPException(status_code=403, detail="Only Admin or Manager users can reject procurement drafts.")

    req = (
        db.query(models.AgentReorderRequest)
        .options(
            joinedload(models.AgentReorderRequest.product),
            joinedload(models.AgentReorderRequest.supplier),
            joinedload(models.AgentReorderRequest.purchase_order),
            joinedload(models.AgentReorderRequest.bill),
        )
        .filter(models.AgentReorderRequest.id == request_id)
        .first()
    )
    if not req:
        raise HTTPException(status_code=404, detail="Procurement reorder request not found.")
    if req.status == "approved_and_paid":
        raise HTTPException(status_code=400, detail="Cannot reject a request that has already been approved and paid.")

    now = datetime.utcnow()
    req.status = "rejected"
    req.approved_by = admin_user.name if admin_user else "Admin"
    req.approved_at = now
    if reason:
        req.ai_reasoning = f"{req.ai_reasoning} [Rejected: {reason.strip()}]"

    if req.bill and req.bill.status != "paid":
        req.bill.status = "cancelled"
        req.bill.balance_due = 0.0
    if req.purchase_order and req.purchase_order.status not in ("Received", "ordered"):
        req.purchase_order.status = "Rejected"

    db.commit()
    clear_procurement_notification(req.id)
    _invalidate_all_procurement_caches()

    return {
        "status": "ok",
        "message": f"Procurement draft {req.id} rejected and cancelled cleanly.",
        "request": format_procurement_request(req, db),
    }
