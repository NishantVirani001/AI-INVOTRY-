import time
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import or_
from backend.database import get_db
import backend.models.core as models

from backend.auth_utils import get_optional_current_user

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])

# In-memory dismissed notification set to respect dismissal during session
_dismissed_ids = set()
_recent_payment_alerts: List[Dict[str, Any]] = []
_delivery_payment_prompts: List[Dict[str, Any]] = []
_procurement_alerts: List[Dict[str, Any]] = []
_notif_cache = {}
_notif_cache_time = 0

def invalidate_notifications_cache():
    global _notif_cache, _notif_cache_time
    _notif_cache = {}
    _notif_cache_time = 0

def add_payment_notification(
    payment_id: str,
    invoice_id: str,
    invoice_number: str,
    customer_name: str,
    amount: float,
    order_invoice: Optional[str] = None,
):
    notif_id = f"notif_payment_{payment_id}"
    _dismissed_ids.discard(notif_id)
    ref_label = f"Order #{order_invoice}" if order_invoice else f"Invoice #{invoice_number}"
    _recent_payment_alerts.insert(0, {
        "id": notif_id,
        "type": "payment_received",
        "title": f"Customer {customer_name} paid ₹{float(amount):,.2f} for {ref_label}",
        "time": datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC"),
        "invoiceId": invoice_id,
        "invoiceNumber": invoice_number,
        "orderInvoice": order_invoice,
        "customer": customer_name,
        "amount": round(float(amount), 2),
    })
    if len(_recent_payment_alerts) > 25:
        del _recent_payment_alerts[25:]
    invalidate_notifications_cache()

def clear_product_dismissed(product_id: str):
    _dismissed_ids.discard(f"notif_low_{product_id}")
    _dismissed_ids.discard(f"notif_out_{product_id}")
    _dismissed_ids.discard(f"notif_exp_{product_id}")

def clear_invoice_dismissed(invoice_id: str):
    _dismissed_ids.discard(f"notif_inv_overdue_{invoice_id}")
    _dismissed_ids.discard(f"cust_notif_inv_overdue_{invoice_id}")
    _dismissed_ids.discard(f"cust_notif_delivery_pay_{invoice_id}")


def clear_procurement_notification(request_id: str):
    global _procurement_alerts
    _procurement_alerts = [a for a in _procurement_alerts if a.get("requestId") != request_id]
    _dismissed_ids.discard(f"notif_proc_{request_id}")
    invalidate_notifications_cache()


def add_procurement_approval_notification(
    request_id: str,
    product_name: str,
    total_amount: float,
    supplier_name: str = "Supplier",
    recommended_qty: int = 0,
):
    notif_id = f"notif_proc_{request_id}"
    _dismissed_ids.discard(notif_id)
    global _procurement_alerts
    _procurement_alerts = [a for a in _procurement_alerts if a.get("requestId") != request_id]
    _procurement_alerts.insert(0, {
        "id": notif_id,
        "type": "procurement_approval",
        "title": f"AI Agent drafted reorder for {product_name} (₹{float(total_amount):,.2f}) — awaiting payment approval",
        "time": f"{recommended_qty} units from {supplier_name} • Admin approval needed",
        "requestId": request_id,
        "productName": product_name,
        "supplierName": supplier_name,
        "total": round(float(total_amount), 2),
        "status": "Pending Approval",
    })
    if len(_procurement_alerts) > 25:
        del _procurement_alerts[25:]
    invalidate_notifications_cache()


def add_delivery_payment_prompt_notification(
    order_id: str,
    order_invoice: str,
    invoice_id: str,
    invoice_number: str,
    customer_name: str,
    amount: float,
):
    notif_id = f"cust_notif_delivery_pay_{invoice_id}"
    _dismissed_ids.discard(notif_id)
    _delivery_payment_prompts.insert(0, {
        "id": notif_id,
        "type": "customer_completed",
        "title": f"Delivery Confirmed for {order_invoice} — Complete Payment of ₹{float(amount):,.2f}",
        "time": f"Invoice {invoice_number} is now ready for payment",
        "invoice": order_invoice,
        "orderId": order_id,
        "invoiceId": invoice_id,
        "invoiceNumber": invoice_number,
        "customer": customer_name,
        "amount": round(float(amount), 2),
        "status": "Delivered",
        "isCustomer": True,
    })
    if len(_delivery_payment_prompts) > 25:
        del _delivery_payment_prompts[25:]
    invalidate_notifications_cache()

@router.get("")
def get_notifications(
    customer: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user)
):
    global _notif_cache, _notif_cache_time
    now_ts = time.time()
    cache_key = f"{customer or ''}:{current_user.name if current_user else 'anon'}:{current_user.role if current_user else ''}"
    if (now_ts - _notif_cache_time) < 15.0 and cache_key in _notif_cache:
        return _notif_cache[cache_key]

    notifications = []
    now = datetime.utcnow()

    # Determine customer identity if authenticated as Customer or explicitly queried
    is_customer_view = (current_user and current_user.role == "Customer") or bool(customer)
    customer_identifier = customer or (current_user.name if current_user and current_user.role == "Customer" else None)

    # ==========================================
    # CUSTOMER NOTIFICATIONS: Personal Order Updates Only
    # ==========================================
    if is_customer_view:
        query = db.query(models.Order).options(
            joinedload(models.Order.items).joinedload(models.OrderItem.product)
        )
        if customer_identifier:
            query = query.filter(models.Order.customer.ilike(f"%{customer_identifier.strip()}%"))
        my_orders = query.order_by(models.Order.date.desc()).limit(15).all()

        for o in my_orders:
            item_summary = ", ".join([f"{it.quantity}x {it.product.name if it.product else 'Item'}" for it in o.items]) if o.items else "Catalog products"
            notif_id = f"cust_notif_{o.id}_{o.status}"
            if notif_id in _dismissed_ids:
                continue

            if o.status == "Pending":
                notifications.append({
                    "id": notif_id,
                    "type": "customer_pending",
                    "title": f"Order {o.invoice} Submitted (₹{o.total:,.2f})",
                    "time": f"Awaiting warehouse manager review • {item_summary}",
                    "invoice": o.invoice,
                    "status": "Pending",
                    "isCustomer": True,
                })
            elif o.status == "Accepted":
                notifications.append({
                    "id": notif_id,
                    "type": "customer_accepted",
                    "title": f"Order {o.invoice} Approved by Manager",
                    "time": f"Warehouse stock allocated • Fulfillment in progress",
                    "invoice": o.invoice,
                    "status": "Accepted",
                    "isCustomer": True,
                })
            elif o.status in ("Completed", "delivered"):
                is_delivered_unpaid = (o.status == "delivered") and (getattr(o, "payment_status", None) != "paid")
                notifications.append({
                    "id": notif_id,
                    "type": "customer_completed",
                    "title": (
                        f"Order {o.invoice} Delivered — Complete Payment Now"
                        if is_delivered_unpaid
                        else f"Order {o.invoice} Fulfilled & Delivered"
                    ),
                    "time": (
                        "Product received confirmed • Click Pay Now in My Orders or My Bills"
                        if is_delivered_unpaid
                        else f"Completed on {o.date.strftime('%Y-%m-%d') if o.date else 'Recently'}"
                    ),
                    "invoice": o.invoice,
                    "status": "Delivered" if o.status == "delivered" else "Completed",
                    "isCustomer": True,
                })
            elif o.status == "Rejected":
                notifications.append({
                    "id": notif_id,
                    "type": "customer_rejected",
                    "title": f"Order {o.invoice} Declined",
                    "time": f"Warehouse management could not fulfill this order",
                    "invoice": o.invoice,
                    "status": "Rejected",
                    "isCustomer": True,
                })

        for prompt in _delivery_payment_prompts:
            if prompt["id"] in _dismissed_ids:
                continue
            if customer_identifier and customer_identifier.strip().lower() not in (prompt.get("customer") or "").lower():
                continue
            notifications.append(prompt)

        # Overdue billing alerts for this customer
        try:
            from backend.routers.billing import mark_overdue_invoices
            mark_overdue_invoices(db)
        except Exception:
            pass

        cust_inv_q = db.query(models.Invoice).filter(
            models.Invoice.status == "overdue",
            or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
        )
        if customer_identifier:
            cust_inv_q = cust_inv_q.filter(models.Invoice.customer_name.ilike(f"%{customer_identifier.strip()}%"))
        for inv in cust_inv_q.order_by(models.Invoice.due_date.asc()).all():
            notif_id = f"cust_notif_inv_overdue_{inv.id}"
            if notif_id not in _dismissed_ids:
                balance = max(0.0, round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2))
                days_late = max(1, (now - inv.due_date).days) if inv.due_date else 1
                notifications.append({
                    "id": notif_id,
                    "type": "invoice_overdue",
                    "title": f"Invoice {inv.invoice_number} Overdue (₹{balance:,.2f} due)",
                    "time": f"{days_late} day{'s' if days_late != 1 else ''} past due ({inv.due_date.strftime('%Y-%m-%d') if inv.due_date else ''})",
                    "invoiceId": inv.id,
                    "invoiceNumber": inv.invoice_number,
                    "status": "Overdue",
                    "isCustomer": True,
                })

        _notif_cache[cache_key] = notifications
        _notif_cache_time = now_ts
        return notifications

    # ==========================================
    # OPERATIONS / MANAGER NOTIFICATIONS: Warehouse Alerts & Incoming Orders
    # ==========================================
    # Filter only relevant products in SQL rather than full table scan
    alert_products = db.query(models.Product).filter(
        or_(
            models.Product.quantity <= models.Product.reorder_level,
            models.Product.expiry_date.isnot(None)
        )
    ).all()

    # 1. Out of stock & low stock
    for p in alert_products:
        if p.quantity <= 0:
            notif_id = f"notif_out_{p.id}"
            if notif_id not in _dismissed_ids:
                notifications.append({
                    "id": notif_id,
                    "type": "out",
                    "title": f"{p.name} ({p.sku}) is completely out of stock",
                    "time": "Immediate attention",
                    "productId": p.id,
                    "sku": p.sku,
                })
        elif p.quantity <= p.reorder_level:
            notif_id = f"notif_low_{p.id}"
            if notif_id not in _dismissed_ids:
                notifications.append({
                    "id": notif_id,
                    "type": "low",
                    "title": f"{p.name} below reorder level ({p.quantity}/{p.reorder_level} units)",
                    "time": "Action recommended",
                    "productId": p.id,
                    "sku": p.sku,
                })

    # 2. Expiry dates within 30 days
    for p in alert_products:
        if p.expiry_date:
            days_left = (p.expiry_date - now).days
            if 0 <= days_left <= 30:
                notif_id = f"notif_exp_{p.id}"
                if notif_id not in _dismissed_ids:
                    notifications.append({
                        "id": notif_id,
                        "type": "expiry",
                        "title": f"{p.name} expires in {days_left} day{'s' if days_left != 1 else ''}",
                        "time": f"Exp: {p.expiry_date.strftime('%Y-%m-%d')}",
                        "productId": p.id,
                        "sku": p.sku,
                    })

    # 3. Pending purchase orders
    pending_pos = db.query(models.PurchaseOrder).filter(models.PurchaseOrder.status == "Pending").all()
    for po in pending_pos:
        notif_id = f"notif_po_{po.id}"
        if notif_id not in _dismissed_ids:
            notifications.append({
                "id": notif_id,
                "type": "low",
                "title": f"Purchase Order {po.po_number} is pending vendor fulfillment",
                "time": po.date.strftime("%Y-%m-%d") if po.date else "Recent",
                "poId": po.id,
            })

    # 3b. AI Procurement Agent requests awaiting Admin payment approval
    if not current_user or (current_user.role in ("Admin", "Manager")):
        seen_proc_ids = set()
        try:
            open_proc_reqs = (
                db.query(models.AgentReorderRequest)
                .options(
                    joinedload(models.AgentReorderRequest.product),
                    joinedload(models.AgentReorderRequest.supplier),
                )
                .filter(models.AgentReorderRequest.status == "pending_admin_approval")
                .order_by(models.AgentReorderRequest.created_at.desc())
                .all()
            )
            for req in open_proc_reqs:
                notif_id = f"notif_proc_{req.id}"
                seen_proc_ids.add(notif_id)
                if notif_id not in _dismissed_ids:
                    p_name = req.product.name if req.product else "Product"
                    s_name = req.supplier.name if req.supplier else "Supplier"
                    notifications.append({
                        "id": notif_id,
                        "type": "procurement_approval",
                        "title": f"AI Agent drafted reorder for {p_name} (₹{float(req.total_amount or 0.0):,.2f}) — awaiting payment approval",
                        "time": f"{req.recommended_qty} units from {s_name} • Click to review",
                        "requestId": req.id,
                        "productName": p_name,
                        "supplierName": s_name,
                        "total": round(float(req.total_amount or 0.0), 2),
                        "status": "Pending Approval",
                    })
        except Exception:
            for pa in _procurement_alerts:
                if pa["id"] not in _dismissed_ids and pa["id"] not in seen_proc_ids:
                    notifications.append(pa)

    # 4. Incoming customer orders awaiting supplier/manager acceptance (with eager loading)
    pending_orders = (
        db.query(models.Order)
        .options(joinedload(models.Order.items).joinedload(models.OrderItem.product))
        .filter(models.Order.status == "Pending")
        .order_by(models.Order.date.desc())
        .limit(20)
        .all()
    )
    for o in pending_orders:
        notif_id = f"notif_order_{o.id}"
        if notif_id not in _dismissed_ids:
            item_summary = ", ".join([f"{it.quantity}x {it.product.name if it.product else 'Item'}" for it in o.items]) if o.items else "Order items"
            notifications.append({
                "id": notif_id,
                "type": "order_pending",
                "title": f"Incoming Order {o.invoice} from {o.customer} (₹{o.total:,.2f})",
                "time": f"Awaiting manager acceptance • {item_summary}",
                "orderId": o.id,
                "invoice": o.invoice,
                "customer": o.customer,
                "total": o.total,
            })

    # 5. Overdue billing invoices (auto-sync overdue status first)
    try:
        from backend.routers.billing import mark_overdue_invoices
        mark_overdue_invoices(db)
    except Exception:
        pass

    overdue_invoices = (
        db.query(models.Invoice)
        .filter(models.Invoice.status == "overdue")
        .order_by(models.Invoice.due_date.asc())
        .all()
    )
    for inv in overdue_invoices:
        notif_id = f"notif_inv_overdue_{inv.id}"
        if notif_id not in _dismissed_ids:
            balance = max(0.0, round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2))
            days_late = max(1, (now - inv.due_date).days) if inv.due_date else 1
            label = "Supplier bill" if (inv.bill_type == "supplier_payable") else "Invoice"
            prep = "to" if (inv.bill_type == "supplier_payable") else "for"
            notifications.append({
                "id": notif_id,
                "type": "invoice_overdue",
                "title": f"{label} {inv.invoice_number} {prep} {inv.customer_name} is {days_late}d overdue (₹{balance:,.2f})",
                "time": f"Due {inv.due_date.strftime('%Y-%m-%d') if inv.due_date else 'Past due'} • AI Risk: {inv.ai_risk_score}%",
                "invoiceId": inv.id,
                "invoiceNumber": inv.invoice_number,
                "customer": inv.customer_name,
                "balanceDue": balance,
                "aiRiskScore": inv.ai_risk_score,
            })

    # 5b. Recent customer payments received (real-time alert + DB fallback for recent 3 days)
    seen_payment_notif_ids = set()
    for p_alert in _recent_payment_alerts:
        if p_alert["id"] not in _dismissed_ids:
            seen_payment_notif_ids.add(p_alert["id"])
            notifications.append(p_alert)
    try:
        recent_cutoff = now - timedelta(days=3)
        recent_pmts = (
            db.query(models.Payment)
            .join(models.Invoice, models.Payment.invoice_id == models.Invoice.id)
            .options(joinedload(models.Payment.invoice).joinedload(models.Invoice.order))
            .filter(
                models.Payment.payment_date >= recent_cutoff,
                or_(
                    models.Payment.transaction_direction == "inflow",
                    models.Invoice.bill_type == "customer_receivable",
                    models.Invoice.bill_type.is_(None),
                ),
            )
            .order_by(models.Payment.payment_date.desc())
            .limit(10)
            .all()
        )
        for pmt in recent_pmts:
            notif_id = f"notif_payment_{pmt.id}"
            if notif_id not in _dismissed_ids and notif_id not in seen_payment_notif_ids and pmt.invoice:
                inv_ref = pmt.invoice.invoice_number
                ord_ref = pmt.invoice.order.invoice if pmt.invoice.order else None
                ref_label = f"Order #{ord_ref}" if ord_ref else f"Invoice #{inv_ref}"
                notifications.append({
                    "id": notif_id,
                    "type": "payment_received",
                    "title": f"Customer {pmt.invoice.customer_name} paid ₹{float(pmt.amount):,.2f} for {ref_label}",
                    "time": pmt.payment_date.strftime("%Y-%m-%d %H:%M UTC") if pmt.payment_date else "Recently",
                    "invoiceId": pmt.invoice_id,
                    "invoiceNumber": inv_ref,
                    "orderInvoice": ord_ref,
                    "customer": pmt.invoice.customer_name,
                    "amount": round(float(pmt.amount or 0.0), 2),
                })
    except Exception:
        pass

    # 6. High-severity billing anomalies (duplicates, tax mismatches, price deviations)
    try:
        from backend.services.billing_ai import detect_billing_anomalies
        billing_anom_res = detect_billing_anomalies(db)
        for anom in billing_anom_res.anomalies:
            if anom.severity == "high" and anom.id not in _dismissed_ids:
                notifications.append({
                    "id": anom.id,
                    "type": "billing_anomaly",
                    "title": f"Billing Alert ({anom.type.replace('_', ' ').title()}): {anom.invoiceNumber}",
                    "time": anom.message,
                    "invoiceId": anom.invoiceId,
                    "invoiceNumber": anom.invoiceNumber,
                    "customer": anom.customerName,
                    "severity": anom.severity,
                    "amountInvolved": anom.amountInvolved,
                })
    except Exception:
        pass

    _notif_cache[cache_key] = notifications
    _notif_cache_time = now_ts
    return notifications

@router.delete("/{notification_id}")
def dismiss_notification(notification_id: str):
    _dismissed_ids.add(notification_id)
    invalidate_notifications_cache()
    return {"status": "ok", "dismissed": notification_id}

@router.delete("")
def clear_all_notifications(
    customer: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    invalidate_notifications_cache()
    current_items = get_notifications(customer=customer, db=db, current_user=current_user)
    for item in current_items:
        if item.get("id"):
            _dismissed_ids.add(item["id"])
    invalidate_notifications_cache()
    return {"status": "ok", "cleared": len(current_items), "message": "All notifications cleared"}
