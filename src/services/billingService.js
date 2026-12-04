import apiClient from "./apiClient";

export const billingService = {
  getLedgerSummary: () => apiClient.get("/api/billing/ledger-summary", undefined, { bypassCache: true }),
  getTransactions: (params = {}) => {
    const cleanParams = Object.fromEntries(
      Object.entries(params).filter(([_, v]) => v !== undefined && v !== null && v !== "" && v !== "all")
    );
    return apiClient.get("/api/billing/transactions", cleanParams, { bypassCache: true });
  },
  getMyInvoices: (params = {}) => {
    const cleanParams = Object.fromEntries(
      Object.entries(params).filter(([_, v]) => v !== undefined && v !== null && v !== "" && v !== "all")
    );
    return apiClient.get("/api/billing/my-invoices", cleanParams, { bypassCache: true });
  },
  getInvoices: (params = {}) => {
    const cleanParams = Object.fromEntries(
      Object.entries(params).filter(([_, v]) => v !== undefined && v !== null && v !== "" && v !== "all")
    );
    return apiClient.get("/api/billing/invoices", cleanParams, { bypassCache: true });
  },
  getInvoice: (id) => apiClient.get(`/api/billing/invoices/${encodeURIComponent(id)}`),
  getReceipt: (id) => apiClient.get(`/api/billing/invoices/${encodeURIComponent(id)}/receipt`),
  shareEmail: (id, payload = {}) =>
    apiClient.post(`/api/billing/invoices/${encodeURIComponent(id)}/share-email`, payload),
  payPurchaseAndBill: (purchaseId, payload = {}) =>
    apiClient.post(`/api/billing/purchases/${encodeURIComponent(purchaseId)}/pay-and-bill`, payload),
  createFromOrder: (orderId, payload = {}) =>
    apiClient.post(`/api/billing/invoices/from-order/${encodeURIComponent(orderId)}`, payload),
  createFromPurchase: (purchaseId, payload = {}) =>
    apiClient.post(`/api/billing/bills/from-purchase/${encodeURIComponent(purchaseId)}`, payload),
  createInvoice: (payload) => apiClient.post("/api/billing/invoices", payload),
  recordPayment: (invoiceId, payload) =>
    apiClient.post(`/api/billing/invoices/${encodeURIComponent(invoiceId)}/payments`, payload),
  payInvoice: (invoiceId, payload = {}) =>
    apiClient.post(`/api/billing/invoices/${encodeURIComponent(invoiceId)}/pay`, payload),
  payOrder: (orderId, payload = {}) =>
    apiClient.post(`/api/orders/${encodeURIComponent(orderId)}/pay`, payload),
  checkOverdue: () => apiClient.post("/api/billing/invoices/check-overdue", {}),
  sendInvoice: (invoiceId) =>
    apiClient.put(`/api/billing/invoices/${encodeURIComponent(invoiceId)}/send`),
  cancelInvoice: (invoiceId) =>
    apiClient.put(`/api/billing/invoices/${encodeURIComponent(invoiceId)}/cancel`),
};

export default billingService;
