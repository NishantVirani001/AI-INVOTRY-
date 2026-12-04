from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class OperationalAnomalyItem(BaseModel):
    id: str
    category: Literal["order_spike", "inventory_shrinkage", "demand_anomaly", "billing_anomaly"]
    type: str
    severity: Literal["high", "medium", "low"]
    title: str
    message: str
    sku: Optional[str] = None
    invoiceNumber: Optional[str] = None
    metricValue: Optional[float] = None
    baselineValue: Optional[float] = None
    zScore: Optional[float] = None


class AIInsightsSummaryResponse(BaseModel):
    status: str = "active"
    generatedAt: str
    inventoryRisk: dict = Field(default_factory=dict)
    billingHealth: dict = Field(default_factory=dict)
    anomalyCounts: dict = Field(default_factory=dict)
    alerts: List[OperationalAnomalyItem] = Field(default_factory=list)
