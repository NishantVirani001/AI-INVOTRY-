import time
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from backend.database import get_db
import backend.models.core as models
from backend.services.forecasting import get_dashboard_intelligence_summary

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

# Short 2-second throttle only to protect against rapid DDoS burst, while ensuring updates reflect immediately
_stats_cache = None
_stats_cache_time = 0

def invalidate_dashboard_cache():
    global _stats_cache, _stats_cache_time
    _stats_cache = None
    _stats_cache_time = 0

@router.get("/stats")
def get_dashboard_stats(
    refresh: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    global _stats_cache, _stats_cache_time
    now = time.time()
    force_refresh = bool(refresh and refresh.lower() in ("1", "true"))
    
    # Bypass cache if forced or older than 2 seconds (near instant live data)
    if not force_refresh and _stats_cache is not None and (now - _stats_cache_time) < 2.0:
        return _stats_cache

    # 1. Fetch products with eager-loaded category and supplier (single query)
    products = (
        db.query(models.Product)
        .options(joinedload(models.Product.category_obj), joinedload(models.Product.supplier_obj))
        .all()
    )

    total_products = len(products)
    total_value = sum(float(p.quantity or 0) * float(p.price or 0.0) for p in products)
    total_units = sum(int(p.quantity or 0) for p in products)
    out_of_stock = sum(1 for p in products if (p.quantity or 0) <= 0)
    low_stock = sum(1 for p in products if 0 < (p.quantity or 0) <= (p.reorder_level or 10))
    in_stock = sum(1 for p in products if (p.quantity or 0) > (p.reorder_level or 10))
    reorder_alerts = low_stock + out_of_stock

    # Real Product Stock array for live dashboard charts
    product_stock = [
        {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "category": p.category_obj.name if p.category_obj else "General",
            "quantity": int(p.quantity or 0),
            "reorderLevel": int(p.reorder_level or 10),
            "stockStatus": "out" if (p.quantity or 0) <= 0 else "low" if (p.quantity or 0) <= (p.reorder_level or 10) else "in",
            "price": float(p.price or 0.0),
            "value": round(float((p.quantity or 0) * (p.price or 0.0)), 2),
        }
        for p in products
    ]

    # 2. Categories & Category Distribution
    categories = db.query(models.Category).all()
    total_categories = len(categories)

    cat_distribution = []
    for c in categories:
        cat_prods = [p for p in products if p.category_id == c.id]
        cat_count = len(cat_prods)
        cat_units = sum(int(p.quantity or 0) for p in cat_prods)
        cat_val = sum(float(p.quantity or 0) * float(p.price or 0.0) for p in cat_prods)
        cat_distribution.append({
            "name": c.name,
            "count": cat_count,
            "units": cat_units,
            "value": round(cat_val, 2),
        })

    uncat_prods = [p for p in products if not p.category_id]
    if uncat_prods:
        uncat_count = len(uncat_prods)
        uncat_units = sum(int(p.quantity or 0) for p in uncat_prods)
        uncat_val = sum(float(p.quantity or 0) * float(p.price or 0.0) for p in uncat_prods)
        cat_distribution.append({
            "name": "Uncategorized",
            "count": uncat_count,
            "units": uncat_units,
            "value": round(uncat_val, 2),
        })

    # 3. Suppliers count
    total_suppliers = db.query(models.Supplier.id).count()

    # 4. Orders, Invoices, Payments: Revenue, Money Received, Net Balance & 7-day trend
    today = datetime.utcnow().date()

    orders = db.query(models.Order).all()
    total_sales_count = len(orders)
    pending_orders_count = sum(1 for o in orders if o.status == "Pending")

    purchase_orders = db.query(models.PurchaseOrder).all()
    pending_pos = sum(1 for po in purchase_orders if po.status == "Pending")

    invoices = (
        db.query(models.Invoice)
        .filter(models.Invoice.status != "cancelled")
        .all()
    )
    payments = (
        db.query(models.Payment)
        .options(joinedload(models.Payment.invoice))
        .all()
    )

    active_inv_ids = {inv.id for inv in invoices}
    customer_inflows = [
        p for p in payments
        if p.invoice_id in active_inv_ids
        and (
            (p.transaction_direction == "inflow")
            or ((p.invoice.bill_type if p.invoice else "customer_receivable") != "supplier_payable")
        )
    ]
    supplier_outflows = [
        p for p in payments
        if p.invoice_id in active_inv_ids
        and (
            (p.transaction_direction == "outflow")
            or ((p.invoice.bill_type if p.invoice else "") == "supplier_payable")
        )
    ]

    total_money_received = round(sum(float(p.amount or 0.0) for p in customer_inflows), 2)
    total_money_spent = round(sum(float(p.amount or 0.0) for p in supplier_outflows), 2)
    net_cash_balance = round(total_money_received - total_money_spent, 2)

    billed_order_ids = {
        inv.order_id for inv in invoices
        if inv.order_id and (inv.bill_type or "customer_receivable") != "supplier_payable"
    }
    billed_po_ids = {
        inv.purchase_id for inv in invoices
        if inv.purchase_id and inv.bill_type == "supplier_payable"
    }

    unbilled_completed_revenue = sum(
        float(o.total or 0.0)
        for o in orders
        if o.status in ("Completed", "Accepted", "delivered") and o.id not in billed_order_ids
    )
    total_revenue = round(total_money_received + unbilled_completed_revenue, 2)

    pending_receivables = round(
        sum(
            max(0.0, float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0))
            for inv in invoices
            if (inv.bill_type or "customer_receivable") != "supplier_payable"
        ),
        2,
    )

    # 6. Real 7-day Revenue & Cash-Flow trend (includes today's payments grouped by payment_date)
    sales_trend = []
    for i in range(6, -1, -1):
        day_date = today - timedelta(days=i)
        day_name = day_date.strftime("%a")
        day_label = day_date.strftime("%b %d")

        day_paid_in = sum(
            float(p.amount or 0.0)
            for p in customer_inflows
            if p.payment_date and p.payment_date.date() == day_date
        )
        day_unbilled_ord = sum(
            float(o.total or 0.0)
            for o in orders
            if o.status in ("Completed", "Accepted", "delivered")
            and o.id not in billed_order_ids
            and o.date
            and (o.date.date() if hasattr(o.date, "date") else None) == day_date
        )
        day_sales = round(day_paid_in + day_unbilled_ord, 2)

        day_paid_out = sum(
            float(p.amount or 0.0)
            for p in supplier_outflows
            if p.payment_date and p.payment_date.date() == day_date
        )
        day_unbilled_po = sum(
            float(po.total or 0.0)
            for po in purchase_orders
            if po.id not in billed_po_ids
            and po.date
            and (po.date.date() if hasattr(po.date, "date") else None) == day_date
        )
        day_purch = round(day_paid_out + day_unbilled_po, 2)

        sales_trend.append({
            "day": day_name,
            "date": day_label,
            "sales": day_sales,
            "cashReceived": round(day_paid_in, 2),
            "purchases": day_purch,
        })

    # 7. Recent transactions eager-loaded with Product
    recent_txs = (
        db.query(models.InventoryTransaction)
        .options(joinedload(models.InventoryTransaction.product))
        .order_by(models.InventoryTransaction.timestamp.desc())
        .limit(8)
        .all()
    )
    activities = [
        {
            "id": tx.id,
            "type": tx.type,
            "item": tx.product.name if tx.product else "Inventory Item",
            "change": f"+{tx.quantity_change}" if (tx.quantity_change or 0) > 0 else str(tx.quantity_change or 0),
            "time": tx.timestamp.strftime("%Y-%m-%d %H:%M") if tx.timestamp else "Recently",
            "notes": tx.notes or "",
        }
        for tx in recent_txs
    ]

    # 8. Monthly Inventory Levels
    inv_levels = []
    for i in range(5, -1, -1):
        m_offset = today.month - i
        y_offset = today.year
        while m_offset <= 0:
            m_offset += 12
            y_offset -= 1
        month_dt = datetime(y_offset, m_offset, 1)
        month_name = month_dt.strftime("%b")

        if i == 0:
            inv_levels.append({
                "month": month_name,
                "level": int(total_units),
            })
        else:
            # Check transaction deltas after this month
            next_m = m_offset + 1
            next_y = y_offset
            if next_m > 12:
                next_m = 1
                next_y += 1
            end_of_month = datetime(next_y, next_m, 1)
            future_delta = sum(
                (tx.quantity_change or 0)
                for tx in recent_txs
                if tx.timestamp and tx.timestamp.replace(tzinfo=None) >= end_of_month
            )
            hist_level = max(0, total_units - future_delta)
            inv_levels.append({
                "month": month_name,
                "level": int(hist_level if hist_level > 0 else total_units),
            })

    intelligence_summary = get_dashboard_intelligence_summary(db).model_dump()

    result = {
        "totalProducts": total_products,
        "totalCategories": total_categories,
        "totalSuppliers": total_suppliers,
        "totalSalesCount": total_sales_count,
        "totalInventoryValue": round(total_value, 2),
        "totalRevenue": round(float(total_revenue), 2),
        "totalMoneyReceived": total_money_received,
        "totalMoneySpent": total_money_spent,
        "netCashBalance": net_cash_balance,
        "pendingReceivables": pending_receivables,
        "lowStockCount": low_stock,
        "outOfStockCount": out_of_stock,
        "inStockCount": in_stock,
        "reorderAlerts": reorder_alerts,
        "pendingPOs": pending_pos,
        "pendingOrders": pending_orders_count,
        "categoryDistribution": cat_distribution,
        "recentActivities": activities,
        "salesTrend": sales_trend,
        "inventoryLevels": inv_levels,
        "productStock": product_stock,
        "inventoryIntelligence": intelligence_summary,
    }
    _stats_cache = result
    _stats_cache_time = now
    return result

