import { useMemo, useState, useEffect } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Plus, CheckCircle, CreditCard, Receipt } from "lucide-react";
import PageHeader from "../components/common/PageHeader";
import Card from "../components/common/Card";
import Toolbar from "../components/common/Toolbar";
import Table, { Td, Tr } from "../components/common/Table";
import Badge from "../components/common/Badge";
import Button from "../components/common/Button";
import Modal from "../components/common/Modal";
import { Input, Select } from "../components/common/Input";
import { Loader, EmptyState } from "../components/common/Loader";
import { useToast } from "../components/common/Toast";
import purchaseService from "../services/purchaseService";
import billingService from "../services/billingService";
import supplierService from "../services/supplierService";
import productService from "../services/productService";
import BillReceiptModal from "../components/billing/BillReceiptModal";
import { formatCurrency, formatDate } from "../utils/formatters";

const emptyForm = { supplier: "", product: "", quantity: 1 };

export default function Purchases() {
  const location = useLocation();
  const navigate = useNavigate();
  const { toast } = useToast();

  const [purchases, setPurchases] = useState([]);
  const [billByPo, setBillByPo] = useState({});
  const [suppliers, setSuppliers] = useState([]);
  const [products, setProducts] = useState([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [payingPoId, setPayingPoId] = useState(null);
  const [receiptTarget, setReceiptTarget] = useState(null);

  const [search, setSearch] = useState("");
  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState(emptyForm);
  const [error, setError] = useState("");

  const loadData = async () => {
    try {
      setLoading(true);
      const [posRes, supsRes, prodsRes, billsRes] = await Promise.allSettled([
        purchaseService.getAll(),
        supplierService.getAll(),
        productService.getAll(),
        billingService.getInvoices({ bill_type: "supplier_payable" }),
      ]);

      const posList =
        posRes.status === "fulfilled" && Array.isArray(posRes.value)
          ? posRes.value.map((p, idx) => ({
              ...p,
              id: p.id || `po_${idx + 1}`,
              po: p.po || p.id || `PO-${100 + idx + 1}`,
              supplier: p.supplier || "Direct Vendor",
              items: p.items ?? p.quantity ?? 1,
              total: p.total ?? p.totalCost ?? 0,
              status: p.status || "Pending",
              date: p.date || new Date().toISOString().slice(0, 10),
            }))
          : [];
      const supsList =
        supsRes.status === "fulfilled" && Array.isArray(supsRes.value)
          ? supsRes.value
          : [];
      const prodsList =
        prodsRes.status === "fulfilled" && Array.isArray(prodsRes.value)
          ? prodsRes.value
          : [];

      const billsMap = {};
      if (billsRes.status === "fulfilled" && Array.isArray(billsRes.value)) {
        for (const b of billsRes.value) {
          if (b.status !== "cancelled") {
            if (b.purchaseId) billsMap[b.purchaseId] = b;
            if (b.purchasePo) billsMap[b.purchasePo] = b;
          }
        }
      }

      setPurchases(posList);
      setBillByPo(billsMap);
      setSuppliers(supsList);
      setProducts(prodsList);

      if (location.state?.newPurchaseSku) {
        setForm({
          supplier: location.state.supplier || supsList[0]?.name || "",
          product: location.state.newPurchaseSku,
          quantity: 1,
        });
        setModalOpen(true);
        navigate(location.pathname, { replace: true });
      } else if (supsList.length > 0 && prodsList.length > 0) {
        setForm((prev) => ({
          ...prev,
          supplier: prev.supplier || supsList[0]?.name || "",
          product: prev.product || prodsList[0]?.sku || "",
        }));
      }
    } catch {
      setPurchases([]);
      setSuppliers([]);
      setProducts([]);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    const handleUpdate = () => loadData();
    window.addEventListener("stockpilot-data-updated", handleUpdate);
    return () => window.removeEventListener("stockpilot-data-updated", handleUpdate);
  }, []);

  const filtered = useMemo(() => {
    const sTerm = (search || "").toLowerCase().trim();
    return purchases.filter((p) => {
      if (!p) return false;
      const poNum = (p.po || p.id || "").toLowerCase();
      const supName = (p.supplier || "").toLowerCase();
      return poNum.includes(sTerm) || supName.includes(sTerm);
    });
  }, [purchases, search]);

  const save = async (e) => {
    e.preventDefault();
    const qty = Number(form.quantity);

    if (!qty || qty <= 0) {
      setError("Enter a quantity greater than 0.");
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      const created = await purchaseService.create({
        supplier: form.supplier || suppliers[0]?.name,
        product: form.product || products[0]?.sku,
        quantity: qty,
      });

      setPurchases((prev) => [created, ...prev]);
      toast({
        type: "success",
        message: `Purchase order ${created.po} issued to ${created.supplier} with supplier bill generated.`,
      });

      setModalOpen(false);
      setForm({ ...emptyForm, supplier: suppliers[0]?.name || "", product: products[0]?.sku || "" });
      loadData();
    } catch (err) {
      setError(err.message || "Failed to create purchase order.");
      toast({ type: "error", message: err.message || "Failed to create PO." });
    } finally {
      setSubmitting(false);
    }
  };

  const receivePO = async (po) => {
    try {
      await purchaseService.receive(po.id);
      setPurchases((prev) =>
        prev.map((item) => (item.id === po.id ? { ...item, status: "Received" } : item))
      );
      toast({
        type: "success",
        message: `${po.po} marked as Received — inventory stock updated!`,
      });
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to receive order." });
    }
  };

  const payAndGenerateReceipt = async (po) => {
    setPayingPoId(po.id);
    try {
      const receipt = await billingService.payPurchaseAndBill(po.id, {
        payment_method: "bank_transfer",
      });
      toast({
        type: "success",
        message: `Payment completed for ${po.po} — Receipt ${receipt.receiptNumber} generated!`,
      });
      await loadData();
      setReceiptTarget({ invoiceId: receipt.invoiceId, initialReceipt: receipt });
    } catch (err) {
      toast({ type: "error", message: err.message || "Failed to generate purchase bill receipt." });
    } finally {
      setPayingPoId(null);
    }
  };

  return (
    <div>
      <PageHeader
        eyebrow="Transactions"
        title="Purchases"
        subtitle="Receiving a purchase automatically increases product stock and lets you settle & print itemized vendor receipts"
        action={<Button icon={Plus} onClick={() => setModalOpen(true)}>New Purchase</Button>}
      />

      <Card>
        <Toolbar searchValue={search} onSearchChange={setSearch} placeholder="Search PO or supplier..." />

        {loading ? (
          <div className="flex h-64 items-center justify-center">
            <Loader label="Loading purchase orders..." />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState title="No purchases found" subtitle="Try a different search term or issue a new PO." />
        ) : (
          <Table
            columns={[
              { key: "po", label: "PO Number" },
              { key: "supplier", label: "Supplier" },
              { key: "items", label: "Items" },
              { key: "total", label: "Total" },
              { key: "status", label: "Status" },
              { key: "payment", label: "Bill & Payment" },
              { key: "date", label: "Date" },
              { key: "actions", label: "" },
            ]}
          >
            {filtered.map((p) => {
              const linkedBill = billByPo[p.id] || billByPo[p.po];
              const isBillPaid = linkedBill && linkedBill.status === "paid";
              return (
                <Tr key={p.id || p.po}>
                  <Td className="font-mono text-xs">{p.po}</Td>
                  <Td className="font-medium text-graphite-900 dark:text-paper-100">{p.supplier}</Td>
                  <Td>{p.items}</Td>
                  <Td className="font-mono">{formatCurrency(p.total)}</Td>
                  <Td><Badge tone={p.status === "Received" ? "in" : "low"}>{p.status}</Badge></Td>
                  <Td>
                    {isBillPaid ? (
                      <div className="flex items-center gap-1.5">
                        <Badge tone="in">PAID</Badge>
                        {linkedBill.receiptNumber && (
                          <span className="font-mono text-[10px] text-graphite-500">
                            {linkedBill.receiptNumber}
                          </span>
                        )}
                      </div>
                    ) : linkedBill ? (
                      <Badge tone={linkedBill.status === "overdue" ? "out" : "low"}>
                        {linkedBill.status.toUpperCase()} ({formatCurrency(linkedBill.balanceDue)} due)
                      </Badge>
                    ) : (
                      <Badge tone="neutral">Unbilled</Badge>
                    )}
                  </Td>
                  <Td className="text-graphite-500 dark:text-paper-300/60">{formatDate(p.date)}</Td>
                  <Td>
                    <div className="flex flex-wrap items-center gap-1.5">
                      {p.status === "Pending" && (
                        <button
                          onClick={() => receivePO(p)}
                          className="flex items-center gap-1 rounded bg-signal/15 px-2 py-1 text-xs font-semibold text-signal-dim transition-colors hover:bg-signal/25 dark:text-signal"
                        >
                          <CheckCircle size={13} /> Receive
                        </button>
                      )}
                      {isBillPaid ? (
                        <button
                          onClick={() => setReceiptTarget({ invoiceId: linkedBill.id })}
                          className="flex items-center gap-1 rounded border border-graphite-800/15 bg-graphite-800/5 px-2.5 py-1 text-xs font-semibold text-graphite-800 transition-colors hover:bg-graphite-800/10 dark:border-paper-100/15 dark:bg-paper-100/10 dark:text-paper-100"
                        >
                          <Receipt size={13} /> View Receipt
                        </button>
                      ) : (
                        <button
                          onClick={() => payAndGenerateReceipt(p)}
                          disabled={payingPoId === p.id}
                          className="flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1 text-xs font-semibold text-white transition-colors hover:bg-emerald-700 disabled:opacity-60"
                        >
                          <CreditCard size={13} /> {payingPoId === p.id ? "Paying..." : "Pay & Generate Bill"}
                        </button>
                      )}
                    </div>
                  </Td>
                </Tr>
              );
            })}
          </Table>
        )}
      </Card>

      <BillReceiptModal
        open={!!receiptTarget}
        invoiceId={receiptTarget?.invoiceId}
        initialReceipt={receiptTarget?.initialReceipt || null}
        onClose={() => setReceiptTarget(null)}
      />

      <Modal
        open={modalOpen}
        onClose={() => { setModalOpen(false); setError(""); }}
        title="New Purchase Order"
        subtitle="Generates PO and queues vendor restock."
      >
        <form onSubmit={save} className="space-y-4">
          <Select
            label="Supplier"
            options={suppliers.map((s) => ({ value: s.name, label: s.name }))}
            value={form.supplier}
            onChange={(e) => setForm({ ...form, supplier: e.target.value })}
          />
          <Select
            label="Product"
            options={products.map((p) => ({ value: p.sku, label: `${p.name} (${p.sku})` }))}
            value={form.product}
            onChange={(e) => setForm({ ...form, product: e.target.value })}
          />
          <Input
            label="Quantity"
            type="number"
            min="1"
            required
            value={form.quantity}
            error={error}
            onChange={(e) => setForm({ ...form, quantity: e.target.value })}
          />

          <div className="mt-6 flex justify-end gap-2">
            <Button variant="outline" type="button" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Issuing..." : "Issue Purchase Order"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
