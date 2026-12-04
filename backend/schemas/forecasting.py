from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class QuantileForecastPoint(BaseModel):
    label: str
    date: str
    p10: float = Field(..., ge=0.0, description="10th percentile lower demand bound")
    p50: float = Field(..., ge=0.0, description="50th percentile median demand forecast")
    p90: float = Field(..., ge=0.0, description="90th percentile upper demand bound")


class ModelEvaluation(BaseModel):
    modelName: str
    mae: Optional[float] = None
    rmse: Optional[float] = None
    selected: bool = False


class ReorderMetrics(BaseModel):
    dynamicReorderPoint: int = Field(..., ge=0)
    safetyStock: int = Field(..., ge=0)
    leadTimeDays: float = Field(..., ge=0.0)
    leadTimeStdDays: float = Field(..., ge=0.0)
    leadTimeSource: str
    serviceLevelTarget: float = Field(..., ge=0.0, le=1.0)
    pendingInboundQty: int = Field(0, ge=0)
    recommendedOrderQty: int = Field(..., ge=0)
    estimatedOrderCost: float = Field(..., ge=0.0)
    urgency: Literal["Critical", "Moderate", "Routine", "Optimal"]


class StockoutRiskDetail(BaseModel):
    riskScore: int = Field(..., ge=0, le=100)
    riskTier: Literal["Critical", "High", "Moderate", "Low"]
    daysUntilStockout: int = Field(..., ge=0)
    expectedDemandDuringLeadTime: float = Field(..., ge=0.0)
    stockoutProbability: float = Field(..., ge=0.0, le=1.0)
    factors: List[str] = Field(default_factory=list)


class DeadStockAnalysis(BaseModel):
    isDeadStock: bool
    isSlowMoving: bool
    sellThroughRate: float = Field(..., ge=0.0, le=1.0)
    daysOfSupply: Optional[float] = None
    daysSinceLastSale: Optional[int] = None
    tiedUpCapital: float = Field(..., ge=0.0)
    recommendedMarkdownTier: Optional[str] = None
    recommendedDiscountPct: int = Field(0, ge=0, le=90)
    projectedRecoveryValue: float = Field(..., ge=0.0)
    rationale: str


class ProductForecastResponse(BaseModel):
    productId: str
    sku: str
    productName: str
    category: str
    supplier: str
    currentStock: int = Field(..., ge=0)
    unitPrice: float = Field(..., ge=0.0)
    unitCost: float = Field(..., ge=0.0)
    historyDaysAnalyzed: int = Field(..., ge=0)
    activeSaleDays: int = Field(..., ge=0)
    historicalDailyAvg: float = Field(..., ge=0.0)
    historicalDailyStd: float = Field(..., ge=0.0)
    selectedModel: str
    fallbackUsed: bool
    confidenceScore: float = Field(..., ge=0.0, le=1.0)
    modelEvaluations: List[ModelEvaluation] = Field(default_factory=list)
    dailyForecast: List[QuantileForecastPoint] = Field(default_factory=list)
    weeklyForecast: List[QuantileForecastPoint] = Field(default_factory=list)
    reorder: ReorderMetrics
    stockoutRisk: StockoutRiskDetail
    deadStock: DeadStockAnalysis
    generatedAt: str


class InventoryRiskItem(BaseModel):
    productId: str
    sku: str
    productName: str
    category: str
    supplier: str
    currentStock: int = Field(..., ge=0)
    selectedModel: str
    fallbackUsed: bool
    dailyDemandP50: float = Field(..., ge=0.0)
    weeklyDemandP50: float = Field(..., ge=0.0)
    weeklyDemandP10: float = Field(..., ge=0.0)
    weeklyDemandP90: float = Field(..., ge=0.0)
    dynamicReorderPoint: int = Field(..., ge=0)
    safetyStock: int = Field(..., ge=0)
    leadTimeDays: float = Field(..., ge=0.0)
    pendingInboundQty: int = Field(0, ge=0)
    recommendedOrderQty: int = Field(..., ge=0)
    estimatedOrderCost: float = Field(..., ge=0.0)
    urgency: Literal["Critical", "Moderate", "Routine", "Optimal"]
    riskScore: int = Field(..., ge=0, le=100)
    riskTier: Literal["Critical", "High", "Moderate", "Low"]
    daysUntilStockout: int = Field(..., ge=0)
    isDeadStock: bool
    isSlowMoving: bool
    sellThroughRate: float = Field(..., ge=0.0, le=1.0)
    tiedUpCapital: float = Field(..., ge=0.0)
    recommendedMarkdownTier: Optional[str] = None
    recommendedDiscountPct: int = Field(0, ge=0, le=90)


class InventoryRiskSummary(BaseModel):
    totalProductsAnalyzed: int = Field(..., ge=0)
    criticalRiskCount: int = Field(..., ge=0)
    highRiskCount: int = Field(..., ge=0)
    moderateRiskCount: int = Field(..., ge=0)
    lowRiskCount: int = Field(..., ge=0)
    averageRiskScore: float = Field(..., ge=0.0, le=100.0)
    deadStockCount: int = Field(..., ge=0)
    slowMovingCount: int = Field(..., ge=0)
    deadStockCapitalAtRisk: float = Field(..., ge=0.0)
    recommendedReorderUnits: int = Field(..., ge=0)
    recommendedReorderSpend: float = Field(..., ge=0.0)


class InventoryRisksResponse(BaseModel):
    status: str = "active"
    generatedAt: str
    summary: InventoryRiskSummary
    highRiskItems: List[InventoryRiskItem] = Field(default_factory=list)
    deadStockItems: List[InventoryRiskItem] = Field(default_factory=list)
    allItems: List[InventoryRiskItem] = Field(default_factory=list)


class DashboardAtRiskSku(BaseModel):
    productId: str
    sku: str
    name: str
    currentStock: int
    riskScore: int
    riskTier: Literal["Critical", "High", "Moderate", "Low"]
    daysUntilStockout: int
    recommendedOrderQty: int
    dynamicReorderPoint: int


class DashboardMarkdownOpportunity(BaseModel):
    productId: str
    sku: str
    name: str
    currentStock: int
    sellThroughRate: float
    tiedUpCapital: float
    recommendedDiscountPct: int
    recommendedMarkdownTier: str


class DashboardIntelligenceSummary(BaseModel):
    averageRiskScore: float
    criticalRiskCount: int
    highRiskCount: int
    deadStockCount: int
    slowMovingCount: int
    deadStockCapitalAtRisk: float
    recommendedReorderSpend: float
    topAtRiskSkus: List[DashboardAtRiskSku] = Field(default_factory=list)
    topMarkdownOpportunities: List[DashboardMarkdownOpportunity] = Field(default_factory=list)
    generatedAt: str
