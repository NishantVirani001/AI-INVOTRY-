import { useEffect, useState } from "react";
import {
  Printer,
  Mail,
  Link2,
  Check,
  X,
  Warehouse,
  ShieldCheck,
  CreditCard,
  Loader2,
} from "lucide-react";
import Badge from "../common/Badge";
import Button from "../common/Button";
import { useToast } from "../common/Toast";
import billingService from "../../services/billingService";
import { formatCurrency, formatDate } from "../../utils/formatters";

export default function BillReceiptModal({
  open,
  onClose,
  invoiceId,
  initialReceipt = null,
  onRecordPayment = null,
}) {
  const { toast } = useToast();
  const [receipt, setReceipt] = useState(initialReceipt);
  const [loading, setLoading] = useState(false);
  const [emailInput, setEmailInput] = useState("");
  const [showEmailPrompt, setShowEmailPrompt] = useState(false);
  const [sendingEmail, setSendingEmail] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);

  useEffect(() => {
    if (!open) {
      setShowEmailPrompt(false);
      setCopiedLink(false);
      return;
    }
    if (initialReceipt && initialReceipt.company && initialReceipt.party) {
      setReceipt(initialReceipt);
      setEmailInput(initialReceipt.party?.email || "");
    } else {
      setReceipt(null);
    }

    const targetId = invoiceId || initialReceipt?.invoiceId || initialReceipt?.id;
    if (!targetId) return;

    let cancelled = false;
    setLoading(true);
    billingService
      .getReceipt(targetId)
      .then((res) => {
        if (!cancelled) {
          setReceipt(res);
          setEmailInput(res.party?.email || "");
        }
      })
      .catch((err) => {
        if (!cancelled) {
          toast({ type: "error", message: err.message || "Failed to load itemized receipt." });
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, invoiceId, initialReceipt]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e) => {
      if (e.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

  const handlePrint = () => {
    document.body.classList.add("printing-receipt");
    const cleanup = () => document.body.classList.remove("printing-receipt");
    window.addEventListener("afterprint", cleanup, { once: true });
    setTimeout(() => {
      window.print();
      // Fallback cleanup if browser doesn't fire afterprint reliably
      setTimeout(cleanup, 1500);
    }, 50);
  };

  const handleCopyLink = async () => {
    if (!receipt) return;
    const shareUrl = `${window.location.origin}/billing?invoice=${encodeURIComponent(receipt.invoiceNumber)}`;
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopiedLink(true);
      toast({ type: "success", message: `Shareable link copied: ${shareUrl}` });
      setTimeout(() => setCopiedLink(false), 2500);
    } catch {
      toast({ type: "info", message: `Shareable URL: ${shareUrl}` });
    }
  };

  const handleShareEmail = async (overrideEmail = null) => {
    if (!receipt) return;
    const toEmail = (overrideEmail ?? emailInput ?? receipt.party?.email ?? "").trim();
    if (!toEmail || !toEmail.includes("@")) {
      setShowEmailPrompt(true);
      toast({ type: "info", message: "Please enter a recipient email address to send the bill." });
      return;
    }

    setSendingEmail(true);
    try {
      const res = await billingService.shareEmail(receipt.invoiceId, { to_email: toEmail });
      toast({
        type: "success",
        message: res.message || `Itemized receipt emailed to ${toEmail}.`,
      });
      setShowEmailPrompt(false);
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to send bill email." });
    } finally {
      setSendingEmail(false);
    }
  };

  const isSupplier = receipt?.billType === "supplier_payable";
  const payStatus = receipt?.paymentStatus || "UNPAID";
  const isPaid = payStatus === "PAID" || (receipt && receipt.balanceDue <= 0.01);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/60 p-3 sm:p-6 backdrop-blur-sm">
      <div className="relative my-4 w-full max-w-3xl rounded-card bg-white text-graphite-900 shadow-2xl border border-graphite-800/15 overflow-hidden">
        {/* Top Action Bar (hidden when printing) */}
        <div className="print-hidden flex flex-wrap items-center justify-between gap-2 border-b border-graphite-800/10 bg-paper-200 px-5 py-3">
          <div className="flex items-center gap-2">
            <span className="font-mono text-xs font-bold uppercase tracking-wider text-graphite-700">
              {isSupplier ? "Purchase Bill & Receipt" : "Customer Sales Invoice"}
            </span>
            {receipt?.invoiceNumber && (
              <Badge tone={isSupplier ? "out" : "in"}>{receipt.invoiceNumber}</Badge>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onRecordPayment && receipt && !isPaid && receipt.status !== "cancelled" && (
              <Button
                size="sm"
                variant="signal"
                icon={CreditCard}
                onClick={() => onRecordPayment(receipt)}
              >
                Record Payment
              </Button>
            )}
            <Button size="sm" variant="primary" icon={Printer} onClick={handlePrint} disabled={!receipt}>
              Print / Save PDF
            </Button>
            <Button
              size="sm"
              variant="secondary"
              icon={Mail}
              loading={sendingEmail}
              onClick={() => {
                if (receipt?.party?.email && !showEmailPrompt) {
                  handleShareEmail(receipt.party.email);
                } else {
                  setShowEmailPrompt((v) => !v);
                }
              }}
              disabled={!receipt}
            >
              Share via Email
            </Button>
            <Button
              size="sm"
              variant="outline"
              icon={copiedLink ? Check : Link2}
              onClick={handleCopyLink}
              disabled={!receipt}
            >
              {copiedLink ? "Link Copied" : "Copy Shareable Link"}
            </Button>
            <button
              onClick={onClose}
              aria-label="Close receipt modal"
              className="rounded-tag p-1.5 text-graphite-500 hover:bg-graphite-800/10 hover:text-graphite-900"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Optional Email Recipient Bar */}
        {showEmailPrompt && receipt && (
          <div className="print-hidden flex flex-wrap items-center gap-2 border-b border-graphite-800/10 bg-signal/10 px-5 py-2.5 text-xs">
            <span className="font-semibold text-graphite-800">Send PDF-style HTML receipt to:</span>
            <input
              type="email"
              value={emailInput}
              onChange={(e) => setEmailInput(e.target.value)}
              placeholder="recipient@company.com"
              className="flex-1 min-w-[200px] rounded-tag border border-graphite-800/20 bg-white px-2.5 py-1.5 text-xs text-graphite-900 focus:outline-none focus:ring-2 focus:ring-signal"
            />
            <Button size="sm" variant="primary" loading={sendingEmail} onClick={() => handleShareEmail()}>
              Send Now
            </Button>
          </div>
        )}

        {/* Loading State */}
        {loading && !receipt ? (
          <div className="flex h-72 flex-col items-center justify-center gap-2 text-xs text-graphite-500">
            <Loader2 size={24} className="animate-spin text-signal-dim" />
            <span>Generating itemized A4 invoice &amp; receipt...</span>
          </div>
        ) : !receipt ? (
          <div className="p-8 text-center text-sm text-graphite-500">
            No bill details available.
          </div>
        ) : (
          /* Printable A4 Invoice / Receipt Body */
          <div id="printable-bill-receipt" className="relative bg-white p-6 sm:p-10 text-graphite-900">
            {/* Company Letterhead Header */}
            <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4 border-b-2 border-graphite-900 pb-6">
              <div className="flex items-start gap-3">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-tag bg-graphite-950 text-signal">
                  <Warehouse size={22} />
                </div>
                <div>
                  <h2 className="font-display text-xl font-bold tracking-tight text-graphite-950">
                    {receipt.company?.name || "StockPilot Inventory & Supply Chain"}
                  </h2>
                  <p className="text-xs text-graphite-500">{receipt.company?.tagline}</p>
                  <p className="mt-1 text-[11px] text-graphite-500">
                    {receipt.company?.address} • {receipt.company?.email}
                  </p>
                  <p className="font-mono text-[10px] text-graphite-400">
                    Tax ID: {receipt.company?.taxId}
                  </p>
                </div>
              </div>

              <div className="flex flex-col sm:items-end gap-1.5">
                <div className="flex items-center gap-2">
                  {isPaid ? (
                    <span className="inline-flex items-center gap-1 rounded border-2 border-emerald-600 bg-emerald-50 px-3 py-1 font-mono text-xs font-extrabold tracking-widest text-emerald-700">
                      <ShieldCheck size={14} /> PAID
                    </span>
                  ) : payStatus === "PARTIAL" ? (
                    <span className="inline-flex items-center rounded border-2 border-amber-500 bg-amber-50 px-3 py-1 font-mono text-xs font-extrabold tracking-widest text-amber-700">
                      PARTIAL
                    </span>
                  ) : (
                    <span className="inline-flex items-center rounded border-2 border-rose-500 bg-rose-50 px-3 py-1 font-mono text-xs font-extrabold tracking-widest text-rose-700">
                      {payStatus}
                    </span>
                  )}
                </div>
                <div className="font-mono text-xs text-right space-y-0.5 text-graphite-700">
                  <div>
                    <span className="text-graphite-400">Bill #:</span>{" "}
                    <strong className="text-graphite-950">{receipt.invoiceNumber}</strong>
                  </div>
                  <div>
                    <span className="text-graphite-400">Receipt #:</span>{" "}
                    <strong className="text-graphite-950">{receipt.receiptNumber}</strong>
                  </div>
                  <div>
                    <span className="text-graphite-400">Type:</span>{" "}
                    <strong>{isSupplier ? "Supplier Purchase Bill (Out)" : "Sales Invoice (In)"}</strong>
                  </div>
                </div>
              </div>
            </div>

            {/* Party Details & Dates Grid */}
            <div className="mt-6 grid grid-cols-1 sm:grid-cols-2 gap-4 rounded-tag border border-graphite-800/10 bg-paper-100 p-4 text-xs">
              <div className="space-y-1">
                <div className="font-mono text-[10px] uppercase tracking-wider text-graphite-500">
                  {isSupplier ? "Paid To Supplier" : "Billed To Customer"}
                </div>
                <div className="text-sm font-bold text-graphite-950">{receipt.party?.name}</div>
                {receipt.party?.email && <div className="text-graphite-600">{receipt.party.email}</div>}
                {receipt.party?.phone && <div className="text-graphite-600">{receipt.party.phone}</div>}
                {receipt.party?.referenceDoc && (
                  <div className="font-mono text-[11px] text-graphite-700 pt-1">
                    Linked {isSupplier ? "Purchase Order" : "Sales Order"}:{" "}
                    <strong>{receipt.party.referenceDoc}</strong>
                  </div>
                )}
              </div>

              <div className="space-y-1 sm:text-right font-mono text-[11px] text-graphite-700">
                <div>
                  <span className="text-graphite-500">Issue Date:</span>{" "}
                  <strong>{formatDate(receipt.issueDate)}</strong>
                </div>
                <div>
                  <span className="text-graphite-500">Due Date:</span>{" "}
                  <strong>{formatDate(receipt.dueDate)}</strong>
                </div>
                <div>
                  <span className="text-graphite-500">Payment Date:</span>{" "}
                  <strong>{receipt.paymentDate || "Pending settlement"}</strong>
                </div>
                {receipt.paymentMethod && (
                  <div>
                    <span className="text-graphite-500">Method:</span>{" "}
                    <strong className="uppercase">{receipt.paymentMethod.replace("_", " ")}</strong>
                  </div>
                )}
                {!isSupplier && receipt.aiRiskScore !== null && receipt.aiRiskScore !== undefined && (
                  <div className="pt-1">
                    <span className="inline-block rounded bg-graphite-900/10 px-2 py-0.5 text-[10px] font-semibold text-graphite-800">
                      AI Payment Risk: {receipt.riskLabel} ({receipt.aiRiskScore}/100)
                    </span>
                  </div>
                )}
              </div>
            </div>

            {/* Itemized Product Line Table */}
            <div className="mt-6 overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b-2 border-graphite-900 bg-paper-200 text-[10px] font-mono uppercase tracking-wider text-graphite-600">
                    <th className="py-2.5 px-3">#</th>
                    <th className="py-2.5 px-3">Item Name</th>
                    <th className="py-2.5 px-3">SKU</th>
                    <th className="py-2.5 px-3 text-right">Qty</th>
                    <th className="py-2.5 px-3 text-right">Unit Price</th>
                    <th className="py-2.5 px-3 text-right">Tax %</th>
                    <th className="py-2.5 px-3 text-right">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-graphite-800/10">
                  {(receipt.items || []).map((it, idx) => (
                    <tr key={it.id || idx} className="hover:bg-paper-100/60">
                      <td className="py-3 px-3 font-mono text-graphite-400">{idx + 1}</td>
                      <td className="py-3 px-3 font-medium text-graphite-950">
                        {it.productName || it.description}
                      </td>
                      <td className="py-3 px-3 font-mono text-graphite-600">{it.sku || "—"}</td>
                      <td className="py-3 px-3 text-right font-mono">{it.quantity}</td>
                      <td className="py-3 px-3 text-right font-mono">{formatCurrency(it.unitPrice)}</td>
                      <td className="py-3 px-3 text-right font-mono text-graphite-500">
                        {(it.taxRate ?? receipt.taxRate ?? 0).toFixed(1)}%
                      </td>
                      <td className="py-3 px-3 text-right font-mono font-semibold text-graphite-950">
                        {formatCurrency(it.lineTotal)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Totals Breakdown + Payment History */}
            <div className="mt-6 grid grid-cols-1 sm:grid-cols-12 gap-6 border-t border-graphite-800/15 pt-5">
              <div className="sm:col-span-7 space-y-3 text-xs">
                {receipt.notes && (
                  <div>
                    <div className="font-mono text-[10px] uppercase tracking-wider text-graphite-500">Notes</div>
                    <p className="mt-1 text-graphite-700">{receipt.notes}</p>
                  </div>
                )}

                {receipt.payments?.length > 0 && (
                  <div>
                    <div className="font-mono text-[10px] uppercase tracking-wider text-graphite-500 mb-1.5">
                      Recorded Payment Settlements ({receipt.payments.length})
                    </div>
                    <ul className="space-y-1">
                      {receipt.payments.map((p) => (
                        <li
                          key={p.id}
                          className="flex items-center justify-between rounded border border-graphite-800/10 bg-paper-100 px-2.5 py-1.5 font-mono text-[11px]"
                        >
                          <span>
                            <strong>{formatCurrency(p.amount)}</strong> via {p.paymentMethod} ({p.referenceNumber || "—"})
                          </span>
                          <span className="text-graphite-500">{p.paymentDate}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>

              <div className="sm:col-span-5 space-y-2 rounded-tag border border-graphite-800/10 bg-paper-100 p-4 text-xs">
                <div className="flex justify-between text-graphite-600">
                  <span>Subtotal</span>
                  <span className="font-mono">{formatCurrency(receipt.subtotal)}</span>
                </div>
                <div className="flex justify-between text-graphite-600">
                  <span>Tax ({Number(receipt.taxRate || 0).toFixed(1)}%)</span>
                  <span className="font-mono">{formatCurrency(receipt.taxAmount)}</span>
                </div>
                {receipt.discountAmount > 0 && (
                  <div className="flex justify-between text-emerald-700">
                    <span>Discount</span>
                    <span className="font-mono">-{formatCurrency(receipt.discountAmount)}</span>
                  </div>
                )}
                <div className="flex justify-between border-t-2 border-graphite-900 pt-2 text-sm font-bold text-graphite-950">
                  <span>Grand Total</span>
                  <span className="font-mono">{formatCurrency(receipt.totalAmount)}</span>
                </div>
                <div className="flex justify-between text-emerald-700 font-semibold">
                  <span>Amount Paid</span>
                  <span className="font-mono">{formatCurrency(receipt.amountPaid)}</span>
                </div>
                <div className="flex justify-between border-t border-graphite-800/15 pt-1.5 font-bold text-graphite-950">
                  <span>Balance Due</span>
                  <span className={`font-mono ${receipt.balanceDue > 0 ? "text-rose-600" : "text-emerald-700"}`}>
                    {formatCurrency(receipt.balanceDue)}
                  </span>
                </div>
              </div>
            </div>

            <div className="mt-8 border-t border-dashed border-graphite-800/20 pt-4 text-center text-[10px] font-mono text-graphite-400">
              System-generated electronic invoice &amp; receipt • {receipt.invoiceNumber} • {receipt.receiptNumber}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
