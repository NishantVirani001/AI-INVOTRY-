import uuid
import time
from datetime import datetime
from typing import List, Literal, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload
from backend.database import SessionLocal, get_db
import backend.models.core as models
from backend.auth_utils import get_optional_current_user
from backend.routers.dashboard import invalidate_dashboard_cache
from backend.routers.notifications import invalidate_notifications_cache
from backend.routers.products import invalidate_products_cache

router = APIRouter(prefix="/api/sales", tags=["Sales Orders"])
orders_alias_router = APIRouter(prefix="/api/orders", tags=["Orders"])

# ── Server-side cache (15s TTL) ──────────────────────────────────
_sales_cache = {}  # keyed by customer filter
_sales_cache_time = 0

def invalidate_sales_cache():
    global _sales_cache, _sales_cache_time
    _sales_cache = {}
    _sales_cache_time = 0
    invalidate_dashboard_cache()
    invalidate_notifications_cache()
    invalidate_products_cache()
    try:
        from backend.routers.customers import invalidate_customers_cache
        invalidate_customers_cache()
    except Exception:
        pass
    try:
        from backend.routers.reports import invalidate_reports_cache
        invalidate_reports_cache()
    except Exception:
        pass
    try:
        from backend.routers.billing import invalidate_billing_cache
        invalidate_billing_cache()
    except Exception:
        pass

def _run_background_procurement_scan(product_ids: List[str]):
    if not product_ids:
        return
    bg_db = SessionLocal()
    try:
        from backend.services.procurement_agent import run_autonomous_reorder_scan
        run_autonomous_reorder_scan(bg_db, background_tasks=None, product_ids=product_ids)
    except Exception:
        pass
    finally:
        bg_db.close()


class OrderItemInput(BaseModel):
    product_sku: str
    quantity: int

class OrderCreate(BaseModel):
    customer: str
    product: str # SKU or product ID
    quantity: int
    status: Optional[str] = "Pending" # Default "Pending" for incoming customer order awaiting supplier acceptance
    payment_option: Literal["pay_now", "pay_on_delivery"] = "pay_now"

class RejectInput(BaseModel):
    reason: Optional[str] = "Rejected by supplier"

@router.get("")
def get_sales(customer: Optional[str] = None, db: Session = Depends(get_db)):
    global _sales_cache, _sales_cache_time
    now = time.time()
    cache_key = (customer or "").strip().lower()

    # Return cached result within TTL
    if (now - _sales_cache_time) < 30.0 and cache_key in _sales_cache:
        return _sales_cache[cache_key]

    # Single query with JOINs: orders → items → products & invoices (eliminates N+1)
    query = db.query(models.Order).options(
        joinedload(models.Order.items).joinedload(models.OrderItem.product),
        joinedload(models.Order.invoices),
    )
    if customer:
        query = query.filter(models.Order.customer.ilike(f"%{customer.strip()}%"))
    orders = query.order_by(models.Order.date.desc()).all()

    # Auto-backfill missing customer_receivable invoices for confirmed/completed orders
    missing_orders = [
        o for o in orders
        if (o.status or "") in ("Accepted", "delivered", "Completed")
        and not any((inv.status != "cancelled") for inv in (o.invoices or []))
    ]
    if missing_orders:
        try:
            from backend.routers.billing import ensure_invoice_for_order, invalidate_billing_cache
            for mo in missing_orders:
                ensure_invoice_for_order(mo, db, tax_rate=0.0, auto_commit=False)
            db.commit()
            invalidate_billing_cache()
            orders = query.order_by(models.Order.date.desc()).all()
        except Exception:
            db.rollback()

    result = []
    for o in orders:
        total_items = sum(item.quantity for item in o.items) if o.items else 1
        items_detail = []
        for item in o.items:
            prod_name = item.product.name if item.product else "Direct Catalog Item"
            prod_sku = item.product.sku if item.product else ""
            items_detail.append({
                "id": item.id,
                "productId": item.product_id,
                "name": prod_name,
                "sku": prod_sku,
                "quantity": item.quantity,
                "price": item.price,
            })
        active_inv = next(
            (inv for inv in (o.invoices or []) if inv.status != "cancelled"),
            None,
        )
        inv_paid = round(float(active_inv.amount_paid or 0.0), 2) if active_inv else 0.0
        inv_balance = max(0.0, round(float(active_inv.total_amount or 0.0) - float(active_inv.amount_paid or 0.0), 2)) if active_inv else None
        pay_st = active_inv.status if active_inv else (getattr(o, "payment_status", None) or "unpaid")
        result.append({
            "id": o.id,
            "invoice": o.invoice,
            "customer": o.customer,
            "items": total_items,
            "itemsDetail": items_detail,
            "total": o.total,
            "status": o.status or "Completed",
            "paymentOption": getattr(o, "payment_option", None) or "pay_now",
            "deliveryStatus": getattr(o, "delivery_status", None) or ("delivered" if o.status in ("Completed", "delivered") else "pending"),
            "paymentStatus": pay_st,
            "invoiceId": active_inv.id if active_inv else None,
            "invoiceNumber": active_inv.invoice_number if active_inv else None,
            "invoiceStatus": active_inv.status if active_inv else None,
            "amountPaid": inv_paid,
            "balanceDue": inv_balance,
            "date": o.date.strftime("%Y-%m-%d") if o.date else datetime.utcnow().strftime("%Y-%m-%d"),
        })

    _sales_cache[cache_key] = result
    _sales_cache_time = now
    return result

@router.post("")
def create_sale(
    data: OrderCreate,
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
):
    # Find product by SKU or ID
    product = db.query(models.Product).filter(
        (models.Product.sku == data.product) | (models.Product.id == data.product)
    ).first()

    if not product:
        raise HTTPException(status_code=404, detail=f"Product '{data.product}' not found.")

    qty = int(data.quantity)
    if qty <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than 0.")

    # Check if stock is sufficient
    if product.quantity < qty:
        raise HTTPException(
            status_code=400,
            detail=f"Insufficient stock. Available: {product.quantity}, requested: {qty}."
        )

    total_price = round(product.price * qty, 2)
    order_id = f"sl_{uuid.uuid4().hex[:8]}"
    invoice_number = f"INV-{10240 + db.query(models.Order).count() + 1}"
    while db.query(models.Order).filter(models.Order.invoice == invoice_number).first():
        invoice_number = f"INV-{uuid.uuid4().hex[:6].upper()}"
    order_status = data.status if data.status in ["Pending", "Accepted", "Completed"] else "Pending"

    # If created directly as Completed (e.g. instant POS sale), deduct stock immediately
    if order_status == "Completed":
        product.quantity -= qty
        tx = models.InventoryTransaction(
            id=f"tx_{uuid.uuid4().hex[:8]}",
            product_id=product.id,
            type="stock-out",
            quantity_change=-qty,
            timestamp=datetime.utcnow(),
            notes=f"Order {invoice_number} sold to {data.customer}",
        )
        db.add(tx)

    # Create Order
    pay_opt = data.payment_option or "pay_now"
    init_deliv = "delivered" if order_status == "Completed" else "pending"
    init_pay_status = "pending_delivery" if (pay_opt == "pay_on_delivery" and init_deliv != "delivered") else "unpaid"

    new_order = models.Order(
        id=order_id,
        invoice=invoice_number,
        customer=data.customer.strip(),
        total=total_price,
        status=order_status,
        payment_option=pay_opt,
        delivery_status=init_deliv,
        payment_status=init_pay_status,
        date=datetime.utcnow(),
    )
    db.add(new_order)

    # Create Order Item
    order_item = models.OrderItem(
        id=f"oi_{uuid.uuid4().hex[:8]}",
        order_id=order_id,
        product_id=product.id,
        quantity=qty,
        price=product.price,
    )
    db.add(order_item)

    # Ensure customer profile entity exists in database; only count revenue when Completed/Accepted
    cust = db.query(models.Customer).filter(models.Customer.name.ilike(data.customer.strip())).first()
    is_counted = order_status == "Completed"
    if not cust:
        cust = models.Customer(
            id=f"cu_{uuid.uuid4().hex[:8]}",
            name=data.customer.strip(),
            email=f"{data.customer.lower().replace(' ', '')}@client.local",
            phone="",
            total_orders=1 if is_counted else 0,
            total_spent=total_price if is_counted else 0.0,
            last_order_date=datetime.utcnow() if is_counted else None,
        )
        db.add(cust)
    elif is_counted:
        cust.total_orders = (cust.total_orders or 0) + 1
        cust.total_spent = round((cust.total_spent or 0.0) + total_price, 2)
        cust.last_order_date = datetime.utcnow()

    auto_inv = None
    if order_status in ("Accepted", "Completed"):
        db.flush()
        from backend.routers.billing import ensure_invoice_for_order
        auto_inv = ensure_invoice_for_order(new_order, db, tax_rate=0.0, auto_commit=False)

    db.commit()
    db.refresh(new_order)
    invalidate_sales_cache()

    if order_status == "Completed" and product.quantity <= int(product.reorder_level or 0):
        if background_tasks is not None:
            background_tasks.add_task(_run_background_procurement_scan, [product.id])
        else:
            _run_background_procurement_scan([product.id])

    return {
        "id": new_order.id,
        "invoice": new_order.invoice,
        "customer": new_order.customer,
        "items": qty,
        "itemsDetail": [{
            "id": order_item.id,
            "productId": product.id,
            "name": product.name,
            "sku": product.sku,
            "quantity": qty,
            "price": product.price,
        }],
        "total": new_order.total,
        "status": new_order.status,
        "paymentOption": new_order.payment_option,
        "deliveryStatus": new_order.delivery_status,
        "paymentStatus": auto_inv.status if auto_inv else new_order.payment_status,
        "invoiceId": auto_inv.id if auto_inv else None,
        "invoiceNumber": auto_inv.invoice_number if auto_inv else None,
        "date": new_order.date.strftime("%Y-%m-%d"),
    }

@router.put("/{order_id}/accept")
def accept_sale_order(
    order_id: str,
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user)
):
    """
    Manager/Staff accepts an incoming customer order:
    1. Forbids Customer role from self-accepting.
    2. Validates that the order exists and is currently Pending.
    3. Checks product inventory stock.
    4. Atomically deducts product stock.
    5. Writes stock-out transaction to inventory audit ledger.
    6. Sets order status to 'Accepted'.
    7. Updates customer purchase metrics.
    """
    if current_user and current_user.role == "Customer":
        raise HTTPException(
            status_code=403,
            detail="Permission denied: Customers cannot accept orders. Only warehouse managers or administrators can accept orders."
        )

    order = db.query(models.Order).filter(
        (models.Order.id == order_id) | (models.Order.invoice == order_id)
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status == "Accepted":
        return {"status": "ok", "message": f"Order {order.invoice} is already accepted.", "order": {"id": order.id, "status": order.status}}

    if order.status == "Completed":
        return {"status": "ok", "message": f"Order {order.invoice} is already completed.", "order": {"id": order.id, "status": order.status}}

    if order.status == "Rejected":
        raise HTTPException(status_code=400, detail=f"Cannot accept order {order.invoice} because it was previously rejected.")

    # Deduct stock for all items
    depleted_pids: List[str] = []
    for item in order.items:
        prod = db.query(models.Product).filter(models.Product.id == item.product_id).first()
        if prod:
            if prod.quantity < item.quantity:
                raise HTTPException(
                    status_code=400,
                    detail=f"Cannot accept order: Insufficient stock for {prod.name} ({prod.sku}). Available: {prod.quantity}, Required: {item.quantity}"
                )
            prod.quantity -= item.quantity
            if prod.quantity <= int(prod.reorder_level or 0):
                depleted_pids.append(prod.id)

            # Audit ledger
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
    if (getattr(order, "payment_option", None) or "pay_now") == "pay_on_delivery":
        order.payment_status = "pending_delivery"
    elif not getattr(order, "payment_status", None):
        order.payment_status = "unpaid"

    # Update customer metrics if customer exists
    customer = db.query(models.Customer).filter(models.Customer.name.ilike(order.customer.strip())).first()
    if customer:
        customer.total_orders = (customer.total_orders or 0) + 1
        customer.total_spent = round((customer.total_spent or 0.0) + order.total, 2)
        customer.last_order_date = datetime.utcnow()

    # Auto-create customer receivable Invoice upon manager order confirmation
    db.flush()
    from backend.routers.billing import ensure_invoice_for_order
    auto_inv = ensure_invoice_for_order(order, db, tax_rate=0.0, auto_commit=False)

    db.commit()
    db.refresh(order)
    invalidate_sales_cache()

    if depleted_pids:
        if background_tasks is not None:
            background_tasks.add_task(_run_background_procurement_scan, depleted_pids)
        else:
            _run_background_procurement_scan(depleted_pids)

    return {
        "status": "ok",
        "id": order.id,
        "invoice": order.invoice,
        "customer": order.customer,
        "total": order.total,
        "orderStatus": order.status,
        "paymentOption": getattr(order, "payment_option", None) or "pay_now",
        "deliveryStatus": getattr(order, "delivery_status", None) or "pending",
        "paymentStatus": auto_inv.status if auto_inv else order.payment_status,
        "invoiceId": auto_inv.id if auto_inv else None,
        "invoiceNumber": auto_inv.invoice_number if auto_inv else None,
        "message": f"Order {order.invoice} accepted! Invoice {auto_inv.invoice_number} generated & inventory stock deducted.",
    }

@router.put("/{order_id}/reject")
def reject_sale_order(
    order_id: str,
    data: Optional[RejectInput] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user)
):
    """
    Manager rejects a customer order.
    If the order was already accepted, stock is refunded back into inventory.
    """
    if current_user and current_user.role == "Customer":
        raise HTTPException(
            status_code=403,
            detail="Permission denied: Customers cannot reject orders. Only warehouse managers or administrators can reject orders."
        )

    order = db.query(models.Order).filter(
        (models.Order.id == order_id) | (models.Order.invoice == order_id)
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # If was accepted or completed, restore stock and revert customer totals
    if order.status in ["Accepted", "Completed"]:
        for item in order.items:
            prod = db.query(models.Product).filter(models.Product.id == item.product_id).first()
            if prod:
                prod.quantity += item.quantity
                tx = models.InventoryTransaction(
                    id=f"tx_{uuid.uuid4().hex[:8]}",
                    product_id=prod.id,
                    type="stock-in",
                    quantity_change=item.quantity,
                    timestamp=datetime.utcnow(),
                    notes=f"Restored stock from rejected order {order.invoice}",
                )
                db.add(tx)
        customer = db.query(models.Customer).filter(models.Customer.name.ilike(order.customer.strip())).first()
        if customer:
            customer.total_orders = max(0, (customer.total_orders or 0) - 1)
            customer.total_spent = max(0.0, round((customer.total_spent or 0.0) - (order.total or 0.0), 2))

    order.status = "Rejected"
    for inv in (order.invoices or []):
        if inv.status != "cancelled" and float(inv.amount_paid or 0.0) <= 0.01:
            inv.status = "cancelled"
            inv.balance_due = 0.0
    db.commit()
    db.refresh(order)
    invalidate_sales_cache()

    if depleted_pids:
        if background_tasks is not None:
            background_tasks.add_task(_run_background_procurement_scan, depleted_pids)
        else:
            _run_background_procurement_scan(depleted_pids)

    return {
        "status": "ok",
        "id": order.id,
        "invoice": order.invoice,
        "customer": order.customer,
        "orderStatus": order.status,
        "message": f"Order {order.invoice} has been rejected.",
    }

@router.put("/{order_id}/complete")
def complete_sale_order(
    order_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """
    Supplier marks an accepted order as Completed / Fulfilled.
    """
    if current_user and current_user.role == "Customer":
        raise HTTPException(
            status_code=403,
            detail="Permission denied: Customers cannot mark orders as completed."
        )

    order = db.query(models.Order).filter(
        (models.Order.id == order_id) | (models.Order.invoice == order_id)
    ).first()

    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.status == "Rejected":
        raise HTTPException(status_code=400, detail="Cannot complete a rejected order.")
    if order.status == "Pending":
        raise HTTPException(status_code=400, detail="Pending orders must be accepted first to allocate stock.")
    from backend.routers.billing import ensure_invoice_for_order

    if order.status == "Completed":
        auto_inv = ensure_invoice_for_order(order, db, tax_rate=0.0, auto_commit=True)
        return {
            "status": "ok",
            "id": order.id,
            "invoice": order.invoice,
            "customer": order.customer,
            "orderStatus": order.status,
            "paymentStatus": auto_inv.status if auto_inv else getattr(order, "payment_status", "unpaid"),
            "invoiceId": auto_inv.id if auto_inv else None,
            "invoiceNumber": auto_inv.invoice_number if auto_inv else None,
            "message": f"Order {order.invoice} is already completed.",
        }

    order.status = "Completed"
    order.delivery_status = "delivered"
    db.flush()
    auto_inv = ensure_invoice_for_order(order, db, tax_rate=0.0, auto_commit=False)
    if auto_inv and auto_inv.status == "awaiting_delivery":
        auto_inv.status = "unpaid"
        if order.payment_status == "pending_delivery":
            order.payment_status = "unpaid"
    db.commit()
    db.refresh(order)
    invalidate_sales_cache()

    if depleted_pids:
        if background_tasks is not None:
            background_tasks.add_task(_run_background_procurement_scan, depleted_pids)
        else:
            _run_background_procurement_scan(depleted_pids)

    return {
        "status": "ok",
        "id": order.id,
        "invoice": order.invoice,
        "customer": order.customer,
        "orderStatus": order.status,
        "paymentOption": getattr(order, "payment_option", None) or "pay_now",
        "deliveryStatus": order.delivery_status,
        "paymentStatus": auto_inv.status if auto_inv else getattr(order, "payment_status", "unpaid"),
        "invoiceId": auto_inv.id if auto_inv else None,
        "invoiceNumber": auto_inv.invoice_number if auto_inv else None,
        "message": f"Order {order.invoice} marked as Completed & Invoice {auto_inv.invoice_number} synced.",
    }


def _confirm_received_impl(
    order_id: str,
    db: Session,
    current_user: Optional[models.User] = None,
):
    """
    Confirms product delivery for an order (callable by the owning Customer or Manager/Admin):
    1. Marks delivery_status = 'delivered' and status = 'delivered' (if not already paid/Completed).
    2. Transitions linked Invoice from 'awaiting_delivery' (or draft/sent) to 'unpaid' (ready for payment).
    3. Sends a notification prompting the customer to complete payment.
    """
    order = (
        db.query(models.Order)
        .options(joinedload(models.Order.items).joinedload(models.OrderItem.product), joinedload(models.Order.invoices))
        .filter((models.Order.id == order_id) | (models.Order.invoice == order_id))
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if current_user and current_user.role == "Customer":
        u_name = (current_user.name or "").strip().lower()
        u_email = (current_user.email or "").strip().lower()
        o_cust = (order.customer or "").strip().lower()
        if not ((u_name and (o_cust == u_name or u_name in o_cust)) or (u_email and o_cust == u_email)):
            raise HTTPException(
                status_code=403,
                detail="Access denied: You can only confirm delivery for your own orders.",
            )

    if order.status == "Rejected":
        raise HTTPException(status_code=400, detail="Cannot confirm delivery for a rejected order.")
    if order.status == "Pending":
        raise HTTPException(
            status_code=400,
            detail="Order must be confirmed by warehouse management before confirming product delivery.",
        )

    order.delivery_status = "delivered"
    if order.payment_status != "paid":
        order.status = "delivered"

    db.flush()
    from backend.routers.billing import ensure_invoice_for_order
    inv = ensure_invoice_for_order(order, db, tax_rate=0.0, status_val="unpaid", auto_commit=False)

    balance = max(0.0, round(float(inv.total_amount or 0.0) - float(inv.amount_paid or 0.0), 2))
    if inv.status in ("awaiting_delivery", "draft", "sent") and balance > 0.01:
        inv.status = "unpaid"
        if order.payment_status in (None, "pending_delivery"):
            order.payment_status = "unpaid"
        if inv.notes and "Payable upon receiving product" in inv.notes:
            inv.notes = f"Delivery confirmed — Ready for payment (Order {order.invoice})"

    db.commit()
    db.refresh(order)
    db.refresh(inv)

    try:
        from backend.routers.notifications import add_delivery_payment_prompt_notification
        if inv.status != "paid" and balance > 0.01:
            add_delivery_payment_prompt_notification(
                order_id=order.id,
                order_invoice=order.invoice,
                invoice_id=inv.id,
                invoice_number=inv.invoice_number,
                customer_name=order.customer,
                amount=balance,
            )
    except Exception:
        pass

    invalidate_sales_cache()

    return {
        "status": "ok",
        "id": order.id,
        "invoice": order.invoice,
        "customer": order.customer,
        "orderStatus": order.status,
        "deliveryStatus": order.delivery_status,
        "paymentOption": getattr(order, "payment_option", None) or "pay_now",
        "paymentStatus": inv.status,
        "invoiceId": inv.id,
        "invoiceNumber": inv.invoice_number,
        "invoiceStatus": inv.status,
        "balanceDue": balance,
        "message": (
            f"Product delivery confirmed for {order.invoice}. "
            + (
                f"Invoice {inv.invoice_number} (₹{balance:,.2f}) is now ready for payment."
                if balance > 0.01
                else "Invoice is already paid."
            )
        ),
    }


@router.post("/{order_id}/confirm-received")
def confirm_sale_order_received(
    order_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    return _confirm_received_impl(order_id, db, current_user)


@orders_alias_router.post("/{order_id}/confirm-received")
def confirm_order_received_alias(
    order_id: str,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    return _confirm_received_impl(order_id, db, current_user)


class OrderPayRequest(BaseModel):
    amount: Optional[float] = None
    payment_method: str = "upi"
    reference_number: Optional[str] = None
    notes: Optional[str] = None


def _pay_order_impl(
    order_id: str,
    payload: Optional[OrderPayRequest],
    db: Session,
    current_user: Optional[models.User] = None,
):
    order = (
        db.query(models.Order)
        .options(
            joinedload(models.Order.items).joinedload(models.OrderItem.product),
            joinedload(models.Order.invoices),
        )
        .filter((models.Order.id == order_id) | (models.Order.invoice == order_id))
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if current_user and current_user.role == "Customer":
        u_name = (current_user.name or "").strip().lower()
        u_email = (current_user.email or "").strip().lower()
        o_cust = (order.customer or "").strip().lower()
        if not ((u_name and (o_cust == u_name or u_name in o_cust)) or (u_email and o_cust == u_email)):
            raise HTTPException(status_code=403, detail="Access denied: You can only pay for your own orders.")

    if order.status == "Rejected":
        raise HTTPException(status_code=400, detail="Cannot pay for a rejected order.")
    if order.status == "Pending":
        raise HTTPException(status_code=400, detail="Order must be accepted by management before payment.")

    from backend.routers.billing import PaymentCreate, ensure_invoice_for_order, record_payment

    inv = ensure_invoice_for_order(order, db, tax_rate=0.0, status_val="unpaid", auto_commit=False)
    if inv.status == "awaiting_delivery":
        inv.status = "unpaid"
    db.flush()

    pmt_payload = PaymentCreate(
        amount=payload.amount if payload else None,
        payment_method=(payload.payment_method if payload and payload.payment_method else "upi"),
        reference_number=payload.reference_number if payload else None,
        notes=payload.notes if payload else f"Customer payment for Order {order.invoice}",
    )
    res = record_payment(inv.id, pmt_payload, db=db, current_user=current_user)
    invalidate_sales_cache()
    return res


@orders_alias_router.get("")
def get_orders_alias(customer: Optional[str] = None, db: Session = Depends(get_db)):
    return get_sales(customer=customer, db=db)


@router.post("/{order_id}/pay")
def pay_sale_order(
    order_id: str,
    payload: Optional[OrderPayRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    return _pay_order_impl(order_id, payload, db, current_user)


@orders_alias_router.post("/{order_id}/pay")
def pay_order_alias(
    order_id: str,
    payload: Optional[OrderPayRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    return _pay_order_impl(order_id, payload, db, current_user)
