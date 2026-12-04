import html
import json
import logging
import os
import re
import threading
import time
import uuid
from collections import deque
from datetime import datetime
from typing import Any, Dict, Generator, List, Optional, Tuple
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

try:
    from groq import Groq
except ImportError:
    Groq = None

import backend.models.core as models
from backend.services.billing_ai import forecast_cash_inflow, score_invoice_risk
from backend.services.forecasting import get_inventory_risks

logger = logging.getLogger("stockpilot.ai.agent")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)

_log_lock = threading.Lock()
_agent_request_logs: deque = deque(maxlen=100)


def _record_agent_log(
    prompt: str,
    tools_called: List[str],
    latency_ms: float,
    stream: bool,
    used_groq: bool,
    action_type: Optional[str] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "promptPreview": (prompt or "")[:120],
        "toolsCalled": tools_called,
        "latencyMs": round(latency_ms, 2),
        "stream": stream,
        "usedGroq": used_groq,
        "actionType": action_type,
        "error": error,
    }
    with _log_lock:
        _agent_request_logs.appendleft(entry)

    if error:
        logger.warning(
            "agent_turn stream=%s latency_ms=%.2f tools=%s error=%s",
            stream,
            latency_ms,
            tools_called,
            error,
        )
    else:
        logger.info(
            "agent_turn stream=%s used_groq=%s latency_ms=%.2f tools=%s action=%s",
            stream,
            used_groq,
            latency_ms,
            tools_called,
            action_type,
        )
    return entry


def get_agent_logs(limit: int = 20) -> List[Dict[str, Any]]:
    with _log_lock:
        return list(_agent_request_logs)[: max(1, limit)]


# ---------------------------------------------------------------------------
# Inventory & Order Tools
# ---------------------------------------------------------------------------

def tool_get_stock_status(query: str, db: Session) -> Dict[str, Any]:
    q = query.strip()
    product = db.query(models.Product).filter(
        (models.Product.sku.ilike(f"%{q}%")) | (models.Product.name.ilike(f"%{q}%"))
    ).first()

    if not product:
        return {"found": False, "message": f"I couldn't find any product matching '{query}' in our catalog."}

    cat_name = product.category_obj.name if product.category_obj else "General"
    sup_name = product.supplier_obj.name if product.supplier_obj else "Direct Vendor"
    status = "OUT OF STOCK" if product.quantity <= 0 else "LOW STOCK" if product.quantity <= product.reorder_level else "IN STOCK"

    return {
        "found": True,
        "sku": product.sku,
        "name": product.name,
        "quantity": product.quantity,
        "reorderLevel": product.reorder_level,
        "price": product.price,
        "cost": product.cost,
        "category": cat_name,
        "supplier": sup_name,
        "status": status,
        "message": (
            f"**{product.name}** (`{product.sku}`):\n"
            f"• Current Stock: **{product.quantity} units** ({status})\n"
            f"• Reorder Threshold: {product.reorder_level} units\n"
            f"• Unit Price: ₹{product.price:.2f} (Cost: ₹{product.cost:.2f})\n"
            f"• Preferred Supplier: {sup_name}"
        ),
    }


def tool_list_low_stock(db: Session) -> Dict[str, Any]:
    products = db.query(models.Product).filter(models.Product.quantity <= models.Product.reorder_level).all()
    if not products:
        return {
            "count": 0,
            "message": "Excellent news! All products are currently stocked comfortably above their minimum reorder levels.",
        }

    lines = [f"Found **{len(products)} products** at or below reorder threshold:"]
    for p in products:
        tag = "🔴 OUT" if p.quantity <= 0 else "🟡 LOW"
        lines.append(f"• `{p.sku}` **{p.name}**: {p.quantity} on hand (min {p.reorder_level}) [{tag}]")

    return {
        "count": len(products),
        "items": [{"sku": p.sku, "name": p.name, "quantity": p.quantity, "min": p.reorder_level} for p in products],
        "message": "\n".join(lines),
    }


def tool_get_inventory_summary(db: Session) -> Dict[str, Any]:
    products = db.query(models.Product).all()
    total_val = sum((p.quantity or 0) * (p.price or 0) for p in products)
    low_stock = sum(1 for p in products if 0 < (p.quantity or 0) <= (p.reorder_level or 10))
    out_stock = sum(1 for p in products if (p.quantity or 0) <= 0)
    sales = db.query(models.Order).count()
    revenue = sum((o.total or 0) for o in db.query(models.Order).all())

    return {
        "totalValue": total_val,
        "totalProducts": len(products),
        "revenue": revenue,
        "message": (
            f"📊 **Current Warehouse Summary:**\n"
            f"• Total Inventory Valuation: **₹{total_val:,.2f}**\n"
            f"• Active SKUs: **{len(products)} products**\n"
            f"• Stock Health: {len(products) - low_stock - out_stock} healthy, {low_stock} low stock, {out_stock} out of stock\n"
            f"• Total Sales Volume: **₹{revenue:,.2f}** across {sales} orders."
        ),
    }


def tool_run_procurement_scan(db: Session) -> Dict[str, Any]:
    from backend.services.procurement_agent import run_autonomous_reorder_scan, list_procurement_requests

    scan_res = run_autonomous_reorder_scan(db=db)
    pending = list_procurement_requests(db=db, status_filter="pending_admin_approval")
    pending_reqs = pending.get("requests") or []

    created_count = int(scan_res.get("createdCount") or 0)
    lines = [
        f"🤖 **Autonomous Procurement Scan Complete:** drafted **{created_count}** new reorder request{'s' if created_count != 1 else ''}. "
        f"Total pending Admin payment approvals: **{pending.get('pendingCount', 0)}**."
    ]
    for req in pending_reqs[:5]:
        lines.append(
            f"• **{req['productName']}** (`{req['sku']}`): Stock {req['currentStock']} (ROP {req['reorderPoint']}) → "
            f"Drafted **{req['recommendedQty']} units** from **{req['supplierName']}** for **₹{req['totalAmount']:,.2f}** (`{req['poNumber']}` / `{req['billNumber']}`)"
        )
    if pending_reqs:
        top = pending_reqs[0]
        return {
            "success": True,
            "action": {
                "type": "PROCUREMENT_APPROVAL",
                "requestId": top["id"],
                "productName": top["productName"],
                "sku": top["sku"],
                "supplierName": top["supplierName"],
                "quantity": top["recommendedQty"],
                "totalAmount": top["totalAmount"],
                "billNumber": top.get("billNumber"),
                "poNumber": top.get("poNumber"),
                "reasoning": top.get("aiReasoning"),
            },
            "message": "\n".join(lines),
        }
    return {"success": True, "message": "\n".join(lines)}


def tool_draft_purchase_order(product_query: str, quantity: int, db: Session) -> Dict[str, Any]:
    q = (product_query or "").strip()
    product = None
    if q:
        product = db.query(models.Product).filter(
            (models.Product.sku.ilike(f"%{q}%")) | (models.Product.name.ilike(f"%{q}%"))
        ).first()

    if not product and not q:
        # Auto-pick highest-risk item needing reorder
        risks = get_inventory_risks(db)
        top_need = next((i for i in risks.allItems if i.recommendedOrderQty > 0), None)
        if top_need:
            product = db.query(models.Product).filter(models.Product.id == top_need.productId).first()
            quantity = top_need.recommendedOrderQty

    if not product:
        return {"success": False, "message": f"Cannot draft PO: Product '{product_query}' was not found in catalog."}

    sup = product.supplier_obj
    sup_name = sup.name if sup else "Primary Vendor"
    total_cost = round(float(product.cost or 0.0) * quantity, 2)

    return {
        "success": True,
        "action": {
            "type": "APPROVE_PO",
            "productId": product.id,
            "sku": product.sku,
            "productName": product.name,
            "supplierName": sup_name,
            "quantity": quantity,
            "estimatedCost": total_cost,
        },
        "message": (
            f"I have prepared a draft Purchase Order for you:\n"
            f"• **Product**: {product.name} (`{product.sku}`)\n"
            f"• **Quantity**: {quantity} units\n"
            f"• **Supplier**: {sup_name}\n"
            f"• **Total Estimated Cost**: **₹{total_cost:,.2f}**\n\n"
            f"Click the confirmation button below to submit this order directly into the database."
        ),
    }


def tool_execute_purchase_order(product_id: str, quantity: int, db: Session) -> Dict[str, Any]:
    prod = db.query(models.Product).filter(models.Product.id == product_id).first()
    if not prod:
        return {"success": False, "message": "Product not found."}

    sup = prod.supplier_obj or db.query(models.Supplier).first()
    po_num = f"PO-{5580 + db.query(models.PurchaseOrder).count() + 1}"
    while db.query(models.PurchaseOrder).filter(models.PurchaseOrder.po_number == po_num).first():
        po_num = f"PO-{uuid.uuid4().hex[:6].upper()}"
    total_cost = round(float(prod.cost or 0.0) * quantity, 2)

    new_po = models.PurchaseOrder(
        id=f"pu_{uuid.uuid4().hex[:8]}",
        po_number=po_num,
        supplier_id=sup.id if sup else None,
        total=total_cost,
        status="Pending",
        date=datetime.utcnow(),
    )
    db.add(new_po)

    po_item = models.PurchaseOrderItem(
        id=f"poi_{uuid.uuid4().hex[:8]}",
        po_id=new_po.id,
        product_id=prod.id,
        quantity=quantity,
        cost=prod.cost,
    )
    db.add(po_item)
    db.commit()

    try:
        from backend.routers.purchases import invalidate_purchases_cache
        from backend.routers.dashboard import invalidate_dashboard_cache
        invalidate_purchases_cache()
        invalidate_dashboard_cache()
    except Exception:
        pass

    return {
        "success": True,
        "poNumber": po_num,
        "message": f"✅ Purchase Order **{po_num}** successfully issued to **{sup.name if sup else 'Supplier'}** for **{quantity} units** (₹{total_cost:,.2f}). It is now tracked in your Purchases ledger.",
    }


def tool_list_pending_orders(db: Session) -> Dict[str, Any]:
    pending = db.query(models.Order).filter(models.Order.status == "Pending").order_by(models.Order.date.desc()).all()
    if not pending:
        return {
            "count": 0,
            "message": "All customer orders have been reviewed and accepted! There are currently no pending orders.",
        }

    lines = [f"Found **{len(pending)} pending customer orders** awaiting your acceptance:"]
    for o in pending:
        item_names = [f"{i.quantity}x {i.product.name if i.product else 'Item'}" for i in o.items]
        summary = ", ".join(item_names) if item_names else f"{len(o.items)} item(s)"
        lines.append(f"• **{o.invoice}** from **{o.customer}** — {summary} (₹{o.total:,.2f})")

    first_pending = pending[0]
    return {
        "count": len(pending),
        "action": {
            "type": "ACCEPT_ORDER",
            "invoice": first_pending.invoice,
            "orderId": first_pending.id,
            "customer": first_pending.customer,
            "total": first_pending.total,
        },
        "message": "\n".join(lines),
    }


def tool_accept_customer_order(query: str, db: Session) -> Dict[str, Any]:
    q = query.strip()
    order = db.query(models.Order).filter(
        (models.Order.invoice.ilike(f"%{q}%")) | (models.Order.customer.ilike(f"%{q}%"))
    ).filter(models.Order.status == "Pending").first()

    if not order:
        already = db.query(models.Order).filter(
            (models.Order.invoice.ilike(f"%{q}%")) | (models.Order.customer.ilike(f"%{q}%"))
        ).first()
        if already:
            return {"message": f"Order **{already.invoice}** from **{already.customer}** is already `{already.status}`."}
        return {"message": f"No pending customer order found matching '{query}'."}

    for item in order.items:
        prod = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if prod:
            if prod.quantity < item.quantity:
                return {
                    "message": f"❌ Cannot accept order **{order.invoice}**: Insufficient stock for **{prod.name}**. Available: {prod.quantity}, Required: {item.quantity}."
                }
            prod.quantity -= item.quantity
            tx = models.InventoryTransaction(
                id=f"tx_{uuid.uuid4().hex[:8]}",
                product_id=prod.id,
                type="stock-out",
                quantity_change=-item.quantity,
                timestamp=datetime.utcnow(),
                notes=f"Supplier accepted customer order {order.invoice} for {order.customer}",
            )
            db.add(tx)

    order.status = "Accepted"

    customer = db.query(models.Customer).filter(models.Customer.name.ilike(order.customer.strip())).first()
    if customer:
        customer.total_orders = (customer.total_orders or 0) + 1
        customer.total_spent = round((customer.total_spent or 0.0) + order.total, 2)
        customer.last_order_date = datetime.utcnow()

    db.commit()
    db.refresh(order)

    try:
        from backend.routers.orders import invalidate_sales_cache
        invalidate_sales_cache()
    except Exception:
        pass

    return {
        "success": True,
        "invoice": order.invoice,
        "message": f"✅ Order **{order.invoice}** from **{order.customer}** has been accepted! Product stock deducted from inventory ledger.",
    }


# ---------------------------------------------------------------------------
# New Inventory ML & Billing AI Tools
# ---------------------------------------------------------------------------

def tool_query_stockout_risks(db: Session) -> Dict[str, Any]:
    """Queries ML stockout risk scores, dynamic ROPs, and drafts a PO for the riskiest SKU."""
    risks = get_inventory_risks(db)
    top_items = [i for i in risks.allItems if i.riskScore >= 25 or i.recommendedOrderQty > 0][:5]
    if not top_items:
        return {
            "summary": risks.summary.model_dump(),
            "message": f"✅ **Stockout Risk Low**: Average catalog risk score is **{risks.summary.averageRiskScore}%** across {risks.summary.totalProductsAnalyzed} SKUs.",
        }

    lines = [
        f"⚠️ **Inventory Stockout Risk Intelligence** (Catalog Avg Risk: **{risks.summary.averageRiskScore}%**, Critical: **{risks.summary.criticalRiskCount}**):"
    ]
    for item in top_items:
        lines.append(
            f"• `{item.sku}` **{item.productName}** — Risk: **{item.riskScore}% ({item.riskTier})** | "
            f"Stock: {item.currentStock} vs Dynamic ROP: {item.dynamicReorderPoint} | "
            f"Depletion: {'OUT' if item.daysUntilStockout == 0 else f'{item.daysUntilStockout}d'}"
            + (f" | Suggested PO: **+{item.recommendedOrderQty} units**" if item.recommendedOrderQty > 0 else "")
        )

    action = None
    first_po_target = next((i for i in top_items if i.recommendedOrderQty > 0), None)
    if first_po_target:
        action = {
            "type": "APPROVE_PO",
            "productId": first_po_target.productId,
            "sku": first_po_target.sku,
            "productName": first_po_target.productName,
            "supplierName": first_po_target.supplier,
            "quantity": first_po_target.recommendedOrderQty,
            "estimatedCost": first_po_target.estimatedOrderCost,
        }

    return {
        "summary": risks.summary.model_dump(),
        "items": [i.model_dump() for i in top_items],
        "action": action,
        "message": "\n".join(lines),
    }


def tool_query_dead_stock_markdowns(db: Session) -> Dict[str, Any]:
    """Queries dead-stock & slow-moving SKUs and recommends optimal markdown discount tiers."""
    risks = get_inventory_risks(db)
    candidates = [i for i in risks.allItems if i.isDeadStock or i.isSlowMoving]
    candidates.sort(key=lambda x: -x.tiedUpCapital)
    if not candidates:
        return {
            "deadStockCount": 0,
            "message": "✅ **No Dead-Stock Detected**: Inventory turnover is healthy across all active SKUs.",
        }

    lines = [
        f"🏷️ **Dead-Stock & Markdown Recommendations** ({risks.summary.deadStockCount} dead-stock, {risks.summary.slowMovingCount} slow-moving | Capital at risk: **₹{risks.summary.deadStockCapitalAtRisk:,.2f}**):"
    ]
    for item in candidates[:6]:
        tier = item.recommendedMarkdownTier or f"{item.recommendedDiscountPct}% Off"
        lines.append(
            f"• `{item.sku}` **{item.productName}** ({item.currentStock} units, sell-through {item.sellThroughRate * 100:.1f}%, "
            f"tied capital ₹{item.tiedUpCapital:,.2f}) → **{tier}**"
        )

    return {
        "deadStockCount": risks.summary.deadStockCount,
        "capitalAtRisk": risks.summary.deadStockCapitalAtRisk,
        "items": [i.model_dump() for i in candidates[:6]],
        "message": "\n".join(lines),
    }


def tool_query_overdue_and_risk(customer_query: Optional[str], db: Session) -> Dict[str, Any]:
    """Queries overdue invoices, customer payment risk scores, and 30-day projected cash inflow."""
    try:
        from backend.routers.billing import mark_overdue_invoices
        mark_overdue_invoices(db)
    except Exception:
        pass

    invoices_q = (
        db.query(models.Invoice)
        .options(joinedload(models.Invoice.customer))
        .filter(
            models.Invoice.status != "cancelled",
            or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
        )
    )
    if customer_query:
        invoices_q = invoices_q.filter(models.Invoice.customer_name.ilike(f"%{customer_query.strip()}%"))
    invoices = invoices_q.order_by(models.Invoice.due_date.asc()).all()

    cashflow = forecast_cash_inflow(db)
    bucket_30 = cashflow.buckets[0] if cashflow.buckets else None
    projected_30d = bucket_30.expectedCollection if bucket_30 else 0.0

    overdue_list = [inv for inv in invoices if inv.status == "overdue"]
    open_list = [inv for inv in invoices if inv.status in ("sent", "partial", "overdue")]

    risk_rows = []
    for inv in open_list:
        balance = max(0.0, round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2))
        risk_eval = score_invoice_risk(inv, db)
        risk_rows.append({
            "invoiceId": inv.id,
            "invoiceNumber": inv.invoice_number,
            "customerName": inv.customer_name,
            "status": inv.status,
            "balanceDue": balance,
            "dueDate": inv.due_date.strftime("%Y-%m-%d") if inv.due_date else "",
            "riskScore": risk_eval.riskScore,
            "riskLabel": risk_eval.riskLabel,
            "suggestedTerms": risk_eval.suggestedPaymentTerms,
        })

    lines = [
        f"💳 **Accounts Receivable & Payment Risk Intelligence:**",
        f"• **30-Day Projected Cash Inflow**: **₹{projected_30d:,.2f}** (Total Open AR: ₹{cashflow.totalOpenReceivables:,.2f})",
        f"• **Overdue Invoices**: **{len(overdue_list)}** | Open Invoices Tracked: **{len(open_list)}**",
    ]
    if risk_rows:
        lines.append("\n**Open & Overdue Invoices by Risk:**")
        for r in sorted(risk_rows, key=lambda x: -x["riskScore"])[:6]:
            tag = "🔴 OVERDUE" if r["status"] == "overdue" else f"🟡 {r['status'].upper()}"
            lines.append(
                f"• `{r['invoiceNumber']}` **{r['customerName']}** — ₹{r['balanceDue']:,.2f} due ({r['dueDate']}) | "
                f"Risk: **{r['riskScore']}/100 ({r['riskLabel']})** [{tag}]"
            )
    else:
        lines.append("• All matching invoices are settled!")

    return {
        "projectedCash30d": projected_30d,
        "totalOpenReceivables": cashflow.totalOpenReceivables,
        "overdueCount": len(overdue_list),
        "invoices": risk_rows,
        "message": "\n".join(lines),
    }


def tool_draft_dunning_email(target_query: str, db: Session) -> Dict[str, Any]:
    """Drafts a personalized payment reminder / dunning email for an overdue or open customer invoice."""
    try:
        from backend.routers.billing import mark_overdue_invoices
        mark_overdue_invoices(db)
    except Exception:
        pass

    q = (target_query or "").strip()
    inv = None
    if q:
        inv = (
            db.query(models.Invoice)
            .options(joinedload(models.Invoice.customer), joinedload(models.Invoice.items))
            .filter(
                (models.Invoice.invoice_number.ilike(f"%{q}%"))
                | (models.Invoice.customer_name.ilike(f"%{q}%"))
            )
            .filter(
                models.Invoice.status.in_(["overdue", "unpaid", "partial", "sent"]),
                or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
            )
            .order_by(models.Invoice.due_date.asc())
            .first()
        )
    if not inv:
        inv = (
            db.query(models.Invoice)
            .options(joinedload(models.Invoice.customer), joinedload(models.Invoice.items))
            .filter(
                models.Invoice.status == "overdue",
                or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
            )
            .order_by(models.Invoice.due_date.asc())
            .first()
        )
    if not inv:
        inv = (
            db.query(models.Invoice)
            .options(joinedload(models.Invoice.customer), joinedload(models.Invoice.items))
            .filter(
                models.Invoice.status.in_(["unpaid", "partial", "sent"]),
                or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
            )
            .order_by(models.Invoice.due_date.asc())
            .first()
        )

    if not inv:
        return {"found": False, "message": "✅ There are currently no overdue or open unpaid invoices requiring a payment reminder."}

    now = datetime.utcnow()
    balance = max(0.0, round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2))
    days_overdue = max(0, (now - inv.due_date).days) if inv.due_date else 0
    risk_eval = score_invoice_risk(inv, db, now=now)
    to_email = inv.customer.email if (inv.customer and inv.customer.email) else "accounts-payable@customer.local"
    due_str = inv.due_date.strftime("%Y-%m-%d") if inv.due_date else "upon receipt"

    if risk_eval.riskLabel == "High" or days_overdue >= 7:
        subject = f"URGENT Payment Reminder: Invoice {inv.invoice_number} ({days_overdue}d Overdue — ₹{balance:,.2f})"
        body = (
            f"Dear {inv.customer_name} Accounts Payable Team,\n\n"
            f"This is an urgent reminder regarding Invoice {inv.invoice_number}, which was due on {due_str} "
            f"({days_overdue} day(s) past due) with an outstanding balance of ₹{balance:,.2f}.\n\n"
            f"Please remit payment within 48 hours via wire transfer or UPI and reply with the payment reference. "
            f"Note that upcoming orders may require {risk_eval.suggestedPaymentTerms} until the balance is cleared.\n\n"
            f"Regards,\nStockPilot Billing & Finance Team"
        )
    else:
        subject = f"Friendly Payment Reminder: Invoice {inv.invoice_number} (₹{balance:,.2f} Due)"
        body = (
            f"Hi {inv.customer_name} Team,\n\n"
            f"Hope you're doing well! We're checking in on Invoice {inv.invoice_number} "
            f"(due {due_str}) with a remaining balance of ₹{balance:,.2f}.\n\n"
            f"If payment has already been scheduled, please disregard this note. Otherwise, we recommend "
            f"{risk_eval.suggestedPaymentTerms} for smooth processing.\n\n"
            f"Thank you for your business,\nStockPilot Finance Team"
        )

    dunning_payload = {
        "invoiceId": inv.id,
        "invoiceNumber": inv.invoice_number,
        "toCustomer": inv.customer_name,
        "toEmail": to_email,
        "balanceDue": balance,
        "daysOverdue": days_overdue,
        "riskScore": risk_eval.riskScore,
        "riskLabel": risk_eval.riskLabel,
        "subject": subject,
        "body": body,
    }

    return {
        "found": True,
        "dunningEmail": dunning_payload,
        "action": {
            "type": "SEND_PAYMENT_REMINDER",
            **dunning_payload,
        },
        "message": (
            f"✉️ **Draft Payment Reminder Email** (`{inv.invoice_number}` — Risk: **{risk_eval.riskScore}/100 {risk_eval.riskLabel}**)\n"
            f"• **To**: {inv.customer_name} (`{to_email}`)\n"
            f"• **Subject**: {subject}\n\n"
            f"{body}"
        ),
    }


# ---------------------------------------------------------------------------
# Groq Tool Definitions & Dispatch
# ---------------------------------------------------------------------------

GROQ_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_overdue_and_risk",
            "description": "Query overdue/open invoices, customer late-payment risk scores, and 30-day projected cash inflow.",
            "parameters": {
                "type": "object",
                "properties": {"customer_query": {"type": "string", "description": "Optional customer name filter"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_dunning_email",
            "description": "Draft a personalized payment reminder / dunning email for an overdue customer or invoice number.",
            "parameters": {
                "type": "object",
                "properties": {"target_query": {"type": "string", "description": "Invoice number (e.g. BILL-1003) or customer name"}},
                "required": ["target_query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_stockout_risks",
            "description": "Query ML stockout risk scores (0-100%), dynamic reorder points, and suggested POs for high-risk SKUs.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "query_dead_stock_markdowns",
            "description": "Detect dead-stock and slow-moving SKUs with sell-through rate and recommended markdown discount tiers.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "draft_purchase_order",
            "description": "Prepare a draft Purchase Order confirmation card (APPROVE_PO) for a product without writing to DB yet.",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_query": {"type": "string", "description": "Product name or SKU"},
                    "quantity": {"type": "integer", "description": "Units to reorder"},
                },
                "required": ["product_query", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_low_stock",
            "description": "List all products currently at or below their minimum reorder threshold.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_stock_status",
            "description": "Get live stock, price, cost, and supplier for a specific product name or SKU.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Product name or SKU"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_inventory_summary",
            "description": "Get overall warehouse inventory valuation, SKU counts, and sales volume summary.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_pending_orders",
            "description": "List incoming Pending customer sales orders awaiting manager approval.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "accept_customer_order",
            "description": "Accept a pending customer order by invoice number or customer name and deduct warehouse stock.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Order invoice (e.g. INV-10245) or customer name"}},
                "required": ["query"],
            },
        },
    },
]


def _execute_named_tool(name: str, args: Dict[str, Any], db: Session) -> Dict[str, Any]:
    if name == "query_overdue_and_risk":
        return tool_query_overdue_and_risk(args.get("customer_query"), db)
    if name == "draft_dunning_email":
        return tool_draft_dunning_email(args.get("target_query", ""), db)
    if name == "query_stockout_risks":
        return tool_query_stockout_risks(db)
    if name == "query_dead_stock_markdowns":
        return tool_query_dead_stock_markdowns(db)
    if name == "draft_purchase_order":
        return tool_draft_purchase_order(args.get("product_query", ""), int(args.get("quantity", 25)), db)
    if name == "list_low_stock":
        return tool_list_low_stock(db)
    if name == "get_stock_status":
        return tool_get_stock_status(args.get("query", ""), db)
    if name == "get_inventory_summary":
        return tool_get_inventory_summary(db)
    if name == "list_pending_orders":
        return tool_list_pending_orders(db)
    if name == "accept_customer_order":
        return tool_accept_customer_order(args.get("query", ""), db)
    return {"message": f"Unknown tool '{name}'."}


def query_groq_llm(user_prompt: str, db: Session) -> Optional[Tuple[Dict[str, Any], List[str]]]:
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not Groq or not api_key or "your_" in api_key:
        return None

    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()

    try:
        products = db.query(models.Product).all()
        categories = db.query(models.Category).all()
        suppliers = db.query(models.Supplier).all()
        pending_orders = db.query(models.Order).filter(models.Order.status == "Pending").all()
        overdue_invoices = (
            db.query(models.Invoice)
            .filter(
                models.Invoice.status == "overdue",
                or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
            )
            .all()
        )

        total_val = sum((p.quantity or 0) * (p.price or 0) for p in products)
        low_stock_prods = [p for p in products if 0 < (p.quantity or 0) <= (p.reorder_level or 10)]
        out_of_stock_prods = [p for p in products if (p.quantity or 0) <= 0]

        catalog_summary = [
            f"- SKU: {p.sku} | Name: {p.name} | Qty: {p.quantity} | MinReorder: {p.reorder_level} | Price: ₹{p.price:.2f} | Cost: ₹{p.cost:.2f}"
            for p in products[:40]
        ]
        catalog_str = "\n".join(catalog_summary) if catalog_summary else "No products in catalog yet."
        overdue_str = "\n".join(
            f"- {inv.invoice_number} | Customer: {inv.customer_name} | Balance: ₹{max(0.0, inv.total_amount - inv.amount_paid):.2f} | Risk: {inv.ai_risk_score}%"
            for inv in overdue_invoices[:15]
        ) or "None"

        system_prompt = f"""You are StockPilot AI Copilot, an autonomous inventory, supply chain, and billing operations assistant.
You have direct tool access to the live database, ML demand forecasting, billing risk scoring, and cash-flow projections.

DOMAIN RULES:
1. Answer questions strictly related to warehouse inventory, demand forecasting, stockout risk, dead-stock markdowns, suppliers, purchase orders, sales orders, billing, invoices, overdue receivables, payment risk, dunning emails, and cash-flow forecasting.
2. For off-topic questions unrelated to warehouse/billing operations, politely refuse and guide the user back to inventory or billing tasks.
3. Base all numbers strictly on the live database context or tool outputs. Never fabricate SKUs, invoices, prices, or amounts.
4. Prefer calling the appropriate tool whenever the user asks about overdue invoices, cashflow, dunning emails, stockout risks, dead-stock markdowns, low stock, or drafting a PO.

LIVE SNAPSHOT:
• Active SKUs: {len(products)} | Inventory Valuation: ₹{total_val:,.2f}
• Low Stock: {len(low_stock_prods)} | Out of Stock: {len(out_of_stock_prods)}
• Categories ({len(categories)}): {', '.join(c.name for c in categories) if categories else 'None'}
• Suppliers ({len(suppliers)}): {', '.join(s.name for s in suppliers) if suppliers else 'None'}
• Pending Customer Orders: {len(pending_orders)} | Overdue Invoices: {len(overdue_invoices)}

CATALOG SNAPSHOT:
{catalog_str}

OVERDUE INVOICES SNAPSHOT:
{overdue_str}
"""

        client = Groq(api_key=api_key)
        response = client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=model_name,
            tools=GROQ_TOOLS,
            tool_choice="auto",
            temperature=0.0,
            max_tokens=900,
        )

        msg = response.choices[0].message
        tool_calls = getattr(msg, "tool_calls", None) or []
        tools_called: List[str] = []

        if tool_calls:
            # Execute the first/primary tool call cleanly to preserve structured action/dunning payloads
            tc = tool_calls[0]
            fn_name = tc.function.name
            try:
                fn_args = json.loads(tc.function.arguments or "{}")
            except Exception:
                fn_args = {}
            tools_called.append(fn_name)
            result = _execute_named_tool(fn_name, fn_args, db)
            return result, tools_called

        content = msg.content or ""
        action = None
        po_match = re.search(r"ACTION_PO:(\{.*?\})", content, re.DOTALL)
        if po_match:
            try:
                data = json.loads(po_match.group(1))
                data["type"] = "APPROVE_PO"
                action = data
                content = content.replace(po_match.group(0), "").strip()
            except Exception:
                pass

        order_match = re.search(r"ACTION_ORDER:(\{.*?\})", content, re.DOTALL)
        if order_match:
            try:
                data = json.loads(order_match.group(1))
                data["type"] = "ACCEPT_ORDER"
                action = data
                content = content.replace(order_match.group(0), "").strip()
            except Exception:
                pass

        return {"message": content, "action": action}, tools_called
    except Exception as e:
        logger.warning("Groq Copilot API error, falling back to local tools: %s", e)
        return None


# ---------------------------------------------------------------------------
# Deterministic Local Tool Dispatcher (Zero-dependency fallback)
# ---------------------------------------------------------------------------

def _dispatch_local_tools(user_prompt: str, db: Session) -> Tuple[Dict[str, Any], List[str]]:
    text = user_prompt.strip().lower()

    # 0. Autonomous Procurement Agent Scan & Admin Payment Approvals
    if any(k in text for k in ["procurement agent", "autonomous reorder", "auto reorder", "auto-draft", "run scan", "scan stock", "procurement approval", "reorder scan"]):
        return tool_run_procurement_scan(db), ["run_autonomous_reorder_scan"]

    # 1. Dunning / Payment Reminder Email
    if any(k in text for k in ["dunning", "reminder email", "payment reminder", "draft email", "email for overdue", "collection email"]):
        bill_m = re.search(r"bill-?\d+", text, re.IGNORECASE)
        target = bill_m.group(0).upper() if bill_m else re.sub(
            r"(draft|write|send|create|a|an|payment|reminder|dunning|email|for|to|customer|overdue|invoice|please)",
            "",
            text,
        ).strip()
        return tool_draft_dunning_email(target, db), ["draft_dunning_email"]

    # 2. Overdue Invoices, Customer Payment Risk & 30-day Cash Inflow
    if any(k in text for k in ["overdue", "cashflow", "cash flow", "cash inflow", "30-day", "30 day", "payment risk", "receivable", "billing risk", "unpaid invoice"]):
        cust_q = None
        m_for = re.search(r"(?:for|customer)\s+([a-zA-Z0-9\s\.\-]+)$", text)
        if m_for:
            cand = m_for.group(1).strip()
            if cand and cand not in ("overdue", "invoices", "risk", "cashflow"):
                cust_q = cand
        return tool_query_overdue_and_risk(cust_q, db), ["query_overdue_and_risk"]

    # 3. Dead-Stock & Markdown Recommendations
    if any(k in text for k in ["dead stock", "dead-stock", "slow moving", "slow-moving", "markdown", "clearance", "discount tier"]):
        return tool_query_dead_stock_markdowns(db), ["query_dead_stock_markdowns"]

    # 4. Stockout Risk Scores (ML)
    if any(k in text for k in ["stockout risk", "risk score", "inventory risk", "forecast risk", "ml risk"]):
        return tool_query_stockout_risks(db), ["query_stockout_risks"]

    # 5. Accept Customer Order
    if "accept" in text and ("order" in text or "inv" in text or "customer" in text):
        inv_match = re.search(r"inv-?\d+", text, re.IGNORECASE)
        if inv_match:
            order_q = inv_match.group(0).upper()
            if not order_q.startswith("INV-"):
                order_q = "INV-" + order_q.replace("INV", "")
        else:
            order_q = re.sub(r"(accept|order|the|customer|please)", "", text).strip()
            if not order_q:
                first_pending = db.query(models.Order).filter(models.Order.status == "Pending").order_by(models.Order.date.desc()).first()
                if first_pending:
                    order_q = first_pending.invoice
        return tool_accept_customer_order(order_q or "", db), ["accept_customer_order"]

    # 6. Pending Customer Orders
    if any(k in text for k in ["pending order", "customer order", "orders to accept", "pending sales", "incoming order"]):
        return tool_list_pending_orders(db), ["list_pending_orders"]

    # 7. Draft Purchase Order / Reorder Intent
    if ("reorder" in text or "draft po" in text or "buy" in text or "purchase" in text) and not ("last purchase" in text or "purchases" == text):
        qty = 25
        qty_match = re.search(r"\b(\d+)\b", text)
        if qty_match:
            qty = int(qty_match.group(1))
        prod_query = re.sub(r"(reorder|draft po|purchase order|buy|units|pcs|of|for|low stock|low-stock|skus|\d+)", "", text).strip()
        return tool_draft_purchase_order(prod_query, qty, db), ["draft_purchase_order"]

    # 8. Low stock / stockout queries
    if any(k in text for k in ["low stock", "out of stock", "stockout", "what is low", "need reorder", "depleted"]):
        return tool_list_low_stock(db), ["list_low_stock"]

    # 9. Inventory Valuation / Stats queries
    if any(k in text for k in ["total inventory", "valuation", "worth", "how much stock", "summary", "kpi", "stock status"]):
        return tool_get_inventory_summary(db), ["get_inventory_summary"]

    # 10. Specific Product Stock queries
    if any(k in text for k in ["stock of", "quantity of", "how many", "check", "sku", "price of"]) or any(
        p in text for p in ["drill", "grinder", "hammer", "wrench", "goggles", "gloves", "bolt", "anchor", "wire", "outlet", "saw", "tape"]
    ):
        clean = re.sub(r"(what is the|stock of|quantity of|how many|do we have|check|sku|price of|can you|tell me about|\?)", "", text).strip()
        if clean:
            return tool_get_stock_status(clean, db), ["get_stock_status"]

    # 11. Recent Sales / Activity queries
    if any(k in text for k in ["last sale", "latest order", "recent activity", "last purchase", "transactions"]):
        recent = db.query(models.InventoryTransaction).order_by(models.InventoryTransaction.timestamp.desc()).limit(3).all()
        if recent:
            msg = "**Recent Warehouse Ledger Activity:**\n" + "\n".join(
                f"• `{t.type}` {t.product.name if t.product else 'Item'} ({'+' if t.quantity_change > 0 else ''}{t.quantity_change}) — {t.notes or ''}"
                for t in recent
            )
            return {"message": msg}, ["recent_transactions"]

    return {
        "message": (
            "I'm your **StockPilot AI Copilot**. I have real-time access to inventory, ML forecasting, and billing. Ask me to:\n\n"
            "• **Check stock & risks**: *'Show stockout risk scores'* or *'Check PWR-2201'*\n"
            "• **Dead-stock markdowns**: *'Show dead-stock markdown recommendations'*\n"
            "• **Draft POs**: *'Reorder 40 units of Angle Grinder'*\n"
            "• **Billing & cashflow**: *'Show overdue invoices and 30-day cashflow'*\n"
            "• **Dunning emails**: *'Draft a payment reminder email for BILL-1003'*"
        )
    }, []


# ---------------------------------------------------------------------------
# Public Entrypoints (Sync JSON + SSE Streaming)
# ---------------------------------------------------------------------------

def tool_send_payment_reminder(action_payload: Dict[str, Any], db: Session) -> Dict[str, Any]:
    """Execute confirmed payment reminder email dispatch and update invoice status if draft."""
    from backend.services.email_service import send_email

    inv_id = action_payload.get("invoiceId")
    inv_num = action_payload.get("invoiceNumber")
    to_email = str(action_payload.get("toEmail") or "").strip()
    to_customer = str(action_payload.get("toCustomer") or "Customer").strip()
    subject = str(action_payload.get("subject") or f"Payment Reminder: Invoice {inv_num or ''}").strip()
    body = str(action_payload.get("body") or "Please remit payment for your outstanding invoice.").strip()

    inv = None
    if inv_id is not None:
        inv = db.query(models.Invoice).filter(models.Invoice.id == str(inv_id)).first()
    elif inv_num:
        inv = db.query(models.Invoice).filter(models.Invoice.invoice_number == str(inv_num)).first()

    if inv and not to_email and inv.customer and inv.customer.email:
        to_email = inv.customer.email

    if not to_email:
        return {
            "success": False,
            "message": f"Cannot send payment reminder for {inv_num or 'invoice'}: recipient email is missing.",
        }

    safe_body_html = "<br>".join(html.escape(line) for line in body.splitlines())
    html_body = (
        f"<div style='font-family:Arial,sans-serif;line-height:1.5;color:#111827'>"
        f"<p>{safe_body_html}</p>"
        f"<hr style='border:none;border-top:1px solid #e5e7eb;margin:16px 0'>"
        f"<p style='font-size:12px;color:#6b7280'>Sent via StockPilot Billing Copilot</p>"
        f"</div>"
    )
    sent = send_email(to_email, subject, html_body, text_body=body)

    if inv and inv.status == "draft":
        inv.status = "sent"
        db.commit()

    return {
        "success": True,
        "dispatched": bool(sent),
        "invoiceNumber": inv.invoice_number if inv else inv_num,
        "toEmail": to_email,
        "message": (
            f"Payment reminder for **{inv.invoice_number if inv else inv_num}** dispatched to "
            f"**{to_customer}** (`{to_email}`)."
        ),
    }


def _execute_turn_core(
    user_prompt: str,
    db: Session,
    action_payload: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str], bool]:
    if action_payload:
        act_type = action_payload.get("type")
        if act_type == "APPROVE_PO":
            prod_id = action_payload.get("productId")
            qty = int(action_payload.get("quantity", 1))
            return tool_execute_purchase_order(prod_id, qty, db), ["execute_purchase_order"], False
        if act_type == "ACCEPT_ORDER":
            target = action_payload.get("invoice") or action_payload.get("orderId")
            return tool_accept_customer_order(str(target), db), ["accept_customer_order"], False
        if act_type == "SEND_PAYMENT_REMINDER":
            return tool_send_payment_reminder(action_payload, db), ["send_payment_reminder"], False
        if act_type == "PROCUREMENT_APPROVAL":
            from backend.services.procurement_agent import approve_and_pay_procurement_request
            req_id = str(action_payload.get("requestId") or "")
            if not req_id:
                return {"success": False, "message": "Missing procurement requestId."}, ["approve_and_pay_procurement"], False
            res = approve_and_pay_procurement_request(req_id, db=db)
            return {"success": True, "message": f"✅ {res.get('message', 'Supplier paid and Purchase Order finalized.')}"}, ["approve_and_pay_procurement"], False

    groq_res = query_groq_llm(user_prompt, db)
    if groq_res and groq_res[0].get("message"):
        return groq_res[0], groq_res[1], True

    local_res, tools = _dispatch_local_tools(user_prompt, db)
    return local_res, tools, False


def run_agent_turn(user_prompt: str, db: Session, action_payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    start = time.perf_counter()
    tools_called: List[str] = []
    used_groq = False
    try:
        res, tools_called, used_groq = _execute_turn_core(user_prompt, db, action_payload)
        latency_ms = (time.perf_counter() - start) * 1000.0
        action_type = res.get("action", {}).get("type") if isinstance(res.get("action"), dict) else None
        _record_agent_log(user_prompt, tools_called, latency_ms, stream=False, used_groq=used_groq, action_type=action_type)
        return {
            **res,
            "toolsCalled": tools_called,
            "latencyMs": round(latency_ms, 2),
        }
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000.0
        _record_agent_log(user_prompt, tools_called, latency_ms, stream=False, used_groq=used_groq, error=str(exc))
        raise


def stream_agent_turn(
    user_prompt: str,
    db: Session,
    action_payload: Optional[Dict[str, Any]] = None,
) -> Generator[str, None, None]:
    """
    Yields Server-Sent Events (SSE) formatted strings:
      event: meta  -> toolsCalled & usedGroq
      event: token -> incremental text delta chunks
      event: action -> structured action card payload (if present)
      event: done  -> final complete payload with latencyMs
    """
    def _sse(event_name: str, payload: Any) -> str:
        return f"event: {event_name}\ndata: {json.dumps(payload, default=str)}\n\n"

    start = time.perf_counter()
    tools_called: List[str] = []
    used_groq = False
    try:
        res, tools_called, used_groq = _execute_turn_core(user_prompt, db, action_payload)
        full_msg = res.get("message", "")
        action = res.get("action")
        dunning_email = res.get("dunningEmail")

        yield _sse("meta", {"toolsCalled": tools_called, "usedGroq": used_groq})

        # Stream message smoothly in small word-preserving chunks
        tokens = re.findall(r"\S+\s*|\n+", full_msg)
        chunk_size = 3
        for idx in range(0, len(tokens), chunk_size):
            delta = "".join(tokens[idx : idx + chunk_size])
            yield _sse("token", {"delta": delta})

        if action:
            yield _sse("action", action)

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        action_type = action.get("type") if isinstance(action, dict) else None
        _record_agent_log(user_prompt, tools_called, latency_ms, stream=True, used_groq=used_groq, action_type=action_type)

        yield _sse(
            "done",
            {
                "message": full_msg,
                "action": action,
                "dunningEmail": dunning_email,
                "toolsCalled": tools_called,
                "latencyMs": latency_ms,
            },
        )
    except Exception as exc:
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        _record_agent_log(user_prompt, tools_called, latency_ms, stream=True, used_groq=used_groq, error=str(exc))
        yield _sse("error", {"message": str(exc)})
