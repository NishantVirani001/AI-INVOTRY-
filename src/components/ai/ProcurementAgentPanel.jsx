import { useState, useEffect, useCallback } from "react";
import {
  Bot,
  Sparkles,
  RefreshCw,
  CheckCircle2,
  XCircle,
  Receipt,
  CreditCard,
  PackageCheck,
  AlertTriangle,
  Truck,
} from "lucide-react";
import Card from "../common/Card";
import Badge from "../common/Badge";
import Button from "../common/Button";
import { useToast } from "../common/Toast";
import BillReceiptModal from "../billing/BillReceiptModal";
import aiService from "../../services/aiService";
import { formatCurrency } from "../../utils/formatters";

const STATUS_FILTERS = [
  { key: "pending_admin_approval", label: "Pending Approval" },
  { key: "approved_and_paid", label: "Approved & Paid" },
  { key: "rejected", label: "Rejected" },
  { key: "all", label: "All Requests" },
];

export default function ProcurementAgentPanel({ onUpdated, compact = false }) {
  const { toast } = useToast();
  const [data, setData] = useState({
    pendingCount: 0,
    approvedCount: 0,
    rejectedCount: 0,
    requests: [],
  });
  const [statusFilter, setStatusFilter] = useState("pending_admin_approval");
  const [loading, setLoading] = useState(true);
  const [scanning, setScanning] = useState(false);
  const [busyId, setBusyId] = useState(null);
  const [receiveImmediately, setReceiveImmediately] = useState(false);
  const [receiptTarget, setReceiptTarget] = useState(null);

  const loadRequests = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    try {
      const res = await aiService.getProcurementRequests("all");
      if (res) {
        setData({
          pendingCount: res.pendingCount || 0,
          approvedCount: res.approvedCount || 0,
          rejectedCount: res.rejectedCount || 0,
          requests: Array.isArray(res.requests) ? res.requests : [],
        });
      }
    } catch {
      // keep existing state cleanly
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadRequests();
    const handleSync = () => loadRequests(true);
    window.addEventListener("stockpilot-data-updated", handleSync);
    return () => window.removeEventListener("stockpilot-data-updated", handleSync);
  }, [loadRequests]);

  const notifySync = () => {
    try {
      window.dispatchEvent(new CustomEvent("stockpilot-data-updated"));
      if (window.BroadcastChannel) {
        const bc = new BroadcastChannel("stockpilot-sync");
        bc.postMessage({ type: "procurement-updated" });
        bc.close();
      }
    } catch {
      // ignore broadcast errors
    }
  };

  const handleRunScan = async () => {
    setScanning(true);
    try {
      const res = await aiService.runProcurementScan();
      toast({
        type: "success",
        title: "AI Procurement Scan Complete",
        message: res?.message || `Drafted ${res?.createdCount || 0} reorder request(s).`,
      });
      if ((res?.createdCount || 0) > 0) {
        setStatusFilter("pending_admin_approval");
      }
      await loadRequests(true);
      notifySync();
      if (onUpdated) onUpdated();
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to run procurement scan." });
    } finally {
      setScanning(false);
    }
  };

  const handleApproveAndPay = async (req) => {
    setBusyId(req.id);
    try {
      const res = await aiService.approveAndPayProcurement(req.id, {
        payment_method: "bank_transfer",
        receive_stock_immediately: receiveImmediately,
      });
      toast({
        type: "success",
        title: "Supplier Paid & PO Finalized",
        message: res?.message || `Paid ${formatCurrency(req.totalAmount)} to ${req.supplierName}.`,
      });
      await loadRequests(true);
      notifySync();
      if (onUpdated) onUpdated();
      if (res?.receipt || req.billId) {
        setReceiptTarget({
          invoiceId: req.billId || res?.receipt?.invoiceId,
          initialReceipt: res?.receipt || null,
        });
      }
    } catch (err) {
      toast({ type: "error", message: err.message || "Could not approve and pay supplier." });
    } finally {
      setBusyId(null);
    }
  };

  const handleReject = async (req) => {
    setBusyId(req.id);
    try {
      const res = await aiService.rejectProcurement(req.id, {
        reason: "Declined by Admin during payment review",
      });
      toast({
        type: "info",
        title: "Draft Rejected",
        message: res?.message || `Cancelled AI reorder draft for ${req.productName}.`,
      });
      await loadRequests(true);
      notifySync();
      if (onUpdated) onUpdated();
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to reject draft." });
    } finally {
      setBusyId(null);
    }
  };

  const visibleRequests = data.requests.filter((r) =>
    statusFilter === "all" ? true : r.status === statusFilter
  );

  return (
    <Card className="border-t-2 border-t-signal">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between border-b border-graphite-800/10 pb-4 dark:border-paper-100/10">
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-tag bg-signal/15 text-signal-dim dark:text-signal">
            <Bot size={20} />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-base font-bold text-graphite-900 dark:text-paper-100">
                AI Procurement Agent &bull; Payment Approvals
              </h3>
              <span
                className={`inline-flex items-center rounded-full px-2.5 py-0.5 font-mono text-[11px] font-bold ${data.pendingCount > 0
                  ? "bg-amber-500/20 text-amber-600 dark:text-amber-400"
                  : "bg-stock-in/15 text-stock-in"
                  }`}
              >
                {data.pendingCount} Pending Approval{data.pendingCount !== 1 ? "s" : ""}
              </span>
            </div>
            <p className="mt-0.5 text-xs text-graphite-500 dark:text-paper-300/75">
              Autonomous agent scans low &amp; out-of-stock SKUs via ML forecasting, drafts Purchase Orders &amp; Supplier Bills, and awaits Admin payment sign-off.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-center">
          <label className="flex items-center gap-1.5 text-[11px] text-graphite-600 dark:text-paper-300/80 cursor-pointer select-none mr-1">
            <input
              type="checkbox"
              checked={receiveImmediately}
              onChange={(e) => setReceiveImmediately(e.target.checked)}
              className="rounded border-graphite-400 text-signal focus:ring-signal"
            />
            <span>Restock immediately on pay</span>
          </label>
          <Button
            size="sm"
            variant="signal"
            icon={Sparkles}
            loading={scanning}
            onClick={handleRunScan}
          >
            Scan Stock &amp; Auto-Draft Reorders
          </Button>
          <button
            type="button"
            onClick={() => loadRequests()}
            className="rounded-tag border border-graphite-800/15 p-2 text-graphite-500 hover:bg-graphite-800/5 dark:border-paper-100/15 dark:text-paper-300 dark:hover:bg-paper-100/10"
            title="Refresh approvals"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          </button>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="mt-3 flex flex-wrap gap-2">
        {STATUS_FILTERS.map((f) => {
          const active = statusFilter === f.key;
          const cnt =
            f.key === "pending_admin_approval"
              ? data.pendingCount
              : f.key === "approved_and_paid"
                ? data.approvedCount
                : f.key === "rejected"
                  ? data.rejectedCount
                  : data.requests.length;
          return (
            <button
              key={f.key}
              type="button"
              onClick={() => setStatusFilter(f.key)}
              className={`flex items-center gap-1.5 rounded-tag px-3 py-1 text-xs font-semibold transition-colors ${active
                ? "bg-graphite-900 text-paper-100 dark:bg-signal dark:text-graphite-950"
                : "bg-graphite-800/5 text-graphite-600 hover:bg-graphite-800/10 dark:bg-paper-100/5 dark:text-paper-300 dark:hover:bg-paper-100/10"
                }`}
            >
              <span>{f.label}</span>
              <span className="rounded-full bg-graphite-800/15 px-1.5 font-mono text-[10px] dark:bg-paper-100/15">
                {cnt}
              </span>
            </button>
          );
        })}
      </div>

      {/* Queue List */}
      <div className="mt-4 space-y-3">
        {loading && data.requests.length === 0 ? (
          <div className="py-8 text-center text-xs text-graphite-500 dark:text-paper-300/70">
            Loading AI procurement approval queue...
          </div>
        ) : visibleRequests.length === 0 ? (
          <div className="rounded-card border border-dashed border-graphite-800/15 px-4 py-7 text-center dark:border-paper-100/15">
            <p className="text-sm font-semibold text-graphite-800 dark:text-paper-200">
              {statusFilter === "pending_admin_approval"
                ? "No pending AI reorder approvals"
                : "No procurement requests in this filter"}
            </p>
            <p className="mt-1 text-xs text-graphite-500 dark:text-paper-300/70">
              Click <strong>Scan Stock &amp; Auto-Draft Reorders</strong> to inspect inventory and draft supplier bills for any low or out-of-stock SKUs.
            </p>
          </div>
        ) : (
          (compact ? visibleRequests.slice(0, 5) : visibleRequests).map((req) => {
            const isOut = req.currentStock <= 0;
            const isPending = req.status === "pending_admin_approval";
            const isApproved = req.status === "approved_and_paid";
            const isBusy = busyId === req.id;
            return (
              <div
                key={req.id}
                className="rounded-card border border-graphite-800/15 bg-paper-50/70 p-4 transition-colors dark:border-paper-100/10 dark:bg-graphite-800/40"
              >
                <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                  <div className="space-y-2 flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-sm text-graphite-950 dark:text-paper-100">
                        {req.productName}
                      </span>
                      <span className="font-mono text-xs text-graphite-500 dark:text-paper-300/70">
                        {req.sku}
                      </span>
                      {isOut ? (
                        <Badge tone="out">OUT OF STOCK (0 left)</Badge>
                      ) : (
                        <Badge tone="low">LOW STOCK ({req.currentStock} / ROP {req.reorderPoint})</Badge>
                      )}
                      {isApproved && <Badge tone="in">Approved &amp; Paid</Badge>}
                      {req.status === "rejected" && <Badge tone="neutral">Rejected</Badge>}
                    </div>

                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-graphite-600 dark:text-paper-300/80">
                      <span className="inline-flex items-center gap-1">
                        <Truck size={13} className="text-signal" />
                        Supplier: <strong className="text-graphite-900 dark:text-paper-100">{req.supplierName}</strong>
                      </span>
                      <span className="font-mono">
                        Qty: <strong>{req.recommendedQty}</strong> &times; {formatCurrency(req.unitCost)}
                      </span>
                      <span className="font-mono text-graphite-500 dark:text-paper-300/70">
                        Tax: {formatCurrency(req.taxAmount)}
                      </span>
                      {req.poNumber && (
                        <span className="font-mono text-[11px] text-signal-dim dark:text-signal">
                          {req.poNumber}
                        </span>
                      )}
                      {req.billNumber && (
                        <span className="font-mono text-[11px] text-graphite-500 dark:text-paper-300/70">
                          Bill: {req.billNumber}
                        </span>
                      )}
                    </div>

                    <div className="flex items-start gap-2 rounded-tag border border-signal/25 bg-signal/5 px-3 py-2 text-xs text-graphite-700 dark:text-paper-200">
                      <AlertTriangle size={14} className="mt-0.5 shrink-0 text-signal" />
                      <span>
                        <strong className="text-graphite-900 dark:text-paper-100">AI Reasoning:</strong>{" "}
                        {req.aiReasoning}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-col items-start lg:items-end justify-between gap-2.5 shrink-0">
                    <div className="lg:text-right">
                      <div className="font-mono text-[10px] uppercase tracking-wider text-graphite-500 dark:text-paper-300/60">
                        Total Supplier Bill
                      </div>
                      <div className="font-mono text-lg font-bold text-graphite-950 dark:text-signal">
                        {formatCurrency(req.totalAmount)}
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {req.billId && (
                        <Button
                          size="sm"
                          variant="outline"
                          icon={Receipt}
                          onClick={() => setReceiptTarget({ invoiceId: req.billId })}
                        >
                          View Itemized Bill
                        </Button>
                      )}
                      {isPending && (
                        <>
                          <Button
                            size="sm"
                            variant="signal"
                            icon={CreditCard}
                            loading={isBusy}
                            onClick={() => handleApproveAndPay(req)}
                          >
                            Approve &amp; Pay Supplier
                          </Button>
                          <Button
                            size="sm"
                            variant="outline"
                            icon={XCircle}
                            disabled={isBusy}
                            onClick={() => handleReject(req)}
                          >
                            Reject
                          </Button>
                        </>
                      )}
                      {isApproved && req.approvedBy && (
                        <span className="inline-flex items-center gap-1 text-[11px] font-medium text-stock-in">
                          <CheckCircle2 size={13} /> Paid by {req.approvedBy}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </div>

      <BillReceiptModal
        open={!!receiptTarget}
        invoiceId={receiptTarget?.invoiceId}
        initialReceipt={receiptTarget?.initialReceipt}
        onClose={() => setReceiptTarget(null)}
      />
    </Card>
  );
}
