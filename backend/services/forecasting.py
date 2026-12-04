import math
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from sqlalchemy.orm import Session, joinedload
import backend.models.core as models
from backend.schemas.forecasting import (
    DashboardAtRiskSku,
    DashboardIntelligenceSummary,
    DashboardMarkdownOpportunity,
    DeadStockAnalysis,
    InventoryRiskItem,
    InventoryRiskSummary,
    InventoryRisksResponse,
    ModelEvaluation,
    ProductForecastResponse,
    QuantileForecastPoint,
    ReorderMetrics,
    StockoutRiskDetail,
)

Z_P90 = 1.28155  # 90th percentile normal z-score for symmetric p10/p90 bounds
Z_SERVICE_95 = 1.64485  # 95% cycle service level z-score for safety stock


def _to_date(dt: Optional[datetime]) -> Optional[date]:
    if not dt:
        return None
    if isinstance(dt, datetime):
        return dt.date()
    return dt


def _mean(vals: List[float]) -> float:
    return sum(vals) / len(vals) if vals else 0.0


def _std(vals: List[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = _mean(vals)
    var = sum((x - m) ** 2 for x in vals) / (len(vals) - 1)
    return math.sqrt(max(0.0, var))


def _normal_cdf(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


# ---------------------------------------------------------------------------
# Candidate Statistical / ML Forecasting Models (Dependency-free & fast)
# ---------------------------------------------------------------------------

def _forecast_ewma(series: List[float], horizon: int, alpha: float = 0.30) -> List[float]:
    """Exponentially Weighted Moving Average forecast."""
    if not series:
        return [0.0] * horizon
    level = series[0]
    for y in series[1:]:
        level = alpha * y + (1.0 - alpha) * level
    level = max(0.0, level)
    return [level] * horizon


def _forecast_holt_linear(
    series: List[float],
    horizon: int,
    alpha: float = 0.35,
    beta: float = 0.15,
    phi: float = 0.88,
) -> List[float]:
    """Holt's damped linear trend exponential smoothing."""
    if not series:
        return [0.0] * horizon
    if len(series) == 1:
        return [max(0.0, series[0])] * horizon

    level = series[0]
    trend = series[1] - series[0]
    for y in series[1:]:
        prev_level = level
        level = alpha * y + (1.0 - alpha) * (level + phi * trend)
        trend = beta * (level - prev_level) + (1.0 - beta) * (phi * trend)

    preds: List[float] = []
    damped_sum = 0.0
    for h in range(1, horizon + 1):
        damped_sum += phi ** h
        preds.append(max(0.0, level + damped_sum * trend))
    return preds


def _forecast_linear_trend(series: List[float], horizon: int, damping: float = 0.85) -> List[float]:
    """Ordinary Least Squares (OLS) linear trend regression with horizon damping."""
    n = len(series)
    if n == 0:
        return [0.0] * horizon
    if n == 1:
        return [max(0.0, series[0])] * horizon

    x_mean = (n - 1) / 2.0
    y_mean = _mean(series)
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(series))
    den = sum((i - x_mean) ** 2 for i in range(n))
    slope = num / den if den > 0 else 0.0
    intercept = y_mean - slope * x_mean
    last_fitted = max(0.0, intercept + slope * (n - 1))

    preds: List[float] = []
    cum_slope = 0.0
    for h in range(1, horizon + 1):
        cum_slope += slope * (damping ** h)
        preds.append(max(0.0, last_fitted + cum_slope))
    return preds


def _forecast_croston_sba(series: List[float], horizon: int, alpha: float = 0.25) -> List[float]:
    """Syntetos-Boylan Approximation (Croston's method) for intermittent/sparse demand."""
    if not series:
        return [0.0] * horizon
    non_zero = [y for y in series if y > 0]
    if not non_zero:
        return [0.0] * horizon

    z = non_zero[0]
    p = max(1.0, len(series) / max(1, len(non_zero)))
    q = 1
    for y in series:
        if y > 0:
            z = alpha * y + (1.0 - alpha) * z
            p = alpha * q + (1.0 - alpha) * p
            q = 1
        else:
            q += 1

    rate = max(0.0, (1.0 - alpha / 2.0) * (z / max(1.0, p)))
    return [rate] * horizon


def _forecast_cold_start_fallback(
    total_sold: float,
    span_days: int,
    reorder_level: int,
    category_avg_velocity: float,
    horizon: int,
) -> float:
    """
    Automatic fallback for SKUs with short history or sparse observations.
    Blends observed velocity with a conservative category prior when demand exists,
    and avoids inflating demand for zero-sale dormant SKUs.
    """
    observed_vel = total_sold / max(1, span_days)
    if total_sold > 0:
        # Bayesian shrinkage between observed SKU rate and category prior
        weight = min(1.0, total_sold / 10.0)
        prior = max(0.1, category_avg_velocity)
        return max(0.05, weight * observed_vel + (1.0 - weight) * prior)

    # Zero recorded sales: only assign minimal trickle if item is stocked near/below ROP
    # with zero history; keep dead-stock candidates accurately near zero.
    if reorder_level > 0 and category_avg_velocity > 0:
        return round(min(0.15, category_avg_velocity * 0.2), 3)
    return 0.0


def _evaluate_and_select_model(
    series: List[float],
    total_sold: float,
    active_sale_days: int,
    reorder_level: int,
    category_avg_velocity: float,
    horizon: int = 28,
) -> Tuple[str, bool, List[float], float, List[ModelEvaluation]]:
    """
    Backtests candidate statistical/ML models on recent holdout days when sufficient
    history exists; falls back automatically to cold-start Bayesian baseline otherwise.
    Returns: (selected_model, fallback_used, future_preds, residual_std, evaluations)
    """
    n = len(series)
    candidates = {
        "ewma": _forecast_ewma,
        "holt_linear": _forecast_holt_linear,
        "linear_trend": _forecast_linear_trend,
        "croston_sba": _forecast_croston_sba,
    }

    if active_sale_days < 3 or n < 10:
        base_rate = _forecast_cold_start_fallback(
            total_sold=total_sold,
            span_days=max(7, n),
            reorder_level=reorder_level,
            category_avg_velocity=category_avg_velocity,
            horizon=horizon,
        )
        preds = [base_rate] * horizon
        empirical_std = _std(series) if n >= 2 else 0.0
        sigma = max(empirical_std, math.sqrt(max(base_rate, 0.04)) * 0.45)
        evals = [
            ModelEvaluation(modelName="cold_start_fallback", mae=None, rmse=None, selected=True)
        ]
        return "cold_start_fallback", True, preds, sigma, evals

    eval_days = min(7, max(3, n // 4))
    train = series[:-eval_days]
    actual = series[-eval_days:]

    eval_results: List[Tuple[str, float, float]] = []
    for name, fn in candidates.items():
        val_preds = fn(train, eval_days)
        errors = [actual[i] - val_preds[i] for i in range(eval_days)]
        mae = sum(abs(e) for e in errors) / eval_days
        rmse = math.sqrt(sum(e * e for e in errors) / eval_days)
        eval_results.append((name, round(mae, 4), round(rmse, 4)))

    # Pick model with lowest RMSE (tie-break by MAE)
    eval_results.sort(key=lambda item: (item[2], item[1]))
    best_name, _, best_rmse = eval_results[0]

    evaluations = [
        ModelEvaluation(
            modelName=name,
            mae=mae,
            rmse=rmse,
            selected=(name == best_name),
        )
        for name, mae, rmse in eval_results
    ]

    full_preds = candidates[best_name](series, horizon)
    series_std = _std(series)
    sigma = max(best_rmse, series_std * 0.65, math.sqrt(max(_mean(full_preds), 0.04)) * 0.35)
    return best_name, False, full_preds, sigma, evaluations


# ---------------------------------------------------------------------------
# Context Loading & Product Intelligence Computation
# ---------------------------------------------------------------------------

def _load_forecast_context(db: Session) -> Dict[str, Any]:
    products = (
        db.query(models.Product)
        .options(
            joinedload(models.Product.category_obj),
            joinedload(models.Product.supplier_obj),
        )
        .all()
    )
    orders = db.query(models.Order).all()
    order_items = db.query(models.OrderItem).all()
    transactions = db.query(models.InventoryTransaction).all()
    purchase_orders = (
        db.query(models.PurchaseOrder)
        .options(
            joinedload(models.PurchaseOrder.items),
            joinedload(models.PurchaseOrder.supplier),
        )
        .all()
    )

    today = datetime.utcnow().date()
    order_map = {o.id: o for o in orders}

    # Collect per-product dated sales (without double-counting order-linked transactions)
    events_by_product: Dict[str, List[Tuple[date, int]]] = {}
    all_activity_dates: List[date] = []

    for item in order_items:
        order = order_map.get(item.order_id)
        if not order or order.status not in ("Accepted", "Completed"):
            continue
        d = _to_date(order.date) or today
        all_activity_dates.append(d)
        events_by_product.setdefault(item.product_id, []).append((d, int(item.quantity or 0)))

    for tx in transactions:
        if tx.type == "stock-out" and (tx.quantity_change or 0) < 0:
            notes_l = (tx.notes or "").lower()
            if not (notes_l.startswith("order ") or notes_l.startswith("supplier accepted")):
                d = _to_date(tx.timestamp) or today
                all_activity_dates.append(d)
                events_by_product.setdefault(tx.product_id, []).append((d, abs(int(tx.quantity_change))))

    # Determine reference end date: today if recent activity exists (<= 45 days),
    # otherwise the dataset's latest activity date so historical/seeded data remains meaningful.
    latest_activity = max(all_activity_dates) if all_activity_dates else today
    reference_end = today if (today - latest_activity).days <= 45 else latest_activity

    # Map purchase orders by supplier & by product
    pos_by_supplier: Dict[str, List[models.PurchaseOrder]] = {}
    po_items_by_product: Dict[str, List[Tuple[models.PurchaseOrder, models.PurchaseOrderItem]]] = {}
    for po in purchase_orders:
        if po.supplier_id:
            pos_by_supplier.setdefault(po.supplier_id, []).append(po)
        for poi in po.items:
            po_items_by_product.setdefault(poi.product_id, []).append((po, poi))

    # Compute category average velocity prior (using 14-day baseline)
    cat_totals: Dict[str, List[float]] = {}
    for p in products:
        ev = events_by_product.get(p.id, [])
        tot = sum(q for _, q in ev)
        cat_key = p.category_id or "default"
        cat_totals.setdefault(cat_key, []).append(tot / 14.0)

    cat_prior = {k: _mean(v) for k, v in cat_totals.items()}

    return {
        "products": products,
        "orders": orders,
        "transactions": transactions,
        "events_by_product": events_by_product,
        "pos_by_supplier": pos_by_supplier,
        "po_items_by_product": po_items_by_product,
        "cat_prior": cat_prior,
        "today": today,
        "reference_end": reference_end,
    }


def _estimate_lead_time(
    product: models.Product,
    ctx: Dict[str, Any],
) -> Tuple[float, float, str, int]:
    """
    Estimates supplier lead time (mean days, std days, explanation, pending inbound qty)
    using Supplier.rating and PurchaseOrder / PurchaseOrderItem records.
    """
    reference_end: date = ctx["reference_end"]
    supplier = product.supplier_obj
    rating = float(supplier.rating) if supplier and supplier.rating else 4.2

    # Base lead time from supplier rating: 5.0★ -> 2.5d, 4.0★ -> 3.8d, 3.0★ -> 5.5d
    base_lt = max(2.0, round(7.8 - (rating * 1.05), 1))
    lt_std = max(0.4, round(0.4 + max(0.0, 5.0 - rating) * 0.45, 2))

    sup_pos = ctx["pos_by_supplier"].get(product.supplier_id or "", [])
    prod_pos = ctx["po_items_by_product"].get(product.id, [])

    pending_inbound = sum(
        int(poi.quantity or 0)
        for po, poi in prod_pos
        if po.status in ("Pending", "Approved")
    )

    pending_ages: List[int] = []
    received_count = 0
    for po in sup_pos:
        po_dt = _to_date(po.date)
        if po.status in ("Pending", "Approved") and po_dt:
            pending_ages.append(max(0, (reference_end - po_dt).days))
        elif po.status == "Received":
            received_count += 1

    # Incorporate pending PO backlog / aging into effective lead time & uncertainty
    if pending_ages:
        avg_pending_age = _mean([float(a) for a in pending_ages])
        if avg_pending_age > base_lt:
            base_lt = round(min(14.0, (base_lt + avg_pending_age) / 2.0), 1)
            lt_std = round(min(4.0, lt_std + 0.5), 2)

    source_parts = [f"Supplier rating ({rating:.1f}★)"]
    if received_count > 0:
        source_parts.append(f"{received_count} received PO(s)")
    if pending_ages:
        source_parts.append(f"{len(pending_ages)} pending PO(s)")

    return base_lt, lt_std, " + ".join(source_parts), pending_inbound


def _build_product_intelligence(
    product: models.Product,
    ctx: Dict[str, Any],
    lookback_days: int = 30,
) -> ProductForecastResponse:
    reference_end: date = ctx["reference_end"]
    events: List[Tuple[date, int]] = ctx["events_by_product"].get(product.id, [])

    # Build daily demand series over lookback window [reference_end - lookback_days + 1 .. reference_end]
    start_date = reference_end - timedelta(days=lookback_days - 1)
    daily_buckets: Dict[date, float] = {
        start_date + timedelta(days=i): 0.0 for i in range(lookback_days)
    }

    last_sale_date: Optional[date] = None
    total_sold = 0
    for d, qty in events:
        total_sold += qty
        if last_sale_date is None or d > last_sale_date:
            last_sale_date = d
        if start_date <= d <= reference_end:
            daily_buckets[d] = daily_buckets.get(d, 0.0) + float(qty)

    ordered_dates = sorted(daily_buckets.keys())
    series = [daily_buckets[d] for d in ordered_dates]
    active_sale_days = sum(1 for v in series if v > 0)

    cat_avg = ctx["cat_prior"].get(product.category_id or "default", 0.2)
    selected_model, fallback_used, future_28d, sigma, model_evals = _evaluate_and_select_model(
        series=series,
        total_sold=float(total_sold),
        active_sale_days=active_sale_days,
        reorder_level=int(product.reorder_level or 0),
        category_avg_velocity=cat_avg,
        horizon=28,
    )

    # Confidence score derived from history depth & backtest fit
    hist_avg = _mean(series)
    hist_std = _std(series)
    if fallback_used:
        confidence_score = round(min(0.82, max(0.55, 0.58 + 0.04 * min(total_sold, 6))), 2)
    else:
        cv = sigma / max(0.1, _mean(future_28d[:7]))
        confidence_score = round(min(0.96, max(0.65, 0.94 - 0.12 * min(cv, 2.0))), 2)

    # Build 14-day daily quantile forecast (p10, p50, p90)
    daily_forecast: List[QuantileForecastPoint] = []
    for h in range(1, 15):
        f_date = reference_end + timedelta(days=h)
        p50 = round(max(0.0, future_28d[h - 1]), 2)
        h_sigma = sigma * math.sqrt(1.0 + 0.08 * (h - 1))
        p10 = round(max(0.0, p50 - Z_P90 * h_sigma), 2)
        p90 = round(max(p50, p50 + Z_P90 * h_sigma), 2)
        daily_forecast.append(
            QuantileForecastPoint(
                label=f"Day {h}",
                date=f_date.isoformat(),
                p10=p10,
                p50=p50,
                p90=p90,
            )
        )

    # Build 4-week aggregated quantile forecast
    weekly_forecast: List[QuantileForecastPoint] = []
    for w in range(4):
        w_start = reference_end + timedelta(days=w * 7 + 1)
        slice_p50 = future_28d[w * 7 : (w + 1) * 7]
        w_p50 = round(sum(slice_p50), 2)
        # Aggregate daily variance over 7 days
        w_var = sum((sigma * math.sqrt(1.0 + 0.08 * (w * 7 + d_idx))) ** 2 for d_idx in range(7))
        w_sigma = math.sqrt(w_var)
        w_p10 = round(max(0.0, w_p50 - Z_P90 * w_sigma), 2)
        w_p90 = round(max(w_p50, w_p50 + Z_P90 * w_sigma), 2)
        weekly_forecast.append(
            QuantileForecastPoint(
                label=f"Week {w + 1}",
                date=w_start.isoformat(),
                p10=w_p10,
                p50=w_p50,
                p90=w_p90,
            )
        )

    # Lead time, Dynamic Safety Stock, Dynamic ROP
    lead_time_days, lead_time_std, lead_time_source, pending_inbound = _estimate_lead_time(product, ctx)
    avg_daily_forecast = _mean(future_28d[:14])
    current_stock = max(0, int(product.quantity or 0))
    unit_price = float(product.price or 0.0)
    unit_cost = float(product.cost or 0.0)

    lt_variance = (lead_time_days * (sigma ** 2)) + ((avg_daily_forecast ** 2) * (lead_time_std ** 2))
    lt_std_demand = math.sqrt(max(0.0, lt_variance))

    calc_safety = math.ceil(Z_SERVICE_95 * lt_std_demand) if avg_daily_forecast > 0 else 0
    safety_stock = max(calc_safety, int(product.safety_stock or 0))
    if avg_daily_forecast > 0 and safety_stock == 0:
        safety_stock = 1

    dynamic_rop = (
        max(1, math.ceil(avg_daily_forecast * lead_time_days + safety_stock))
        if avg_daily_forecast > 0
        else int(product.reorder_level or 0)
    )

    expected_lt_demand = round(avg_daily_forecast * lead_time_days, 2)
    target_cover_30d = math.ceil(avg_daily_forecast * 30.0 + safety_stock)
    net_position = current_stock + pending_inbound

    if net_position <= max(int(product.reorder_level or 0), dynamic_rop):
        rec_qty = max(10 if avg_daily_forecast > 0 else 0, target_cover_30d - net_position)
        if avg_daily_forecast == 0 and current_stock <= int(product.reorder_level or 0):
            rec_qty = max(10, int(product.reorder_level or 10) * 2 - net_position)
    else:
        rec_qty = 0

    if current_stock <= 0:
        urgency = "Critical"
    elif current_stock <= safety_stock or current_stock <= int(product.reorder_level or 0):
        urgency = "Moderate"
    elif current_stock <= dynamic_rop:
        urgency = "Routine"
    else:
        urgency = "Optimal"

    # Days until stockout
    if current_stock <= 0:
        days_left = 0
    elif avg_daily_forecast <= 0.01:
        days_left = 999
    else:
        days_left = max(1, int(current_stock / avg_daily_forecast))

    # 0-100% Stockout Risk Score
    risk_factors: List[str] = []
    if lt_std_demand > 0.01:
        z_cover = (current_stock - expected_lt_demand) / lt_std_demand
        stockout_prob = round(min(1.0, max(0.0, 1.0 - _normal_cdf(z_cover))), 4)
    else:
        stockout_prob = 1.0 if current_stock <= 0 else 0.0

    prob_component = stockout_prob * 55.0
    if current_stock <= 0:
        coverage_component = 35.0
        risk_factors.append("Zero physical stock on hand")
    elif days_left <= lead_time_days:
        coverage_component = 30.0
        risk_factors.append(f"Projected stockout ({days_left}d) within supplier lead time ({lead_time_days}d)")
    elif days_left <= lead_time_days * 2:
        coverage_component = 16.0
        risk_factors.append(f"Stock buffer ({days_left}d) is under 2x supplier lead time")
    elif current_stock <= dynamic_rop:
        coverage_component = 10.0
        risk_factors.append(f"On-hand stock ({current_stock}) is at or below dynamic ROP ({dynamic_rop})")
    else:
        coverage_component = 0.0

    # Trend acceleration / volatility component (0-15 pts)
    trend_component = 0.0
    if len(future_28d) >= 14 and avg_daily_forecast > 0:
        first_w = _mean(future_28d[:7])
        second_w = _mean(future_28d[7:14])
        if second_w > first_w * 1.1:
            trend_component += 8.0
            risk_factors.append("Upward demand acceleration detected")
    if current_stock == 0 and total_sold > 0:
        trend_component += 10.0
        risk_factors.append(f"Active demand ({total_sold} units sold) while stocked out")
    elif avg_daily_forecast > 0 and sigma / max(0.1, avg_daily_forecast) > 1.0:
        trend_component += 6.0
        risk_factors.append("High daily demand volatility")

    relief = 0.0
    if pending_inbound > 0:
        if pending_inbound >= rec_qty and rec_qty > 0:
            relief = 12.0
        else:
            relief = 6.0
        risk_factors.append(f"{pending_inbound} units inbound on open Purchase Order(s)")

    if current_stock <= 0 and total_sold > 0 and pending_inbound == 0:
        risk_score = 100
    elif current_stock <= 0:
        risk_score = max(85, min(100, int(round(prob_component + coverage_component + trend_component - relief))))
    else:
        risk_score = max(0, min(100, int(round(prob_component + coverage_component + trend_component - relief))))

    if risk_score >= 75:
        risk_tier = "Critical"
    elif risk_score >= 50:
        risk_tier = "High"
    elif risk_score >= 25:
        risk_tier = "Moderate"
    else:
        risk_tier = "Low"

    if not risk_factors:
        risk_factors.append("Healthy stock coverage relative to forecast and lead time")

    # Dead-stock & slow-moving inventory detector + markdown tier recommendation
    sell_through_rate = round(total_sold / max(1, total_sold + current_stock), 4)
    days_of_supply = round(current_stock / avg_daily_forecast, 1) if avg_daily_forecast > 0.01 else (999.0 if current_stock > 0 else 0.0)
    days_since_last_sale = (reference_end - last_sale_date).days if last_sale_date else None
    tied_up_capital = round(current_stock * unit_cost, 2)

    days_to_expiry: Optional[int] = None
    if product.expiry_date:
        exp_date = _to_date(product.expiry_date)
        if exp_date:
            days_to_expiry = (exp_date - reference_end).days

    is_dead_stock = (
        current_stock > 0
        and (
            total_sold == 0
            or (days_since_last_sale is not None and days_since_last_sale >= 60)
            or (sell_through_rate < 0.05 and (days_of_supply or 0) > 120)
        )
    )
    is_slow_moving = (
        not is_dead_stock
        and current_stock > int(product.reorder_level or 0)
        and (sell_through_rate < 0.18 or (days_of_supply is not None and days_of_supply > 60))
    )

    markdown_tier: Optional[str] = None
    discount_pct = 0
    rationale = "Healthy turnover; no promotional markdown required."

    if current_stock > 0 and (is_dead_stock or is_slow_moving or (days_to_expiry is not None and days_to_expiry <= 45)):
        if days_to_expiry is not None and days_to_expiry <= 14:
            discount_pct = 50
            markdown_tier = "Tier 4 — Emergency Liquidation (50% Off)"
            rationale = f"Expires in {max(0, days_to_expiry)} day(s) with {current_stock} units on hand."
        elif is_dead_stock and ((days_to_expiry is not None and days_to_expiry <= 35) or tied_up_capital >= 500.0 or total_sold == 0 and current_stock >= 50):
            discount_pct = 35
            markdown_tier = "Tier 3 — Deep Clearance (35% Off)"
            rationale = (
                f"Zero recent sales ({sell_through_rate * 100:.1f}% sell-through) with "
                f"₹{tied_up_capital:,.2f} tied up in dormant inventory."
            )
        elif is_dead_stock or (days_of_supply is not None and days_of_supply > 90):
            discount_pct = 20
            markdown_tier = "Tier 2 — Accelerated Promo (20% Off)"
            rationale = (
                f"Low sell-through ({sell_through_rate * 100:.1f}%) and excess supply "
                f"({days_of_supply:.0f} days of cover)."
            )
        else:
            discount_pct = 10
            markdown_tier = "Tier 1 — Gentle Markdown (10% Off)"
            rationale = (
                f"Slow turnover ({sell_through_rate * 100:.1f}% sell-through, "
                f"{days_of_supply:.0f}d supply); light discount can accelerate cash conversion."
            )

    projected_recovery = round(current_stock * unit_price * (1.0 - discount_pct / 100.0), 2)

    return ProductForecastResponse(
        productId=product.id,
        sku=product.sku,
        productName=product.name,
        category=product.category_obj.name if product.category_obj else "General",
        supplier=product.supplier_obj.name if product.supplier_obj else "Direct Vendor",
        currentStock=current_stock,
        unitPrice=round(unit_price, 2),
        unitCost=round(unit_cost, 2),
        historyDaysAnalyzed=lookback_days,
        activeSaleDays=active_sale_days,
        historicalDailyAvg=round(hist_avg, 2),
        historicalDailyStd=round(hist_std, 2),
        selectedModel=selected_model,
        fallbackUsed=fallback_used,
        confidenceScore=confidence_score,
        modelEvaluations=model_evals,
        dailyForecast=daily_forecast,
        weeklyForecast=weekly_forecast,
        reorder=ReorderMetrics(
            dynamicReorderPoint=dynamic_rop,
            safetyStock=safety_stock,
            leadTimeDays=lead_time_days,
            leadTimeStdDays=lead_time_std,
            leadTimeSource=lead_time_source,
            serviceLevelTarget=0.95,
            pendingInboundQty=pending_inbound,
            recommendedOrderQty=rec_qty,
            estimatedOrderCost=round(rec_qty * unit_cost, 2),
            urgency=urgency,
        ),
        stockoutRisk=StockoutRiskDetail(
            riskScore=risk_score,
            riskTier=risk_tier,
            daysUntilStockout=days_left,
            expectedDemandDuringLeadTime=expected_lt_demand,
            stockoutProbability=stockout_prob,
            factors=risk_factors,
        ),
        deadStock=DeadStockAnalysis(
            isDeadStock=is_dead_stock,
            isSlowMoving=is_slow_moving,
            sellThroughRate=sell_through_rate,
            daysOfSupply=days_of_supply,
            daysSinceLastSale=days_since_last_sale,
            tiedUpCapital=tied_up_capital,
            recommendedMarkdownTier=markdown_tier,
            recommendedDiscountPct=discount_pct,
            projectedRecoveryValue=projected_recovery,
            rationale=rationale,
        ),
        generatedAt=datetime.utcnow().isoformat(),
    )


def _to_risk_item(pf: ProductForecastResponse) -> InventoryRiskItem:
    week1 = pf.weeklyForecast[0] if pf.weeklyForecast else None
    day1 = pf.dailyForecast[0] if pf.dailyForecast else None
    return InventoryRiskItem(
        productId=pf.productId,
        sku=pf.sku,
        productName=pf.productName,
        category=pf.category,
        supplier=pf.supplier,
        currentStock=pf.currentStock,
        selectedModel=pf.selectedModel,
        fallbackUsed=pf.fallbackUsed,
        dailyDemandP50=day1.p50 if day1 else 0.0,
        weeklyDemandP50=week1.p50 if week1 else 0.0,
        weeklyDemandP10=week1.p10 if week1 else 0.0,
        weeklyDemandP90=week1.p90 if week1 else 0.0,
        dynamicReorderPoint=pf.reorder.dynamicReorderPoint,
        safetyStock=pf.reorder.safetyStock,
        leadTimeDays=pf.reorder.leadTimeDays,
        pendingInboundQty=pf.reorder.pendingInboundQty,
        recommendedOrderQty=pf.reorder.recommendedOrderQty,
        estimatedOrderCost=pf.reorder.estimatedOrderCost,
        urgency=pf.reorder.urgency,
        riskScore=pf.stockoutRisk.riskScore,
        riskTier=pf.stockoutRisk.riskTier,
        daysUntilStockout=pf.stockoutRisk.daysUntilStockout,
        isDeadStock=pf.deadStock.isDeadStock,
        isSlowMoving=pf.deadStock.isSlowMoving,
        sellThroughRate=pf.deadStock.sellThroughRate,
        tiedUpCapital=pf.deadStock.tiedUpCapital,
        recommendedMarkdownTier=pf.deadStock.recommendedMarkdownTier,
        recommendedDiscountPct=pf.deadStock.recommendedDiscountPct,
    )


# ---------------------------------------------------------------------------
# Public API Service Entrypoints
# ---------------------------------------------------------------------------

def get_product_forecast(product_identifier: str, db: Session) -> Optional[ProductForecastResponse]:
    """Returns full multi-model demand forecast, ROP, risk & dead-stock detail for one SKU/ID."""
    ctx = _load_forecast_context(db)
    target = product_identifier.strip().lower()
    for p in ctx["products"]:
        if p.id.lower() == target or p.sku.lower() == target:
            return _build_product_intelligence(p, ctx)
    return None


def get_inventory_risks(db: Session) -> InventoryRisksResponse:
    """Computes full-catalog stockout risk scores, dynamic ROPs, and dead-stock markdowns."""
    ctx = _load_forecast_context(db)
    forecasts = [_build_product_intelligence(p, ctx) for p in ctx["products"]]
    items = [_to_risk_item(pf) for pf in forecasts]
    items.sort(key=lambda x: (-x.riskScore, x.daysUntilStockout))

    critical_count = sum(1 for i in items if i.riskTier == "Critical")
    high_count = sum(1 for i in items if i.riskTier == "High")
    moderate_count = sum(1 for i in items if i.riskTier == "Moderate")
    low_count = sum(1 for i in items if i.riskTier == "Low")
    avg_risk = round(_mean([float(i.riskScore) for i in items]), 1) if items else 0.0

    dead_items = [i for i in items if i.isDeadStock]
    dead_items.sort(key=lambda x: -x.tiedUpCapital)
    slow_count = sum(1 for i in items if i.isSlowMoving)
    dead_capital = round(sum(i.tiedUpCapital for i in dead_items), 2)

    rec_units = sum(i.recommendedOrderQty for i in items)
    rec_spend = round(sum(i.estimatedOrderCost for i in items), 2)
    high_risk_items = [i for i in items if i.riskTier in ("Critical", "High")]

    return InventoryRisksResponse(
        status="active",
        generatedAt=datetime.utcnow().isoformat(),
        summary=InventoryRiskSummary(
            totalProductsAnalyzed=len(items),
            criticalRiskCount=critical_count,
            highRiskCount=high_count,
            moderateRiskCount=moderate_count,
            lowRiskCount=low_count,
            averageRiskScore=avg_risk,
            deadStockCount=len(dead_items),
            slowMovingCount=slow_count,
            deadStockCapitalAtRisk=dead_capital,
            recommendedReorderUnits=rec_units,
            recommendedReorderSpend=rec_spend,
        ),
        highRiskItems=high_risk_items,
        deadStockItems=dead_items,
        allItems=items,
    )


def get_dashboard_intelligence_summary(db: Session) -> DashboardIntelligenceSummary:
    """Builds a compact summary widget payload for Dashboard /api/dashboard/stats."""
    risks = get_inventory_risks(db)
    top_at_risk = [
        DashboardAtRiskSku(
            productId=i.productId,
            sku=i.sku,
            name=i.productName,
            currentStock=i.currentStock,
            riskScore=i.riskScore,
            riskTier=i.riskTier,
            daysUntilStockout=i.daysUntilStockout,
            recommendedOrderQty=i.recommendedOrderQty,
            dynamicReorderPoint=i.dynamicReorderPoint,
        )
        for i in risks.allItems[:5]
    ]

    markdown_candidates = [i for i in risks.allItems if i.recommendedDiscountPct > 0]
    markdown_candidates.sort(key=lambda x: -x.tiedUpCapital)
    top_markdowns = [
        DashboardMarkdownOpportunity(
            productId=i.productId,
            sku=i.sku,
            name=i.productName,
            currentStock=i.currentStock,
            sellThroughRate=i.sellThroughRate,
            tiedUpCapital=i.tiedUpCapital,
            recommendedDiscountPct=i.recommendedDiscountPct,
            recommendedMarkdownTier=i.recommendedMarkdownTier or "Tier 1 — Gentle Markdown (10% Off)",
        )
        for i in markdown_candidates[:5]
    ]

    return DashboardIntelligenceSummary(
        averageRiskScore=risks.summary.averageRiskScore,
        criticalRiskCount=risks.summary.criticalRiskCount,
        highRiskCount=risks.summary.highRiskCount,
        deadStockCount=risks.summary.deadStockCount,
        slowMovingCount=risks.summary.slowMovingCount,
        deadStockCapitalAtRisk=risks.summary.deadStockCapitalAtRisk,
        recommendedReorderSpend=risks.summary.recommendedReorderSpend,
        topAtRiskSkus=top_at_risk,
        topMarkdownOpportunities=top_markdowns,
        generatedAt=risks.generatedAt,
    )


def calculate_inventory_forecasts(db: Session) -> Dict[str, Any]:
    """
    Backwards-compatible payload for GET /api/ai/insights and GET /api/ai/anomalies,
    powered by the upgraded multi-model forecasting & risk intelligence engine.
    """
    ctx = _load_forecast_context(db)
    forecasts = [_build_product_intelligence(p, ctx) for p in ctx["products"]]

    predicted_low_stock: List[Dict[str, Any]] = []
    reorder_recommendations: List[Dict[str, Any]] = []
    fast_moving: List[str] = []
    slow_moving: List[str] = []
    anomalies: List[Dict[str, Any]] = []

    for pf in forecasts:
        daily_vel = round(pf.dailyForecast[0].p50, 2) if pf.dailyForecast else pf.historicalDailyAvg
        if pf.stockoutRisk.daysUntilStockout <= 10 or pf.stockoutRisk.riskScore >= 50 or pf.currentStock <= pf.reorder.dynamicReorderPoint:
            predicted_low_stock.append({
                "productId": pf.productId,
                "product": pf.productName,
                "sku": pf.sku,
                "currentStock": pf.currentStock,
                "dailyVelocity": daily_vel,
                "daysUntilStockout": pf.stockoutRisk.daysUntilStockout,
                "riskScore": pf.stockoutRisk.riskScore,
                "riskTier": pf.stockoutRisk.riskTier,
                "confidence": pf.confidenceScore,
                "selectedModel": pf.selectedModel,
            })

        if pf.reorder.recommendedOrderQty > 0:
            reorder_recommendations.append({
                "productId": pf.productId,
                "product": pf.productName,
                "sku": pf.sku,
                "suggestedQty": pf.reorder.recommendedOrderQty,
                "urgency": pf.reorder.urgency if pf.reorder.urgency != "Optimal" else "Routine",
                "leadTimeDays": pf.reorder.leadTimeDays,
                "dynamicReorderPoint": pf.reorder.dynamicReorderPoint,
                "safetyStock": pf.reorder.safetyStock,
                "supplier": pf.supplier,
                "reason": (
                    f"Stock ({pf.currentStock}) is below dynamic ROP ({pf.reorder.dynamicReorderPoint}); "
                    f"risk score {pf.stockoutRisk.riskScore}% with {pf.reorder.leadTimeDays}d lead time."
                ),
            })

        if daily_vel >= 0.45 and not pf.deadStock.isDeadStock:
            fast_moving.append(pf.productName)
        elif pf.deadStock.isDeadStock or pf.deadStock.isSlowMoving:
            slow_moving.append(pf.productName)

    # Cross-SKU Z-Score anomaly detection using modeled daily velocity
    velocities = [
        (pf.dailyForecast[0].p50 if pf.dailyForecast else pf.historicalDailyAvg)
        for pf in forecasts
    ]
    mean_v = _mean(velocities) if velocities else 0.3
    std_v = _std(velocities) if len(velocities) >= 2 else 0.3
    denom = std_v if std_v > 0.05 else 0.05

    for pf in forecasts:
        daily_vel = pf.dailyForecast[0].p50 if pf.dailyForecast else pf.historicalDailyAvg
        z_score = round((daily_vel - mean_v) / denom, 2)

        if z_score >= 1.8:
            anomalies.append({
                "type": "SURGE_DEMAND",
                "severity": "high" if z_score >= 2.5 else "medium",
                "sku": pf.sku,
                "product": pf.productName,
                "zScore": z_score,
                "message": (
                    f"Forecasted demand of {daily_vel:.2f}/day is a statistical outlier "
                    f"(z-score: +{z_score:.2f}, catalog mean: {mean_v:.2f})."
                ),
            })
        elif pf.currentStock == 0 and pf.historicalDailyAvg > 0:
            anomalies.append({
                "type": "STOCKOUT_ANOMALY",
                "severity": "high",
                "sku": pf.sku,
                "product": pf.productName,
                "zScore": round(-float(pf.reorder.dynamicReorderPoint) / max(1.0, float(pf.reorder.safetyStock)), 2),
                "message": (
                    f"Zero available stock while SKU exhibits active demand "
                    f"({pf.historicalDailyAvg:.2f}/day avg, {pf.stockoutRisk.riskScore}% risk)."
                ),
            })

    predicted_low_stock.sort(key=lambda x: (-x["riskScore"], x["daysUntilStockout"]))
    dead_stock_count = sum(1 for pf in forecasts if pf.deadStock.isDeadStock)

    return {
        "status": "active",
        "generatedAt": datetime.utcnow().isoformat(),
        "predictedLowStock": predicted_low_stock,
        "reorderRecommendations": reorder_recommendations,
        "fastMoving": fast_moving[:8],
        "slowMoving": slow_moving[:8],
        "anomalies": anomalies,
        "metrics": {
            "totalProductsAnalyzed": len(forecasts),
            "stockoutRiskCount": len(predicted_low_stock),
            "recommendedReordersCount": len(reorder_recommendations),
            "deadStockCount": dead_stock_count,
            "activeAnomalies": len(anomalies),
        },
    }
