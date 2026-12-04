import math
from datetime import datetime
from typing import Dict, List
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload
import backend.models.core as models
from backend.schemas.anomaly import AIInsightsSummaryResponse, OperationalAnomalyItem
from backend.services.billing_ai import detect_billing_anomalies, forecast_cash_inflow
from backend.services.forecasting import calculate_inventory_forecasts, get_inventory_risks


def _mean(vals: List[float]) -> float:
    return sum(vals) / len(vals) if vals else 0.0


def _std(vals: List[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = _mean(vals)
    return math.sqrt(sum((x - m) ** 2 for x in vals) / (len(vals) - 1))


def detect_order_spikes(db: Session) -> List[OperationalAnomalyItem]:
    """
    Detects sudden daily order volume/revenue spikes and individual high-value
    outlier orders relative to historical order baselines.
    """
    orders = (
        db.query(models.Order)
        .filter(models.Order.status.notin_(["Rejected", "Refunded"]))
        .order_by(models.Order.date.asc())
        .all()
    )
    if len(orders) < 3:
        return []

    alerts: List[OperationalAnomalyItem] = []

    # 1. Daily order revenue / count spikes
    daily_totals: Dict[str, float] = {}
    daily_counts: Dict[str, int] = {}
    for o in orders:
        day_key = o.date.strftime("%Y-%m-%d") if o.date else "unknown"
        daily_totals[day_key] = daily_totals.get(day_key, 0.0) + float(o.total or 0.0)
        daily_counts[day_key] = daily_counts.get(day_key, 0) + 1

    if len(daily_totals) >= 3:
        vals = list(daily_totals.values())
        m = _mean(vals)
        s = _std(vals)
        denom = s if s > 10.0 else max(10.0, m * 0.25)
        for day_key, day_val in daily_totals.items():
            z = round((day_val - m) / denom, 2)
            if z >= 1.8 and day_val > m * 1.5:
                alerts.append(
                    OperationalAnomalyItem(
                        id=f"anom_spike_day_{day_key}",
                        category="order_spike",
                        type="ORDER_VOLUME_SPIKE",
                        severity="high" if z >= 2.5 else "medium",
                        title=f"Order Revenue Spike on {day_key}",
                        message=(
                            f"Daily sales of ₹{day_val:,.2f} ({daily_counts[day_key]} order(s)) "
                            f"exceeded baseline mean ₹{m:,.2f} (z-score: +{z:.2f})."
                        ),
                        metricValue=round(day_val, 2),
                        baselineValue=round(m, 2),
                        zScore=z,
                    )
                )

    # 2. Single-order outlier check
    order_totals = [float(o.total or 0.0) for o in orders if (o.total or 0.0) > 0]
    if len(order_totals) >= 4:
        m_o = _mean(order_totals)
        s_o = _std(order_totals)
        denom_o = s_o if s_o > 5.0 else max(5.0, m_o * 0.3)
        for o in orders:
            tot = float(o.total or 0.0)
            z_o = round((tot - m_o) / denom_o, 2)
            if z_o >= 1.9 and tot > m_o * 1.8:
                alerts.append(
                    OperationalAnomalyItem(
                        id=f"anom_spike_ord_{o.id}",
                        category="order_spike",
                        type="SINGLE_ORDER_SURGE",
                        severity="medium",
                        title=f"Unusually Large Order {o.invoice}",
                        message=(
                            f"Order {o.invoice} from {o.customer} (₹{tot:,.2f}) is "
                            f"{tot / max(1.0, m_o):.1f}x the average order size (₹{m_o:,.2f})."
                        ),
                        invoiceNumber=o.invoice,
                        metricValue=round(tot, 2),
                        baselineValue=round(m_o, 2),
                        zScore=z_o,
                    )
                )

    return alerts


def detect_inventory_shrinkage(db: Session) -> List[OperationalAnomalyItem]:
    """
    Detects unexplained inventory shrinkage from negative stock adjustments
    (e.g., shelf audit discrepancies, manual write-offs) and loss/scrap locations.
    """
    alerts: List[OperationalAnomalyItem] = []

    neg_adjustments = (
        db.query(models.InventoryTransaction)
        .options(joinedload(models.InventoryTransaction.product))
        .filter(
            models.InventoryTransaction.type == "adjustment",
            models.InventoryTransaction.quantity_change < 0,
        )
        .all()
    )

    shrink_by_prod: Dict[str, Dict[str, object]] = {}
    for tx in neg_adjustments:
        pid = tx.product_id
        if pid not in shrink_by_prod:
            shrink_by_prod[pid] = {
                "product": tx.product,
                "units": 0,
                "events": 0,
            }
        shrink_by_prod[pid]["units"] = int(shrink_by_prod[pid]["units"]) + abs(int(tx.quantity_change or 0))
        shrink_by_prod[pid]["events"] = int(shrink_by_prod[pid]["events"]) + 1

    for pid, info in shrink_by_prod.items():
        prod: models.Product = info["product"]  # type: ignore
        units_lost = int(info["units"])  # type: ignore
        events = int(info["events"])  # type: ignore
        if not prod:
            continue
        loss_val = round(units_lost * float(prod.cost or 0.0), 2)
        threshold = max(3, int((prod.quantity or 0) * 0.10) + 1)
        if units_lost >= threshold or loss_val >= 100.0:
            alerts.append(
                OperationalAnomalyItem(
                    id=f"anom_shrink_{prod.id}",
                    category="inventory_shrinkage",
                    type="INVENTORY_SHRINKAGE",
                    severity="high" if (units_lost >= threshold * 2 or loss_val >= 300.0) else "medium",
                    title=f"Shrinkage Detected: {prod.name} ({prod.sku})",
                    message=(
                        f"{units_lost} unit(s) written off across {events} negative adjustment(s), "
                        f"representing ₹{loss_val:,.2f} in inventory cost loss."
                    ),
                    sku=prod.sku,
                    metricValue=loss_val,
                    baselineValue=float(threshold),
                )
            )

    # Also inspect loss/scrap location quants
    loss_quants = (
        db.query(models.StockQuant)
        .options(joinedload(models.StockQuant.product), joinedload(models.StockQuant.location))
        .join(models.Location, models.StockQuant.location_id == models.Location.id)
        .filter(models.Location.type == "loss", models.StockQuant.quantity > 0)
        .all()
    )
    for sq in loss_quants:
        if sq.product:
            loss_val = round(int(sq.quantity or 0) * float(sq.product.cost or 0.0), 2)
            alerts.append(
                OperationalAnomalyItem(
                    id=f"anom_loss_loc_{sq.id}",
                    category="inventory_shrinkage",
                    type="SCRAP_LOSS_LOCATION",
                    severity="medium",
                    title=f"Scrap/Loss Stock Logged: {sq.product.sku}",
                    message=(
                        f"{sq.quantity} unit(s) of {sq.product.name} sitting in '{sq.location.name}' "
                        f"(₹{loss_val:,.2f} cost impact)."
                    ),
                    sku=sq.product.sku,
                    metricValue=loss_val,
                )
            )

    return alerts


def detect_general_anomalies(db: Session) -> List[OperationalAnomalyItem]:
    """Combines order spikes, inventory shrinkage, demand anomalies, and billing anomalies."""
    alerts: List[OperationalAnomalyItem] = []
    alerts.extend(detect_order_spikes(db))
    alerts.extend(detect_inventory_shrinkage(db))

    inv_insights = calculate_inventory_forecasts(db)
    for a in inv_insights.get("anomalies", []):
        alerts.append(
            OperationalAnomalyItem(
                id=f"anom_dem_{a.get('sku', 'sku')}_{a.get('type', 'anom')}",
                category="demand_anomaly",
                type=a.get("type", "DEMAND_ANOMALY"),
                severity=a.get("severity", "medium"),
                title=f"{a.get('product', 'SKU')} ({a.get('sku', '')})",
                message=a.get("message", ""),
                sku=a.get("sku"),
                zScore=a.get("zScore"),
            )
        )

    bill_anom = detect_billing_anomalies(db)
    for ba in bill_anom.anomalies:
        alerts.append(
            OperationalAnomalyItem(
                id=ba.id,
                category="billing_anomaly",
                type=ba.type,
                severity=ba.severity,
                title=f"{ba.invoiceNumber} — {ba.customerName}",
                message=ba.message,
                invoiceNumber=ba.invoiceNumber,
                metricValue=ba.amountInvolved,
            )
        )

    severity_rank = {"high": 0, "medium": 1, "low": 2}
    alerts.sort(key=lambda x: severity_rank.get(x.severity, 3))
    return alerts


def get_ai_insights_summary(db: Session) -> AIInsightsSummaryResponse:
    """
    Unified AI Insights & Risk Alerts summary endpoint payload for the main dashboard.
    """
    risks = get_inventory_risks(db)
    cashflow = forecast_cash_inflow(db)
    all_alerts = detect_general_anomalies(db)

    overdue_invoices = (
        db.query(models.Invoice)
        .filter(
            models.Invoice.status == "overdue",
            or_(models.Invoice.bill_type == "customer_receivable", models.Invoice.bill_type.is_(None)),
        )
        .all()
    )
    overdue_balance = round(
        sum(max(0.0, float(i.total_amount or 0.0) - float(i.amount_paid or 0.0)) for i in overdue_invoices),
        2,
    )

    shrinkage_alerts = [a for a in all_alerts if a.category == "inventory_shrinkage"]
    order_spikes = [a for a in all_alerts if a.category == "order_spike"]
    billing_alerts = [a for a in all_alerts if a.category == "billing_anomaly"]
    demand_alerts = [a for a in all_alerts if a.category == "demand_anomaly"]

    projected_30d = cashflow.buckets[0].expectedCollection if cashflow.buckets else 0.0

    return AIInsightsSummaryResponse(
        status="active",
        generatedAt=datetime.utcnow().isoformat(),
        inventoryRisk={
            "totalProductsAnalyzed": risks.summary.totalProductsAnalyzed,
            "averageRiskScore": risks.summary.averageRiskScore,
            "criticalRiskCount": risks.summary.criticalRiskCount,
            "highRiskCount": risks.summary.highRiskCount,
            "deadStockCount": risks.summary.deadStockCount,
            "slowMovingCount": risks.summary.slowMovingCount,
            "deadStockCapitalAtRisk": risks.summary.deadStockCapitalAtRisk,
            "recommendedReorderSpend": risks.summary.recommendedReorderSpend,
        },
        billingHealth={
            "openReceivables": cashflow.totalOpenReceivables,
            "overdueInvoicesCount": len(overdue_invoices),
            "overdueReceivablesAmount": overdue_balance,
            "projectedCash30d": projected_30d,
            "projectedCash90d": cashflow.totalExpected90d,
            "weightedAvgDelayDays": cashflow.weightedAvgDelayDays,
        },
        anomalyCounts={
            "total": len(all_alerts),
            "highSeverity": sum(1 for a in all_alerts if a.severity == "high"),
            "orderSpikes": len(order_spikes),
            "inventoryShrinkage": len(shrinkage_alerts),
            "demandAnomalies": len(demand_alerts),
            "billingAnomalies": len(billing_alerts),
        },
        alerts=all_alerts[:15],
    )
