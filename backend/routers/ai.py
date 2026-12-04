from typing import Any, Dict, List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from backend.auth_utils import get_optional_current_user
from backend.database import get_db
import backend.models.core as models
from backend.schemas.anomaly import AIInsightsSummaryResponse
from backend.schemas.billing_ai import (
    BillingAnomaliesResponse,
    CashFlowForecastResponse,
    ParsedInvoiceResponse,
)
from backend.schemas.forecasting import InventoryRisksResponse, ProductForecastResponse
from backend.services.agent import get_agent_logs, run_agent_turn, stream_agent_turn
from backend.services.anomaly_detection import get_ai_insights_summary
from backend.services.billing_ai import (
    detect_billing_anomalies,
    forecast_cash_inflow,
    parse_uploaded_invoice,
)
from backend.services.forecasting import (
    calculate_inventory_forecasts,
    get_inventory_risks,
    get_product_forecast,
)

router = APIRouter(prefix="/api/ai", tags=["AI Engine"])


@router.get("/insights")
def get_ai_insights(db: Session = Depends(get_db)):
    """
    Calculates live inventory forecasting, burn rates, days until stockout,
    safety stock reorder recommendations, and anomalies based on real database records.
    """
    return calculate_inventory_forecasts(db)


@router.get("/insights/summary", response_model=AIInsightsSummaryResponse)
def get_insights_summary(db: Session = Depends(get_db)):
    """
    Unified AI Insights & Risk Alerts summary across inventory risks,
    billing health, order spikes, and inventory shrinkage for the main dashboard.
    """
    return get_ai_insights_summary(db)


@router.get("/anomalies")
def get_ai_anomalies(db: Session = Depends(get_db)):
    """
    Returns statistical demand anomalies and stockout risks computed from live telemetry.
    """
    insights = calculate_inventory_forecasts(db)
    return {
        "status": insights.get("status", "active"),
        "generatedAt": insights.get("generatedAt"),
        "anomalies": insights.get("anomalies", []),
    }


@router.get("/forecast/{product_id}", response_model=ProductForecastResponse)
def get_forecast_for_product(product_id: str, db: Session = Depends(get_db)):
    """
    Multi-model demand forecast (daily 14d & weekly 4w with p10/p50/p90 bounds),
    dynamic ROP/safety stock, stockout risk score, and dead-stock analysis for a single SKU or ID.
    """
    forecast = get_product_forecast(product_id, db)
    if not forecast:
        raise HTTPException(status_code=404, detail=f"Product '{product_id}' not found")
    return forecast


@router.get("/inventory-risks", response_model=InventoryRisksResponse)
def get_catalog_inventory_risks(db: Session = Depends(get_db)):
    """
    Full-catalog stockout risk scores (0-100%), dynamic reorder points,
    supplier lead-time estimates, and dead-stock/slow-moving markdown recommendations.
    """
    return get_inventory_risks(db)


@router.post("/billing/parse-invoice", response_model=ParsedInvoiceResponse)
async def parse_invoice_upload(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Extracts vendor/customer, invoice number, dates, line items, taxes, and totals from
    an uploaded PDF, image, or text invoice and auto-reconciles against Orders/POs.
    """
    file_bytes = await file.read()
    return parse_uploaded_invoice(
        file_bytes=file_bytes,
        filename=file.filename or "invoice",
        content_type=file.content_type or "application/octet-stream",
        db=db,
    )


@router.get("/billing/cashflow-forecast", response_model=CashFlowForecastResponse)
def get_billing_cashflow_forecast(db: Session = Depends(get_db)):
    """
    Projects 30/60/90-day Accounts Receivable cash collections adjusted for
    customer historical payment delay patterns and AI delinquency risk scores.
    """
    return forecast_cash_inflow(db)


@router.get("/billing/anomalies", response_model=BillingAnomaliesResponse)
def get_billing_anomalies(db: Session = Depends(get_db)):
    """
    Detects duplicate invoices, tax calculation mismatches, and unusual unit price deviations.
    """
    return detect_billing_anomalies(db)


@router.get("/agent/logs")
def read_agent_logs(limit: int = Query(20, ge=1, le=100)):
    """Returns recent AI Copilot request logs (latency, tools called, errors)."""
    return {"logs": get_agent_logs(limit)}


class ChatRequest(BaseModel):
    prompt: str = ""
    action: Optional[Dict[str, Any]] = None
    stream: bool = False


@router.post("/chat")
def chat_with_agent(req: ChatRequest, request: Request, db: Session = Depends(get_db)):
    """
    Autonomous Operations Copilot endpoint with Inventory ML & Billing tools.
    Supports SSE streaming (when stream=True or Accept: text/event-stream)
    and standard JSON responses for backwards compatibility.
    """
    accept_header = (request.headers.get("accept") or "").lower()
    wants_stream = bool(req.stream) or ("text/event-stream" in accept_header)
    if wants_stream:
        return StreamingResponse(
            stream_agent_turn(req.prompt, db, req.action),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
    return run_agent_turn(req.prompt, db, req.action)


class ProcurementScanRequest(BaseModel):
    product_ids: Optional[List[str]] = None


class ProcurementApprovePayRequest(BaseModel):
    payment_method: str = "bank_transfer"
    reference_number: Optional[str] = None
    receive_stock_immediately: bool = False


class ProcurementRejectRequest(BaseModel):
    reason: Optional[str] = None


@router.post("/procurement-agent/run-scan")
def run_procurement_agent_scan(
    background_tasks: BackgroundTasks,
    payload: Optional[ProcurementScanRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """
    Autonomous Reorder Agent scan: inspects low-stock and out-of-stock SKUs,
    drafts Purchase Orders + itemized Supplier Bills, creates pending Admin approvals,
    and sends urgent notifications / Admin summary email.
    """
    if current_user and current_user.role == "Customer":
        raise HTTPException(status_code=403, detail="Only Admin or Manager users can run procurement scans.")
    from backend.services.procurement_agent import run_autonomous_reorder_scan

    p_ids = payload.product_ids if payload else None
    return run_autonomous_reorder_scan(db=db, background_tasks=background_tasks, product_ids=p_ids)


@router.get("/procurement-agent/requests")
def get_procurement_agent_requests(
    status_filter: Optional[str] = Query(None, alias="status"),
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """Lists AI-generated reorder & supplier bill payment approval requests."""
    if current_user and current_user.role == "Customer":
        raise HTTPException(status_code=403, detail="Access denied.")
    from backend.services.procurement_agent import list_procurement_requests

    return list_procurement_requests(db=db, status_filter=status_filter)


@router.post("/procurement-agent/requests/{request_id}/approve-and-pay")
def approve_and_pay_procurement(
    request_id: str,
    background_tasks: BackgroundTasks,
    payload: Optional[ProcurementApprovePayRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """
    Admin Human-in-the-Loop approval: settles Supplier Bill ('paid'), records outgoing
    Payment, finalizes Purchase Order ('ordered' or 'Received'), emails Supplier receipt,
    and returns full printable BillReceiptResponse.
    """
    from backend.services.procurement_agent import approve_and_pay_procurement_request

    opts = payload or ProcurementApprovePayRequest()
    return approve_and_pay_procurement_request(
        request_id=request_id,
        db=db,
        admin_user=current_user,
        payment_method=opts.payment_method,
        reference_number=opts.reference_number,
        receive_stock_immediately=opts.receive_stock_immediately,
        background_tasks=background_tasks,
    )


@router.post("/procurement-agent/requests/{request_id}/reject")
def reject_procurement(
    request_id: str,
    payload: Optional[ProcurementRejectRequest] = None,
    db: Session = Depends(get_db),
    current_user: Optional[models.User] = Depends(get_optional_current_user),
):
    """Rejects and cancels an AI-drafted reorder request, linked Supplier Bill, and draft PO."""
    from backend.services.procurement_agent import reject_procurement_request

    return reject_procurement_request(
        request_id=request_id,
        db=db,
        admin_user=current_user,
        reason=payload.reason if payload else None,
    )
