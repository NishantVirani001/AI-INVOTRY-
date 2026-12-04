import uuid
import time
from datetime import datetime
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload
from backend.database import get_db
import backend.models.core as models

router = APIRouter(prefix="/api/products", tags=["Products"])

# ── Server-side cache (30s TTL) ──────────────────────────────────
_products_cache = {}
_products_cache_time = 0

def invalidate_products_cache():
    global _products_cache, _products_cache_time
    _products_cache = {}
    _products_cache_time = 0
    try:
        from backend.routers.dashboard import invalidate_dashboard_cache
        invalidate_dashboard_cache()
    except Exception:
        pass
    try:
        from backend.routers.notifications import invalidate_notifications_cache
        invalidate_notifications_cache()
    except Exception:
        pass
    try:
        from backend.routers.reports import invalidate_reports_cache
        invalidate_reports_cache()
    except Exception:
        pass
    try:
        from backend.routers.categories import invalidate_categories_cache as _inv_cats
        import backend.routers.categories as _cats_mod
        _cats_mod._categories_cache = None
        _cats_mod._categories_cache_time = 0
    except Exception:
        pass
    try:
        import backend.routers.suppliers as _sups_mod
        _sups_mod._suppliers_cache = None
        _sups_mod._suppliers_cache_time = 0
    except Exception:
        pass

def _validate_product_numbers(data: "ProductCreateUpdate"):
    if data.price < 0 or data.cost < 0:
        raise HTTPException(status_code=400, detail="Price and cost cannot be negative.")
    if data.quantity < 0 or data.reorderLevel < 0:
        raise HTTPException(status_code=400, detail="Quantity and reorder level cannot be negative.")

class ProductCreateUpdate(BaseModel):
    name: str
    sku: str
    category: str # name or id
    supplier: str # name or id
    price: float
    cost: float
    quantity: int
    reorderLevel: int

def format_product(p: models.Product, db: Session = None):
    # Uses already-loaded relationships (joinedload) — no extra queries
    cat_name = p.category_obj.name if p.category_obj else (p.category_id or "General")
    sup_name = p.supplier_obj.name if p.supplier_obj else (p.supplier_id or "Direct")
    
    if p.quantity <= 0:
        stock_status = "out"
    elif p.quantity <= p.reorder_level:
        stock_status = "low"
    else:
        stock_status = "in"

    # Simple velocity heuristic for now (based on quantity/reorder ratio)
    velocity = "fast" if p.reorder_level >= 15 else "slow"

    return {
        "id": p.id,
        "sku": p.sku,
        "name": p.name,
        "category": cat_name,
        "categoryId": p.category_id,
        "supplier": sup_name,
        "supplierId": p.supplier_id,
        "price": p.price,
        "cost": p.cost,
        "quantity": p.quantity,
        "reorderLevel": p.reorder_level,
        "stockStatus": stock_status,
        "velocity": velocity,
        "expiry": p.expiry_date.strftime("%Y-%m-%d") if p.expiry_date else None,
        "updated": datetime.utcnow().strftime("%Y-%m-%d"),
    }

@router.get("")
def get_products(
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    global _products_cache, _products_cache_time
    now = time.time()
    cache_key = f"{search or ''}:{category or ''}:{status or ''}"

    if (now - _products_cache_time) < 30.0 and cache_key in _products_cache:
        return _products_cache[cache_key]

    # Single query with JOINs for category + supplier (eliminates N+1)
    query = db.query(models.Product).options(
        joinedload(models.Product.category_obj),
        joinedload(models.Product.supplier_obj),
    )
    if search:
        s = f"%{search.strip()}%"
        query = query.filter((models.Product.name.ilike(s)) | (models.Product.sku.ilike(s)))

    if category and category != "all":
        query = query.filter(
            (models.Product.category_id == category) |
            (models.Product.category_obj.has(models.Category.name == category))
        )

    products = query.all()
    formatted = [format_product(p) for p in products]

    if status and status != "all":
        formatted = [p for p in formatted if p["stockStatus"] == status]

    _products_cache[cache_key] = formatted
    _products_cache_time = now

    return formatted

@router.get("/{product_id}")
def get_product(product_id: str, db: Session = Depends(get_db)):
    p = db.query(models.Product).options(
        joinedload(models.Product.category_obj),
        joinedload(models.Product.supplier_obj),
    ).filter(models.Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    return format_product(p)

@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(data: ProductCreateUpdate, db: Session = Depends(get_db)):
    _validate_product_numbers(data)
    # Check duplicate SKU
    existing = db.query(models.Product).filter(models.Product.sku == data.sku.strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Product SKU '{data.sku}' already exists.")

    # Match or create category
    cat = db.query(models.Category).filter(
        (models.Category.id == data.category) | (models.Category.name == data.category)
    ).first()
    if not cat:
        cat = models.Category(id=f"c_{uuid.uuid4().hex[:6]}", name=data.category, description="")
        db.add(cat)
        db.commit()
        db.refresh(cat)

    # Match or create supplier
    sup = db.query(models.Supplier).filter(
        (models.Supplier.id == data.supplier) | (models.Supplier.name == data.supplier)
    ).first()
    if not sup:
        sup = models.Supplier(id=f"s_{uuid.uuid4().hex[:6]}", name=data.supplier, contact="", email="", phone="", rating=4.5)
        db.add(sup)
        db.commit()
        db.refresh(sup)

    new_p = models.Product(
        id=f"p_{uuid.uuid4().hex[:8]}",
        sku=data.sku.strip(),
        name=data.name.strip(),
        category_id=cat.id,
        supplier_id=sup.id,
        price=float(data.price),
        cost=float(data.cost),
        quantity=int(data.quantity),
        reorder_level=int(data.reorderLevel),
        safety_stock=max(1, int(int(data.reorderLevel) * 0.3)),
    )
    db.add(new_p)
    db.commit()
    db.refresh(new_p)
    invalidate_products_cache()
    return format_product(new_p)

@router.put("/{product_id}")
def update_product(product_id: str, data: ProductCreateUpdate, db: Session = Depends(get_db)):
    _validate_product_numbers(data)
    p = db.query(models.Product).filter(models.Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")

    # If SKU changed, check uniqueness
    if data.sku.strip() != p.sku:
        existing = db.query(models.Product).filter(models.Product.sku == data.sku.strip()).first()
        if existing and existing.id != product_id:
            raise HTTPException(status_code=400, detail=f"SKU '{data.sku}' is already in use.")

    # Category resolution
    cat = db.query(models.Category).filter(
        (models.Category.id == data.category) | (models.Category.name == data.category)
    ).first()
    if cat:
        p.category_id = cat.id

    # Supplier resolution
    sup = db.query(models.Supplier).filter(
        (models.Supplier.id == data.supplier) | (models.Supplier.name == data.supplier)
    ).first()
    if sup:
        p.supplier_id = sup.id

    p.sku = data.sku.strip()
    p.name = data.name.strip()
    p.price = float(data.price)
    p.cost = float(data.cost)
    p.quantity = int(data.quantity)
    p.reorder_level = int(data.reorderLevel)

    db.commit()
    db.refresh(p)
    invalidate_products_cache()
    return format_product(p)

@router.delete("/{product_id}")
def delete_product(product_id: str, db: Session = Depends(get_db)):
    p = db.query(models.Product).filter(models.Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")

    has_orders = db.query(models.OrderItem).filter(models.OrderItem.product_id == product_id).first()
    has_pos = db.query(models.PurchaseOrderItem).filter(models.PurchaseOrderItem.product_id == product_id).first()
    if has_orders or has_pos:
        raise HTTPException(
            status_code=400,
            detail="Cannot delete product because it is referenced by existing sales or purchase orders.",
        )

    db.query(models.InventoryTransaction).filter(models.InventoryTransaction.product_id == product_id).delete()
    db.query(models.StockQuant).filter(models.StockQuant.product_id == product_id).delete()
    db.query(models.ProductionBatch).filter(models.ProductionBatch.product_id == product_id).delete()

    db.delete(p)
    db.commit()
    invalidate_products_cache()
    return {"status": "ok", "message": f"Product {product_id} deleted"}

class AdjustStockRequest(BaseModel):
    delta: int
    reason: Optional[str] = "Manual floor scanner adjustment"

@router.post("/{product_id}/adjust")
def adjust_product_stock(product_id: str, data: AdjustStockRequest, db: Session = Depends(get_db)):
    p = db.query(models.Product).filter(
        (models.Product.id == product_id) | (models.Product.sku == product_id)
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")

    new_qty = p.quantity + data.delta
    if new_qty < 0:
        raise HTTPException(status_code=400, detail="Stock cannot be negative")

    p.quantity = new_qty
    tx_type = "stock-in" if data.delta > 0 else "stock-out" if data.delta < 0 else "adjustment"
    tx = models.InventoryTransaction(
        id=f"tx_{uuid.uuid4().hex[:8]}",
        product_id=p.id,
        type=tx_type,
        quantity_change=data.delta,
        timestamp=datetime.utcnow(),
        notes=data.reason,
    )
    db.add(tx)
    db.commit()
    db.refresh(p)
    try:
        from backend.routers.notifications import clear_product_dismissed
        clear_product_dismissed(p.id)
    except Exception:
        pass
    invalidate_products_cache()
    return format_product(p)

class ShelfAuditRequest(BaseModel):
    sku: str
    detected_count: int
    auto_reconcile: bool = False
    notes: Optional[str] = "Mobile Edge CV Shelf Scan"

@router.post("/shelf-audit")
def shelf_audit(data: ShelfAuditRequest, db: Session = Depends(get_db)):
    p = db.query(models.Product).filter(
        (models.Product.sku == data.sku) | (models.Product.id == data.sku)
    ).first()
    if not p:
        raise HTTPException(status_code=404, detail=f"Product with SKU '{data.sku}' not found")

    expected = p.quantity
    detected = data.detected_count
    discrepancy = detected - expected

    reconciled = False
    if data.auto_reconcile and discrepancy != 0:
        p.quantity = detected
        tx = models.InventoryTransaction(
            id=f"tx_{uuid.uuid4().hex[:8]}",
            product_id=p.id,
            type="adjustment",
            quantity_change=discrepancy,
            timestamp=datetime.utcnow(),
            notes=f"{data.notes}: Audited count {detected} (was {expected}, diff: {discrepancy})",
        )
        db.add(tx)
        db.commit()
        db.refresh(p)
        reconciled = True
        try:
            from backend.routers.notifications import clear_product_dismissed
            clear_product_dismissed(p.id)
        except Exception:
            pass
        invalidate_products_cache()

    return {
        "status": "success",
        "sku": p.sku,
        "productName": p.name,
        "expectedCount": expected,
        "detectedCount": detected,
        "discrepancy": discrepancy,
        "reconciled": reconciled,
        "currentStock": p.quantity,
        "timestamp": datetime.utcnow().isoformat(),
    }
