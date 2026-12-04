import { useState, useEffect, useMemo, useRef } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import {
  Receipt,
  Plus,
  UploadCloud,
  CreditCard,
  AlertTriangle,
  CheckCircle2,
  Clock,
  FileText,
  Sparkles,
  RefreshCw,
  Eye,
  Send,
  IndianRupee,
  ShieldAlert,
  ArrowDownLeft,
  ArrowUpRight,
  Wallet,
} from "lucide-react";
import PageHeader from "../components/common/PageHeader";
import Card, { CardHeader } from "../components/common/Card";
import Toolbar from "../components/common/Toolbar";
import Table, { Td, Tr } from "../components/common/Table";
import Badge from "../components/common/Badge";
import Button from "../components/common/Button";
import Modal from "../components/common/Modal";
import { Input, Select } from "../components/common/Input";
import { Loader, EmptyState } from "../components/common/Loader";
import { useToast } from "../components/common/Toast";
import { useAuth } from "../context/AuthContext";
import billingService from "../services/billingService";
import BillReceiptModal from "../components/billing/BillReceiptModal";
import ProcurementAgentPanel from "../components/ai/ProcurementAgentPanel";
import aiService from "../services/aiService";
import orderService from "../services/orderService";
import purchaseService from "../services/purchaseService";
import customerService from "../services/customerService";
import supplierService from "../services/supplierService";
import productService from "../services/productService";
import { formatCurrency, formatDate } from "../utils/formatters";

const DIRECTION_TABS = [
  { key: "all", label: "All Transactions" },
  { key: "customer_receivable", label: "Customer Invoices (Money In)" },
  { key: "supplier_payable", label: "Supplier Bills (Money Out)" },
];

const STATUS_TABS = [
  { key: "all", label: "All Statuses" },
  { key: "draft", label: "Draft" },
  { key: "pending_approval", label: "Pending Approval" },
  { key: "awaiting_delivery", label: "Awaiting Delivery" },
  { key: "unpaid", label: "Unpaid" },
  { key: "sent", label: "Sent" },
  { key: "partial", label: "Partial" },
  { key: "paid", label: "Paid" },
  { key: "overdue", label: "Overdue" },
];

const STATUS_BADGE_MAP = {
  draft: { tone: "neutral", label: "Draft" },
  pending_approval: { tone: "low", label: "Pending Approval" },
  awaiting_delivery: { tone: "neutral", label: "Awaiting Delivery" },
  unpaid: { tone: "low", label: "Unpaid" },
  sent: { tone: "info", label: "Sent" },
  partial: { tone: "low", label: "Partial" },
  paid: { tone: "in", label: "Paid" },
  overdue: { tone: "out", label: "Overdue" },
  cancelled: { tone: "neutral", label: "Cancelled" },
};

function getRiskBadgeProps(inv) {
  const label = inv.riskLabel || (inv.aiRiskScore >= 70 ? "High" : inv.aiRiskScore >= 35 ? "Medium" : "Low");
  if (label === "High") return { tone: "out", label: `High (${inv.aiRiskScore}%)` };
  if (label === "Medium") return { tone: "low", label: `Medium (${inv.aiRiskScore}%)` };
  return { tone: "in", label: `Low (${inv.aiRiskScore}%)` };
}

export default function Billing() {
  const { user } = useAuth();
  const isCustomer = user?.role === "Customer";
  const { toast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const [invoices, setInvoices] = useState([]);
  const [ledgerSummary, setLedgerSummary] = useState(null);
  const [transactions, setTransactions] = useState([]);
  const [cashflow, setCashflow] = useState(null);
  const [anomaliesData, setAnomaliesData] = useState(null);
  const [orders, setOrders] = useState([]);
  const [purchases, setPurchases] = useState([]);
  const [customers, setCustomers] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [products, setProducts] = useState([]);

  const [loading, setLoading] = useState(true);
  const [directionTab, setDirectionTab] = useState("all");
  const [activeTab, setActiveTab] = useState("all");
  const [search, setSearch] = useState("");

  // Payment Modal
  const [payModalInv, setPayModalInv] = useState(null);
  const [payAmount, setPayAmount] = useState("");
  const [payMethod, setPayMethod] = useState("bank_transfer");
  const [payRef, setPayRef] = useState("");
  const [payNotes, setPayNotes] = useState("");
  const [paying, setPaying] = useState(false);

  // Printable & Shareable Receipt Modal
  const [receiptTarget, setReceiptTarget] = useState(null); // { invoiceId, initialReceipt? }

  useEffect(() => {
    const sharedInv = searchParams.get("invoice");
    if (sharedInv) {
      setReceiptTarget({ invoiceId: sharedInv });
    }
  }, [searchParams]);

  // Create Invoice / Supplier Bill Modal
  const [createOpen, setCreateOpen] = useState(false);
  const [createMode, setCreateMode] = useState("order"); // "order" | "purchase" | "standalone_customer" | "standalone_supplier"
  const [selectedOrderId, setSelectedOrderId] = useState("");
  const [selectedPurchaseId, setSelectedPurchaseId] = useState("");
  const [standaloneCustomer, setStandaloneCustomer] = useState("");
  const [standaloneSupplier, setStandaloneSupplier] = useState("");
  const [standaloneSku, setStandaloneSku] = useState("");
  const [standaloneQty, setStandaloneQty] = useState(1);
  const [taxRate, setTaxRate] = useState(18);
  const [discountAmt, setDiscountAmt] = useState(0);
  const [dueDays, setDueDays] = useState(15);
  const [creating, setCreating] = useState(false);

  // OCR Upload Modal
  const [ocrOpen, setOcrOpen] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [ocrLoading, setOcrLoading] = useState(false);
  const [ocrResult, setOcrResult] = useState(null);
  const [ocrError, setOcrError] = useState("");
  const fileInputRef = useRef(null);

  const loadAll = async () => {
    if (isCustomer) return;
    try {
      setLoading(true);
      const [invRes, sumRes, txRes, cfRes, anomRes, ordRes, purRes, custRes, supRes, prodRes] = await Promise.allSettled([
        billingService.getInvoices(),
        billingService.getLedgerSummary(),
        billingService.getTransactions({ limit: 50 }),
        aiService.getBillingCashflowForecast(),
        aiService.getBillingAnomalies(),
        orderService.getAll(),
        purchaseService.getAll(),
        customerService.getAll(),
        supplierService.getAll(),
        productService.getAll(),
      ]);

      if (invRes.status === "fulfilled" && Array.isArray(invRes.value)) {
        setInvoices(invRes.value);
      }
      if (sumRes.status === "fulfilled" && sumRes.value) {
        setLedgerSummary(sumRes.value);
      }
      if (txRes.status === "fulfilled" && Array.isArray(txRes.value)) {
        setTransactions(txRes.value);
      }
      if (cfRes.status === "fulfilled" && cfRes.value) {
        setCashflow(cfRes.value);
      }
      if (anomRes.status === "fulfilled" && anomRes.value) {
        setAnomaliesData(anomRes.value);
      }
      if (ordRes.status === "fulfilled" && Array.isArray(ordRes.value)) {
        setOrders(ordRes.value);
        if (ordRes.value.length > 0 && !selectedOrderId) {
          setSelectedOrderId(ordRes.value[0].id);
        }
      }
      if (purRes.status === "fulfilled" && Array.isArray(purRes.value)) {
        setPurchases(purRes.value);
        if (purRes.value.length > 0 && !selectedPurchaseId) {
          setSelectedPurchaseId(purRes.value[0].id);
        }
      }
      if (custRes.status === "fulfilled" && Array.isArray(custRes.value)) {
        setCustomers(custRes.value);
        if (custRes.value.length > 0 && !standaloneCustomer) {
          setStandaloneCustomer(custRes.value[0].name);
        }
      }
      if (supRes.status === "fulfilled" && Array.isArray(supRes.value)) {
        setSuppliers(supRes.value);
        if (supRes.value.length > 0 && !standaloneSupplier) {
          setStandaloneSupplier(supRes.value[0].name);
        }
      }
      if (prodRes.status === "fulfilled" && Array.isArray(prodRes.value)) {
        setProducts(prodRes.value);
        if (prodRes.value.length > 0 && !standaloneSku) {
          setStandaloneSku(prodRes.value[0].sku);
        }
      }
    } catch {
      // Keep UI clean
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isCustomer) return;
    loadAll();
    const handleUpdate = () => loadAll();
    window.addEventListener("stockpilot-data-updated", handleUpdate);
    return () => window.removeEventListener("stockpilot-data-updated", handleUpdate);
  }, [isCustomer]);

  const directionCounts = useMemo(() => {
    return {
      all: invoices.length,
      customer_receivable: invoices.filter((i) => (i.billType || "customer_receivable") === "customer_receivable").length,
      supplier_payable: invoices.filter((i) => i.billType === "supplier_payable").length,
    };
  }, [invoices]);

  const directionScoped = useMemo(() => {
    if (directionTab === "all") return invoices;
    return invoices.filter((i) => (i.billType || "customer_receivable") === directionTab);
  }, [invoices, directionTab]);

  const tabCounts = useMemo(() => {
    return {
      all: directionScoped.length,
      draft: directionScoped.filter((i) => i.status === "draft").length,
      pending_approval: directionScoped.filter((i) => i.status === "pending_approval").length,
      awaiting_delivery: directionScoped.filter((i) => i.status === "awaiting_delivery").length,
      unpaid: directionScoped.filter((i) => i.status === "unpaid").length,
      sent: directionScoped.filter((i) => i.status === "sent").length,
      partial: directionScoped.filter((i) => i.status === "partial").length,
      paid: directionScoped.filter((i) => i.status === "paid").length,
      overdue: directionScoped.filter((i) => i.status === "overdue").length,
    };
  }, [directionScoped]);

  const filtered = useMemo(() => {
    const q = (search || "").toLowerCase().trim();
    return directionScoped
      .filter((inv) => activeTab === "all" || inv.status === activeTab)
      .filter(
        (inv) =>
          (inv.invoiceNumber || "").toLowerCase().includes(q) ||
          (inv.partyName || inv.customerName || "").toLowerCase().includes(q) ||
          (inv.orderInvoice || "").toLowerCase().includes(q) ||
          (inv.purchasePo || "").toLowerCase().includes(q)
      );
  }, [directionScoped, activeTab, search]);

  const filteredTransactions = useMemo(() => {
    const q = (search || "").toLowerCase().trim();
    return transactions
      .filter((tx) => {
        if (directionTab === "customer_receivable") return tx.direction === "inflow";
        if (directionTab === "supplier_payable") return tx.direction === "outflow";
        return true;
      })
      .filter(
        (tx) =>
          !q ||
          (tx.invoiceNumber || "").toLowerCase().includes(q) ||
          (tx.partyName || "").toLowerCase().includes(q) ||
          (tx.referenceDoc || "").toLowerCase().includes(q) ||
          (tx.referenceNumber || "").toLowerCase().includes(q)
      );
  }, [transactions, directionTab, search]);

  if (isCustomer) {
    return <Navigate to="/customer/orders" replace />;
  }

  const openPaymentModal = (inv) => {
    setPayModalInv(inv);
    setPayAmount(String(inv.balanceDue || 0));
    setPayMethod("bank_transfer");
    setPayRef("");
    setPayNotes("");
  };

  const handleRecordPayment = async (e) => {
    e.preventDefault();
    if (!payModalInv) return;
    const amt = parseFloat(payAmount);
    if (!amt || amt <= 0) {
      toast({ type: "error", message: "Enter a payment amount greater than 0." });
      return;
    }

    setPaying(true);
    try {
      const res = await billingService.recordPayment(payModalInv.id, {
        amount: amt,
        payment_method: payMethod,
        reference_number: payRef || undefined,
        notes: payNotes || undefined,
      });
      toast({ type: "success", message: res.message || "Payment recorded successfully." });
      const paidInvId = res.invoice?.id || payModalInv.id;
      setPayModalInv(null);
      await loadAll();
      // Auto-open itemized Bill & Receipt modal after completing payment
      setReceiptTarget({ invoiceId: paidInvId });
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to record payment." });
    } finally {
      setPaying(false);
    }
  };

  const handleCreateInvoice = async (e) => {
    e.preventDefault();
    setCreating(true);
    try {
      if (createMode === "order") {
        if (!selectedOrderId) throw new Error("Please select a sales order.");
        const created = await billingService.createFromOrder(selectedOrderId, {
          tax_rate: Number(taxRate) || 0,
          discount_amount: Number(discountAmt) || 0,
          due_days: Number(dueDays) || 15,
          status: "sent",
        });
        toast({ type: "success", message: `Customer invoice ${created.invoiceNumber} generated from order.` });
      } else if (createMode === "purchase") {
        if (!selectedPurchaseId) throw new Error("Please select a purchase order.");
        const created = await billingService.createFromPurchase(selectedPurchaseId, {
          tax_rate: Number(taxRate) || 0,
          discount_amount: Number(discountAmt) || 0,
          due_days: Number(dueDays) || 15,
          status: "sent",
        });
        toast({ type: "success", message: `Supplier bill ${created.invoiceNumber} generated from purchase order.` });
      } else if (createMode === "standalone_supplier") {
        if (!standaloneSupplier || !standaloneSku) throw new Error("Supplier and product are required.");
        const created = await billingService.createInvoice({
          bill_type: "supplier_payable",
          supplier_name: standaloneSupplier,
          tax_rate: Number(taxRate) || 0,
          discount_amount: Number(discountAmt) || 0,
          due_days: Number(dueDays) || 15,
          status: "sent",
          items: [{ sku: standaloneSku, quantity: Number(standaloneQty) || 1 }],
        });
        toast({ type: "success", message: `Supplier bill ${created.invoiceNumber} created.` });
      } else {
        if (!standaloneCustomer || !standaloneSku) throw new Error("Customer and product are required.");
        const created = await billingService.createInvoice({
          bill_type: "customer_receivable",
          customer_name: standaloneCustomer,
          tax_rate: Number(taxRate) || 0,
          discount_amount: Number(discountAmt) || 0,
          due_days: Number(dueDays) || 15,
          status: "sent",
          items: [{ sku: standaloneSku, quantity: Number(standaloneQty) || 1 }],
        });
        toast({ type: "success", message: `Customer invoice ${created.invoiceNumber} created.` });
      }
      setCreateOpen(false);
      await loadAll();
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to create invoice." });
    } finally {
      setCreating(false);
    }
  };

  const handleCheckOverdue = async () => {
    try {
      const res = await billingService.checkOverdue();
      toast({
        type: res.newlyMarkedCount > 0 ? "warning" : "info",
        message: `Overdue check complete: ${res.newlyMarkedCount} newly marked, ${res.totalOverdueCount} total overdue.`,
      });
      await loadAll();
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to run overdue sweep." });
    }
  };

  const handleSendDraft = async (inv) => {
    try {
      const updated = await billingService.sendInvoice(inv.id);
      toast({ type: "success", message: `${updated.invoiceNumber} marked as ${updated.status}.` });
      await loadAll();
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to send invoice." });
    }
  };

  const processOcrFile = async (file) => {
    if (!file) return;
    setOcrError("");
    setOcrLoading(true);
    setOcrResult(null);
    try {
      const res = await aiService.parseInvoiceUpload(file);
      setOcrResult(res);
      toast({ type: "success", message: `Parsed ${file.name} (${Math.round(res.extractionConfidence * 100)}% confidence)` });
    } catch (err) {
      setOcrError(err.message || "Failed to extract invoice data.");
      toast({ type: "error", message: err.message || "OCR extraction failed." });
    } finally {
      setOcrLoading(false);
    }
  };

  const anomalies = anomaliesData?.anomalies || [];

  const totalReceived = ledgerSummary?.totalReceivedFromCustomers ?? 0;
  const pendingReceivables = ledgerSummary?.pendingCustomerReceivables ?? cashflow?.totalOpenReceivables ?? 0;
  const totalSpent = ledgerSummary?.totalSpentOnSuppliers ?? 0;
  const pendingPayables = ledgerSummary?.pendingSupplierPayables ?? 0;
  const netCashFlow = ledgerSummary?.netCashFlow ?? (totalReceived - totalSpent);

  const hasOpenAR = (cashflow?.totalOpenReceivables ?? 0) > 0.01;
  const cashflowChartData = (cashflow?.buckets || []).map((b) => ({
    horizon: b.label,
    contractedDue: b.contractedDue,
    expectedCollection: b.expectedCollection,
    riskLow: b.riskAdjustedLow,
    projectedSalesInflow: b.projectedSalesInflow ?? 0,
    supplierPayablesDue: b.supplierPayablesDue ?? 0,
    invoiceCount: b.invoiceCount,
  }));
  const hasAnyChartValues = cashflowChartData.some(
    (d) =>
      d.contractedDue > 0 ||
      d.expectedCollection > 0 ||
      d.projectedSalesInflow > 0 ||
      d.supplierPayablesDue > 0
  );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Finance, Receivables & Payables"
        title="Billing & Cashflow Ledger"
        subtitle="Track Money Received from Customers and Money Spent on Suppliers in one unified cash ledger with AI risk scoring & OCR"
        action={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="outline" icon={RefreshCw} onClick={handleCheckOverdue}>
              Check Overdue
            </Button>
            <Button
              variant="secondary"
              icon={UploadCloud}
              onClick={() => {
                setOcrResult(null);
                setOcrError("");
                setOcrOpen(true);
              }}
            >
              Upload Supplier Invoice (AI OCR)
            </Button>
            <Button
              icon={Plus}
              onClick={() => {
                setTaxRate(18);
                setCreateMode("order");
                setCreateOpen(true);
              }}
            >
              New Invoice / Bill
            </Button>
          </div>
        }
      />

      {/* Top 3 Unified Cashflow KPI Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card className="relative overflow-hidden border-l-4 border-l-stock-in">
          <div className="flex items-start justify-between">
            <div>
              <span className="manifest-label text-xs text-graphite-500 dark:text-paper-300/70">
                Received from Customers (Money In)
              </span>
              {loading ? (
                <div className="mt-2.5 h-8 w-28 animate-pulse rounded bg-graphite-200/60 dark:bg-paper-100/10" />
              ) : (
                <p className="mt-2 font-mono text-2xl font-bold text-stock-in">
                  +{formatCurrency(totalReceived)}
                </p>
              )}
            </div>
            <div className="rounded-tag bg-stock-in/15 p-2 text-stock-in">
              <ArrowDownLeft size={18} />
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-graphite-800/10 pt-2.5 text-xs dark:border-paper-100/10">
            <span className="text-graphite-600 dark:text-paper-300/80">
              Pending Receivables: <strong className="font-mono text-graphite-900 dark:text-paper-100">{formatCurrency(pendingReceivables)}</strong>
              {ledgerSummary ? ` (${ledgerSummary.pendingCustomerCount} open)` : ""}
            </span>
            {(ledgerSummary?.overdueCustomerReceivables ?? 0) > 0 && (
              <Badge tone="out">Overdue {formatCurrency(ledgerSummary.overdueCustomerReceivables)}</Badge>
            )}
          </div>
        </Card>

        <Card className="relative overflow-hidden border-l-4 border-l-stock-out">
          <div className="flex items-start justify-between">
            <div>
              <span className="manifest-label text-xs text-graphite-500 dark:text-paper-300/70">
                Spent on Collecting Products (Money Out)
              </span>
              {loading ? (
                <div className="mt-2.5 h-8 w-28 animate-pulse rounded bg-graphite-200/60 dark:bg-paper-100/10" />
              ) : (
                <p className="mt-2 font-mono text-2xl font-bold text-stock-out">
                  -{formatCurrency(totalSpent)}
                </p>
              )}
            </div>
            <div className="rounded-tag bg-stock-out/15 p-2 text-stock-out">
              <ArrowUpRight size={18} />
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-graphite-800/10 pt-2.5 text-xs dark:border-paper-100/10">
            <span className="text-graphite-600 dark:text-paper-300/80">
              Pending Payables: <strong className="font-mono text-graphite-900 dark:text-paper-100">{formatCurrency(pendingPayables)}</strong>
              {ledgerSummary ? ` (${ledgerSummary.pendingSupplierCount} open)` : ""}
            </span>
            {(ledgerSummary?.overdueSupplierPayables ?? 0) > 0 && (
              <Badge tone="low">Overdue {formatCurrency(ledgerSummary.overdueSupplierPayables)}</Badge>
            )}
          </div>
        </Card>

        <Card className="relative overflow-hidden border-l-4 border-l-signal">
          <div className="flex items-start justify-between">
            <div>
              <span className="manifest-label text-xs text-graphite-500 dark:text-paper-300/70">
                Net Cash Balance
              </span>
              {loading ? (
                <div className="mt-2.5 h-8 w-28 animate-pulse rounded bg-graphite-200/60 dark:bg-paper-100/10" />
              ) : (
                <p className={`mt-2 font-mono text-2xl font-bold ${netCashFlow >= 0 ? "text-stock-in" : "text-stock-out"}`}>
                  {netCashFlow < 0 ? "-" : "+"}{formatCurrency(Math.abs(netCashFlow))}
                </p>
              )}
            </div>
            <div className="rounded-tag bg-signal/20 p-2 text-signal-dim dark:text-signal">
              <Wallet size={18} />
            </div>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-graphite-800/10 pt-2.5 text-xs dark:border-paper-100/10">
            <span className="text-graphite-600 dark:text-paper-300/80">
              30d AR Inflow: <strong className="font-mono text-graphite-900 dark:text-paper-100">{formatCurrency(cashflow?.buckets?.[0]?.expectedCollection ?? 0)}</strong>
            </span>
            <span className="font-mono text-[11px] text-graphite-500 dark:text-paper-300/70">
              {ledgerSummary?.totalTransactionsCount ?? transactions.length} settled txns
            </span>
          </div>
        </Card>
      </div>

      {/* Billing Anomaly Banner */}
      {anomalies.length > 0 && (
        <div className="rounded-card border border-stock-out/30 bg-stock-out/10 p-4">
          <div className="flex items-center gap-2 text-sm font-bold text-graphite-900 dark:text-paper-100">
            <ShieldAlert size={17} className="text-stock-out" />
            <span>{anomalies.length} Billing Anomaly Alert{anomalies.length > 1 ? "s" : ""} Detected</span>
          </div>
          <ul className="mt-2 space-y-1 text-xs text-graphite-700 dark:text-paper-300">
            {anomalies.slice(0, 3).map((a) => (
              <li key={a.id} className="flex items-center gap-2">
                <Badge tone={a.severity === "high" ? "out" : "low"}>{a.type.replace("_", " ")}</Badge>
                <span>{a.message}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* 30/60/90-Day Projected Cash-Flow Chart */}
      <Card>
        <CardHeader
          title="30 / 60 / 90-Day Projected Cash-Flow Forecast"
          subtitle={
            cashflow
              ? hasOpenAR
                ? `Open AR ${formatCurrency(cashflow.totalOpenReceivables)} • 90-day expected collections ${formatCurrency(cashflow.totalExpected90d)} • Open Supplier Payables ${formatCurrency(cashflow.totalOpenPayables ?? pendingPayables)}`
                : `All open customer AR settled • Showing Projected Sales Run-Rate (${formatCurrency(cashflow.projectedBaselineInflow90d ?? 0)} / 90d) vs. Open Supplier Payables (${formatCurrency(cashflow.totalOpenPayables ?? pendingPayables)})`
              : "Loading cash-flow projections..."
          }
          action={
            <Badge tone="signal">
              <Sparkles size={11} className="mr-1 inline" />{" "}
              {hasOpenAR ? "AR Delay Adjusted" : "Run-Rate & Payables"}
            </Badge>
          }
        />
        <div className="h-64 w-full">
          {loading && cashflowChartData.length === 0 ? (
            <div className="h-full w-full animate-pulse rounded-[8px] bg-slate-200/60 dark:bg-slate-800" />
          ) : cashflowChartData.length === 0 || !hasAnyChartValues ? (
            <EmptyState
              title="No cash-flow activity yet"
              subtitle="Create customer orders or supplier bills to project 30/60/90-day inflows and outflows."
            />
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={cashflowChartData} margin={{ left: 0, right: 15, top: 10 }}>
                <CartesianGrid
                  strokeDasharray="3 3"
                  stroke="currentColor"
                  className="text-slate-200 dark:text-slate-800"
                  vertical={false}
                />
                <XAxis
                  dataKey="horizon"
                  tick={{ fontSize: 12 }}
                  stroke="currentColor"
                  className="text-[#4B5B76] dark:text-slate-400"
                  tickLine={false}
                  axisLine={false}
                />
                <YAxis
                  tick={{ fontSize: 11 }}
                  stroke="currentColor"
                  className="text-[#4B5B76] dark:text-slate-400"
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  formatter={(v, name) => [formatCurrency(v), name]}
                  contentStyle={{
                    background: "#0F2244",
                    border: "none",
                    borderRadius: 10,
                    fontSize: 12,
                    color: "#F8FAFC",
                  }}
                />
                {hasOpenAR ? (
                  <>
                    <Bar dataKey="contractedDue" fill="#1D6FF2" radius={[6, 6, 0, 0]} maxBarSize={42} name="Contracted Open AR" />
                    <Bar dataKey="expectedCollection" fill="#22C55E" radius={[6, 6, 0, 0]} maxBarSize={42} name="Expected AR Cash Inflow" />
                    <Bar dataKey="riskLow" fill="#8B5CF6" radius={[6, 6, 0, 0]} maxBarSize={42} name="Conservative (Risk-Adjusted)" />
                    <Bar dataKey="supplierPayablesDue" fill="#EF4444" radius={[6, 6, 0, 0]} maxBarSize={42} name="Supplier Payables Due" />
                  </>
                ) : (
                  <>
                    <Bar dataKey="projectedSalesInflow" fill="#1D6FF2" radius={[6, 6, 0, 0]} maxBarSize={52} name="Projected Sales Inflow (Run-Rate)" />
                    <Bar dataKey="supplierPayablesDue" fill="#EF4444" radius={[6, 6, 0, 0]} maxBarSize={52} name="Scheduled Supplier Payables" />
                  </>
                )}
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>
        {hasAnyChartValues && (
          <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-[#4B5B76] dark:text-slate-400">
            {hasOpenAR ? (
              <>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#1D6FF2]" /> Contracted Open AR</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#22C55E]" /> Expected AR Cash Inflow</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#8B5CF6]" /> Conservative AR</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#EF4444]" /> Supplier Payables Due</span>
              </>
            ) : (
              <>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#1D6FF2]" /> Projected Sales Inflow (Run-Rate)</span>
                <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-[#EF4444]" /> Scheduled Supplier Payables</span>
              </>
            )}
          </div>
        )}
      </Card>

      {/* AI Procurement Agent Payment Approvals Queue */}
      <ProcurementAgentPanel onUpdated={() => loadAll()} />

      {/* Primary Money In / Money Out Ledger Tabs */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex flex-wrap gap-2">
          {DIRECTION_TABS.map((dt) => {
            const count = directionCounts[dt.key] ?? 0;
            const active = directionTab === dt.key;
            return (
              <button
                key={dt.key}
                onClick={() => setDirectionTab(dt.key)}
                className={`flex items-center gap-2 rounded-[8px] px-3.5 py-2 text-sm font-semibold transition-all ${
                  active
                    ? "bg-[#1D6FF2] text-white shadow-sm shadow-blue-500/20"
                    : "border border-slate-200 bg-white text-[#4B5B76] hover:border-blue-200 hover:text-[#0B1F4B] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                }`}
              >
                {dt.key === "customer_receivable" && <ArrowDownLeft size={14} className={active ? "" : "text-stock-in"} />}
                {dt.key === "supplier_payable" && <ArrowUpRight size={14} className={active ? "" : "text-stock-out"} />}
                <span>{dt.label}</span>
                <span className="rounded-full bg-graphite-800/15 px-1.5 font-mono text-[11px] dark:bg-paper-100/15">
                  {count}
                </span>
              </button>
            );
          })}
        </div>

        <Button
          size="sm"
          variant="outline"
          icon={Plus}
          onClick={() => {
            setTaxRate(0);
            setCreateMode("purchase");
            setCreateOpen(true);
          }}
        >
          Bill from Purchase Order
        </Button>
      </div>

      {/* Secondary Status Filter Tabs */}
      <div className="flex flex-wrap gap-2">
        {STATUS_TABS.map((t) => {
          const count = tabCounts[t.key] ?? 0;
          const active = activeTab === t.key;
          return (
            <button
              key={t.key}
              onClick={() => setActiveTab(t.key)}
              className={`flex items-center gap-1.5 rounded-tag px-2.5 py-1 text-xs font-medium transition-colors ${active
                ? "bg-graphite-800 text-paper-100 dark:bg-paper-100 dark:text-graphite-950 font-semibold"
                : "bg-graphite-800/5 text-graphite-600 dark:bg-paper-100/5 dark:text-paper-300 hover:bg-graphite-800/10"
                }`}
            >
              <span>{t.label}</span>
              <span className="rounded-full bg-graphite-800/15 px-1.5 font-mono text-[10px] dark:bg-paper-100/15">
                {count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Invoices & Supplier Bills Table */}
      <Card>
        <Toolbar
          searchValue={search}
          onSearchChange={setSearch}
          placeholder="Search by invoice/bill #, customer, supplier, order, or PO..."
        />

        {loading ? (
          <div className="flex h-56 items-center justify-center">
            <Loader label="Loading billing ledger..." />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No invoices or supplier bills found"
            subtitle="Create a new invoice, generate a supplier bill from a PO, or adjust your filter."
          />
        ) : (
          <Table
            columns={[
              { key: "invoice", label: "Bill / Invoice #" },
              { key: "type", label: "Direction" },
              { key: "customer", label: "Customer / Supplier" },
              { key: "dates", label: "Issue / Due" },
              { key: "amounts", label: "Total / Balance" },
              { key: "status", label: "Status" },
              { key: "risk", label: "AI Risk / Urgency" },
              { key: "actions", label: "Actions" },
            ]}
          >
            {filtered.map((inv) => {
              const isSupplier = inv.billType === "supplier_payable";
              const stMeta = STATUS_BADGE_MAP[inv.status] || STATUS_BADGE_MAP.sent;
              const riskMeta = getRiskBadgeProps(inv);
              const canPay = inv.status !== "paid" && inv.status !== "cancelled" && inv.balanceDue > 0;
              return (
                <Tr key={inv.id}>
                  <Td>
                    <button
                      onClick={() => setReceiptTarget({ invoiceId: inv.id })}
                      className="font-mono text-xs font-bold text-signal-dim hover:underline dark:text-signal flex items-center gap-1"
                    >
                      {inv.invoiceNumber}
                      <Receipt size={12} className="opacity-70" />
                    </button>
                    {inv.orderInvoice && (
                      <span className="block font-mono text-[10px] text-graphite-400">
                        Order: {inv.orderInvoice}
                      </span>
                    )}
                    {inv.purchasePo && (
                      <span className="block font-mono text-[10px] text-graphite-400">
                        PO: {inv.purchasePo}
                      </span>
                    )}
                  </Td>
                  <Td>
                    <Badge tone={isSupplier ? "out" : "in"}>
                      {isSupplier ? "Money Out (Supplier)" : "Money In (Customer)"}
                    </Badge>
                  </Td>
                  <Td className="font-medium text-graphite-900 dark:text-paper-100">
                    {inv.partyName || inv.customerName}
                  </Td>
                  <Td className="font-mono text-xs text-graphite-500 dark:text-paper-300/70">
                    <div>Issued: {formatDate(inv.issueDate)}</div>
                    <div className={inv.isOverdue ? "font-bold text-stock-out" : ""}>
                      Due: {formatDate(inv.dueDate)}
                      {inv.daysOverdue > 0 ? ` (${inv.daysOverdue}d late)` : ""}
                    </div>
                  </Td>
                  <Td>
                    <div className={`font-mono text-sm font-semibold ${isSupplier ? "text-stock-out" : "text-stock-in"}`}>
                      {isSupplier ? "-" : "+"}{formatCurrency(inv.totalAmount)}
                    </div>
                    <div className="font-mono text-[11px] text-graphite-500 dark:text-paper-300/60">
                      Paid: {formatCurrency(inv.amountPaid)} • Due: <strong className={inv.balanceDue > 0 ? "text-stock-low" : "text-stock-in"}>{formatCurrency(inv.balanceDue)}</strong>
                    </div>
                  </Td>
                  <Td>
                    <Badge tone={stMeta.tone}>{stMeta.label}</Badge>
                  </Td>
                  <Td>
                    <div title={inv.suggestedPaymentTerms}>
                      <Badge tone={riskMeta.tone}>{riskMeta.label}</Badge>
                      <span className="mt-1 block max-w-[180px] truncate text-[10px] text-graphite-400">
                        {inv.suggestedPaymentTerms}
                      </span>
                    </div>
                  </Td>
                  <Td>
                    <div className="flex items-center gap-1.5">
                      {inv.status === "draft" && (
                        <Button size="sm" variant="outline" icon={Send} onClick={() => handleSendDraft(inv)}>
                          Send
                        </Button>
                      )}
                      {canPay && (
                        <Button size="sm" variant="signal" icon={CreditCard} onClick={() => openPaymentModal(inv)}>
                          Record Payment
                        </Button>
                      )}
                      <button
                        onClick={() => setReceiptTarget({ invoiceId: inv.id })}
                        className="rounded p-1.5 text-graphite-400 hover:bg-graphite-800/5 hover:text-graphite-800 dark:hover:bg-paper-100/10 dark:hover:text-paper-100"
                        title="View printable receipt"
                      >
                        <Receipt size={15} />
                      </button>
                    </div>
                  </Td>
                </Tr>
              );
            })}
          </Table>
        )}
      </Card>

      {/* Chronological Combined Cash Transaction Ledger */}
      <Card>
        <CardHeader
          title="Chronological Cash Transactions Ledger"
          subtitle="Every incoming customer payment (Money In) and outgoing supplier disbursement (Money Out)"
          action={
            <Badge tone="neutral">{filteredTransactions.length} payment(s)</Badge>
          }
        />
        {filteredTransactions.length === 0 ? (
          <EmptyState
            title="No recorded payments yet"
            subtitle="Click Record Payment on any open Customer Invoice or Supplier Bill to log cash movement."
          />
        ) : (
          <Table
            columns={[
              { key: "date", label: "Date" },
              { key: "dir", label: "Cash Flow" },
              { key: "bill", label: "Bill / Invoice #" },
              { key: "party", label: "Customer / Supplier" },
              { key: "method", label: "Method & Ref" },
              { key: "amount", label: "Amount" },
            ]}
          >
            {filteredTransactions.map((tx) => {
              const isOut = tx.direction === "outflow";
              return (
                <Tr key={tx.paymentId}>
                  <Td className="font-mono text-xs text-graphite-500 dark:text-paper-300/70">
                    {tx.paymentDate || "—"}
                  </Td>
                  <Td>
                    <Badge tone={isOut ? "out" : "in"}>
                      {isOut ? "Money Out" : "Money In"}
                    </Badge>
                  </Td>
                  <Td>
                    <button
                      onClick={() => setReceiptTarget({ invoiceId: tx.invoiceId })}
                      className="font-mono text-xs font-semibold text-signal-dim hover:underline dark:text-signal"
                    >
                      {tx.invoiceNumber}
                    </button>
                    {tx.referenceDoc && (
                      <span className="block font-mono text-[10px] text-graphite-400">
                        Ref: {tx.referenceDoc}
                      </span>
                    )}
                  </Td>
                  <Td className="font-medium text-graphite-900 dark:text-paper-100">
                    {tx.partyName}
                  </Td>
                  <Td className="text-xs text-graphite-600 dark:text-paper-300">
                    <span className="capitalize">{(tx.paymentMethod || "").replace("_", " ")}</span>
                    {tx.referenceNumber && (
                      <span className="block font-mono text-[10px] text-graphite-400">{tx.referenceNumber}</span>
                    )}
                  </Td>
                  <Td>
                    <span className={`font-mono text-sm font-bold ${isOut ? "text-stock-out" : "text-stock-in"}`}>
                      {isOut ? "-" : "+"}{formatCurrency(tx.amount)}
                    </span>
                  </Td>
                </Tr>
              );
            })}
          </Table>
        )}
      </Card>

      {/* Modal: Record Payment */}
      <Modal
        open={!!payModalInv}
        onClose={() => setPayModalInv(null)}
        title={`${payModalInv?.billType === "supplier_payable" ? "Pay Supplier Bill" : "Record Customer Payment"} — ${payModalInv?.invoiceNumber || ""}`}
      >
        {payModalInv && (
          <form onSubmit={handleRecordPayment} className="space-y-4">
            <div className="rounded-tag bg-graphite-800/5 p-3 text-xs dark:bg-paper-100/5 flex flex-wrap items-center justify-between gap-2">
              <span>
                {payModalInv.billType === "supplier_payable" ? "Supplier" : "Customer"}:{" "}
                <strong>{payModalInv.partyName || payModalInv.customerName}</strong>
              </span>
              <Badge tone={payModalInv.billType === "supplier_payable" ? "out" : "in"}>
                {payModalInv.billType === "supplier_payable" ? "Money Out" : "Money In"}
              </Badge>
              <span className="font-mono">Balance Due: <strong>{formatCurrency(payModalInv.balanceDue)}</strong></span>
            </div>
            <Input
              label="Payment Amount (₹)"
              type="number"
              step="0.01"
              min="0.01"
              max={payModalInv.balanceDue}
              required
              value={payAmount}
              onChange={(e) => setPayAmount(e.target.value)}
            />
            <Select
              label="Payment Method"
              value={payMethod}
              onChange={(e) => setPayMethod(e.target.value)}
              options={[
                { value: "bank_transfer", label: "Bank Transfer / Wire" },
                { value: "upi", label: "UPI" },
                { value: "card", label: "Corporate Card" },
                { value: "pay_on_delivery", label: "Pay on Delivery" },
                { value: "cash_on_delivery", label: "Cash on Delivery (COD)" },
                { value: "check", label: "Check" },
                { value: "cash", label: "Cash" },
              ]}
            />
            <Input
              label="Reference Number (Optional)"
              value={payRef}
              onChange={(e) => setPayRef(e.target.value)}
              placeholder="e.g. WIRE-2026-9910"
            />
            <Input
              label="Notes (Optional)"
              value={payNotes}
              onChange={(e) => setPayNotes(e.target.value)}
              placeholder={payModalInv.billType === "supplier_payable" ? "Vendor payout confirmation" : "Customer settlement note"}
            />
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" type="button" onClick={() => setPayModalInv(null)}>
                Cancel
              </Button>
              <Button type="submit" loading={paying}>
                {payModalInv.billType === "supplier_payable" ? "Confirm Supplier Payment" : "Confirm Incoming Payment"}
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Modal: Upload Supplier Invoice (AI OCR & PO Reconciliation) */}
      <Modal
        open={ocrOpen}
        onClose={() => setOcrOpen(false)}
        title="Upload Supplier Invoice (AI OCR)"
        size="lg"
      >
        <div className="space-y-4">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              const f = e.dataTransfer?.files?.[0];
              if (f) processOcrFile(f);
            }}
            onClick={() => fileInputRef.current?.click()}
            className={`cursor-pointer rounded-card border-2 border-dashed p-6 text-center transition-colors ${dragActive
              ? "border-signal bg-signal/10"
              : "border-graphite-800/20 hover:border-signal/60 dark:border-paper-100/20"
              }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.txt"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) processOcrFile(f);
              }}
            />
            <UploadCloud size={32} className="mx-auto mb-2 text-signal" />
            <p className="text-sm font-semibold text-graphite-900 dark:text-paper-100">
              {ocrLoading ? "Extracting invoice fields & reconciling..." : "Drop PDF, Image, or TXT Invoice Here (or Click to Browse)"}
            </p>
            <p className="mt-1 text-xs text-graphite-500 dark:text-paper-300/60">
              Extracts vendor, invoice #, line items, taxes, and flags price/quantity mismatches against Purchase Orders &amp; Orders.
            </p>
          </div>

          {ocrError && (
            <div className="rounded-tag border border-stock-out/30 bg-stock-out/10 p-3 text-xs text-stock-out">
              {ocrError}
            </div>
          )}

          {ocrResult && (
            <div className="space-y-4">
              {/* Header Extraction Summary */}
              <div className="rounded-tag border border-graphite-800/10 bg-graphite-800/[0.03] p-3.5 text-xs dark:border-paper-100/10 dark:bg-paper-100/[0.03]">
                <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                  <span className="font-mono font-bold text-graphite-900 dark:text-paper-100">
                    {ocrResult.filename} • {ocrResult.extractionMethod}
                  </span>
                  <div className="flex items-center gap-2">
                    <Badge tone="signal">Confidence {Math.round(ocrResult.extractionConfidence * 100)}%</Badge>
                    <Badge
                      tone={
                        ocrResult.reconciliationStatus === "matched"
                          ? "in"
                          : ocrResult.reconciliationStatus === "discrepancy_found"
                            ? "out"
                            : "low"
                      }
                    >
                      {ocrResult.reconciliationStatus.replace("_", " ")}
                    </Badge>
                  </div>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 border-t border-graphite-800/10 dark:border-paper-100/10">
                  <div>
                    <span className="manifest-label block text-[10px]">Party</span>
                    <span className="font-semibold">{ocrResult.vendorOrCustomerName}</span>
                  </div>
                  <div>
                    <span className="manifest-label block text-[10px]">Invoice #</span>
                    <span className="font-mono">{ocrResult.invoiceNumber || "—"}</span>
                  </div>
                  <div>
                    <span className="manifest-label block text-[10px]">Matched Ref</span>
                    <span className="font-mono">{ocrResult.matchedReference || "None"}</span>
                  </div>
                  <div>
                    <span className="manifest-label block text-[10px]">Total (Tax)</span>
                    <span className="font-mono font-bold">
                      {formatCurrency(ocrResult.totalAmount)} ({formatCurrency(ocrResult.taxAmount)})
                    </span>
                  </div>
                </div>
              </div>

              {/* Warnings */}
              {ocrResult.warnings?.length > 0 && (
                <div className="rounded-tag border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-700 dark:text-amber-300">
                  {ocrResult.warnings.join(" ")}
                </div>
              )}

              {/* Discrepancies */}
              {ocrResult.discrepancies?.length > 0 ? (
                <div className="rounded-tag border border-stock-out/30 bg-stock-out/10 p-3 space-y-1.5">
                  <p className="text-xs font-bold text-stock-out flex items-center gap-1.5">
                    <AlertTriangle size={14} /> Price / Quantity Discrepancies Detected ({ocrResult.discrepancies.length})
                  </p>
                  {ocrResult.discrepancies.map((d, idx) => (
                    <div key={idx} className="text-xs text-graphite-800 dark:text-paper-200 flex items-center justify-between gap-2">
                      <span>
                        <strong className="font-mono">{d.issueType}:</strong> {d.message}
                      </span>
                      <span className="font-mono font-bold text-stock-out shrink-0">
                        Δ {d.variance > 0 ? `+${d.variance}` : d.variance}
                      </span>
                    </div>
                  ))}
                </div>
              ) : ocrResult.matchedReference ? (
                <div className="rounded-tag border border-stock-in/30 bg-stock-in/10 p-3 text-xs text-stock-in flex items-center gap-1.5">
                  <CheckCircle2 size={14} /> All extracted line items match {ocrResult.matchedReference} with zero discrepancies.
                </div>
              ) : null}

              {/* Extracted Line Items */}
              {ocrResult.lineItems?.length > 0 && (
                <div>
                  <p className="manifest-label mb-1.5 text-xs">Extracted Line Items ({ocrResult.lineItems.length})</p>
                  <Table
                    columns={[
                      { key: "sku", label: "SKU" },
                      { key: "desc", label: "Description" },
                      { key: "qty", label: "Qty" },
                      { key: "unit", label: "Unit Price" },
                      { key: "tot", label: "Line Total" },
                    ]}
                  >
                    {ocrResult.lineItems.map((it, idx) => (
                      <Tr key={idx}>
                        <Td className="font-mono text-xs">{it.sku || "—"}</Td>
                        <Td className="text-xs">{it.description}</Td>
                        <Td className="font-mono text-xs">{it.quantity}</Td>
                        <Td className="font-mono text-xs">{formatCurrency(it.unitPrice)}</Td>
                        <Td className="font-mono text-xs font-semibold">{formatCurrency(it.lineTotal)}</Td>
                      </Tr>
                    ))}
                  </Table>
                </div>
              )}
            </div>
          )}
        </div>
      </Modal>

      {/* Modal: Create Invoice / Supplier Bill */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="Create Customer Invoice or Supplier Bill"
      >
        <form onSubmit={handleCreateInvoice} className="space-y-4">
          <div className="grid grid-cols-2 gap-2">
            {[
              { key: "order", label: "From Sales Order (In)" },
              { key: "purchase", label: "From Purchase Order (Out)" },
              { key: "standalone_customer", label: "Standalone Customer (In)" },
              { key: "standalone_supplier", label: "Standalone Supplier (Out)" },
            ].map((m) => (
              <button
                key={m.key}
                type="button"
                onClick={() => {
                  setCreateMode(m.key);
                  setTaxRate(m.key === "order" || m.key === "standalone_customer" ? 18 : 0);
                }}
                className={`rounded-tag border p-2 text-xs font-semibold ${createMode === m.key
                  ? "border-signal bg-signal/15 text-graphite-900 dark:text-paper-100"
                  : "border-graphite-800/15 text-graphite-500 dark:border-paper-100/15"
                  }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {createMode === "order" ? (
            <Select
              label="Sales Order"
              value={selectedOrderId}
              onChange={(e) => setSelectedOrderId(e.target.value)}
              options={orders.map((o) => ({
                value: o.id,
                label: `${o.invoice} — ${o.customer} (${formatCurrency(o.total)})`,
              }))}
            />
          ) : createMode === "purchase" ? (
            <Select
              label="Purchase Order"
              value={selectedPurchaseId}
              onChange={(e) => setSelectedPurchaseId(e.target.value)}
              options={purchases.map((p) => ({
                value: p.id,
                label: `${p.po} — ${p.supplier} (${formatCurrency(p.total)})`,
              }))}
            />
          ) : createMode === "standalone_supplier" ? (
            <>
              <Select
                label="Supplier"
                value={standaloneSupplier}
                onChange={(e) => setStandaloneSupplier(e.target.value)}
                options={suppliers.map((s) => ({ value: s.name, label: s.name }))}
              />
              <div className="grid grid-cols-3 gap-2">
                <div className="col-span-2">
                  <Select
                    label="Product (at Cost)"
                    value={standaloneSku}
                    onChange={(e) => setStandaloneSku(e.target.value)}
                    options={products.map((p) => ({
                      value: p.sku,
                      label: `${p.name} (Cost ${formatCurrency(p.cost)})`,
                    }))}
                  />
                </div>
                <Input
                  label="Qty"
                  type="number"
                  min="1"
                  value={standaloneQty}
                  onChange={(e) => setStandaloneQty(e.target.value)}
                />
              </div>
            </>
          ) : (
            <>
              <Select
                label="Customer"
                value={standaloneCustomer}
                onChange={(e) => setStandaloneCustomer(e.target.value)}
                options={customers.map((c) => ({ value: c.name, label: c.name }))}
              />
              <div className="grid grid-cols-3 gap-2">
                <div className="col-span-2">
                  <Select
                    label="Product"
                    value={standaloneSku}
                    onChange={(e) => setStandaloneSku(e.target.value)}
                    options={products.map((p) => ({
                      value: p.sku,
                      label: `${p.name} (${formatCurrency(p.price)})`,
                    }))}
                  />
                </div>
                <Input
                  label="Qty"
                  type="number"
                  min="1"
                  value={standaloneQty}
                  onChange={(e) => setStandaloneQty(e.target.value)}
                />
              </div>
            </>
          )}

          <div className="grid grid-cols-3 gap-2">
            <Input label="Tax %" type="number" step="0.1" min="0" value={taxRate} onChange={(e) => setTaxRate(e.target.value)} />
            <Input label="Discount (₹)" type="number" step="0.01" min="0" value={discountAmt} onChange={(e) => setDiscountAmt(e.target.value)} />
            <Input label="Net Days" type="number" min="0" value={dueDays} onChange={(e) => setDueDays(e.target.value)} />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" type="button" onClick={() => setCreateOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={creating}>
              {createMode === "purchase" || createMode === "standalone_supplier" ? "Create Supplier Bill" : "Create Invoice"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Printable & Shareable Itemized Bill / Receipt Modal */}
      <BillReceiptModal
        open={!!receiptTarget}
        invoiceId={receiptTarget?.invoiceId}
        initialReceipt={receiptTarget?.initialReceipt || null}
        onClose={() => {
          setReceiptTarget(null);
          if (searchParams.get("invoice")) {
            searchParams.delete("invoice");
            setSearchParams(searchParams, { replace: true });
          }
        }}
        onRecordPayment={(rcp) => {
          setReceiptTarget(null);
          openPaymentModal({
            id: rcp.invoiceId,
            invoiceNumber: rcp.invoiceNumber,
            billType: rcp.billType,
            partyName: rcp.party?.name,
            customerName: rcp.party?.name,
            balanceDue: rcp.balanceDue,
          });
        }}
      />
    </div>
  );
}

function TrendingUpIconFallback(props) {
  return <FileText {...props} />;
}
