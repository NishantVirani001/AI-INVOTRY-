from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class ExtractedLineItem(BaseModel):
    sku: Optional[str] = None
    description: str
    quantity: int = Field(1, gt=0)
    unitPrice: float = Field(0.0, ge=0.0)
    lineTotal: float = Field(0.0, ge=0.0)


class ReconciliationDiscrepancy(BaseModel):
    itemDescription: str
    sku: Optional[str] = None
    issueType: Literal["PRICE_MISMATCH", "QUANTITY_MISMATCH", "UNMATCHED_ITEM", "TOTAL_MISMATCH"]
    invoiceValue: float
    expectedValue: float
    variance: float
    message: str


class ParsedInvoiceResponse(BaseModel):
    filename: str
    contentType: str
    extractionMethod: str
    extractionConfidence: float = Field(..., ge=0.0, le=1.0)
    vendorOrCustomerName: str
    partyType: Literal["customer", "vendor", "unknown"] = "unknown"
    invoiceNumber: Optional[str] = None
    issueDate: Optional[str] = None
    dueDate: Optional[str] = None
    lineItems: List[ExtractedLineItem] = Field(default_factory=list)
    subtotal: float = Field(0.0, ge=0.0)
    taxRate: float = Field(0.0, ge=0.0)
    taxAmount: float = Field(0.0, ge=0.0)
    discountAmount: float = Field(0.0, ge=0.0)
    totalAmount: float = Field(0.0, ge=0.0)
    matchedRecordType: Optional[Literal["order", "purchase_order"]] = None
    matchedRecordId: Optional[str] = None
    matchedReference: Optional[str] = None
    reconciliationStatus: Literal["matched", "discrepancy_found", "unmatched"] = "unmatched"
    discrepancies: List[ReconciliationDiscrepancy] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
    rawTextPreview: str = ""


class InvoiceRiskScoreResult(BaseModel):
    riskScore: int = Field(..., ge=0, le=100)
    riskLabel: Literal["Low", "Medium", "High"]
    suggestedPaymentTerms: str
    factors: List[str] = Field(default_factory=list)


class BillingAnomalyItem(BaseModel):
    id: str
    type: Literal["DUPLICATE_INVOICE", "TAX_MISMATCH", "PRICE_DEVIATION"]
    severity: Literal["high", "medium", "low"]
    invoiceId: str
    invoiceNumber: str
    customerName: str
    relatedInvoiceNumber: Optional[str] = None
    amountInvolved: float = Field(..., ge=0.0)
    message: str


class BillingAnomaliesResponse(BaseModel):
    status: str = "active"
    generatedAt: str
    totalInvoicesScanned: int = Field(..., ge=0)
    anomalyCount: int = Field(..., ge=0)
    highSeverityCount: int = Field(..., ge=0)
    anomalies: List[BillingAnomalyItem] = Field(default_factory=list)


class CashFlowBucket(BaseModel):
    horizonDays: Literal[30, 60, 90]
    label: str
    contractedDue: float = Field(..., ge=0.0)
    expectedCollection: float = Field(..., ge=0.0)
    riskAdjustedLow: float = Field(..., ge=0.0)
    riskAdjustedHigh: float = Field(..., ge=0.0)
    projectedSalesInflow: float = Field(0.0, ge=0.0)
    supplierPayablesDue: float = Field(0.0, ge=0.0)
    invoiceCount: int = Field(..., ge=0)


class OpenInvoiceProjection(BaseModel):
    invoiceId: str
    invoiceNumber: str
    customerName: str
    status: str
    dueDate: str
    expectedCollectionDate: str
    expectedDelayDays: int
    balanceDue: float = Field(..., ge=0.0)
    expectedCollectionAmount: float = Field(..., ge=0.0)
    collectionProbability: float = Field(..., ge=0.0, le=1.0)
    riskScore: int = Field(..., ge=0, le=100)


class CashFlowForecastResponse(BaseModel):
    status: str = "active"
    generatedAt: str
    totalOpenReceivables: float = Field(..., ge=0.0)
    totalOpenPayables: float = Field(0.0, ge=0.0)
    totalExpected90d: float = Field(..., ge=0.0)
    projectedBaselineInflow90d: float = Field(0.0, ge=0.0)
    weightedAvgDelayDays: float
    buckets: List[CashFlowBucket] = Field(default_factory=list)
    projections: List[OpenInvoiceProjection] = Field(default_factory=list)
