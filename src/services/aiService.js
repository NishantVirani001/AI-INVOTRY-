import apiClient, { getBackendUrl } from "./apiClient";

export const aiService = {
  getInsights: () => apiClient.get("/api/ai/insights"),
  getInsightsSummary: () => apiClient.get("/api/ai/insights/summary"),
  getAnomalies: () => apiClient.get("/api/ai/anomalies"),
  getProductForecast: (productId) => apiClient.get(`/api/ai/forecast/${encodeURIComponent(productId)}`),
  getInventoryRisks: () => apiClient.get("/api/ai/inventory-risks"),
  getBillingCashflowForecast: () => apiClient.get("/api/ai/billing/cashflow-forecast"),
  getBillingAnomalies: () => apiClient.get("/api/ai/billing/anomalies"),
  runProcurementScan: (payload = {}) => apiClient.post("/api/ai/procurement-agent/run-scan", payload),
  getProcurementRequests: (status = "all") => {
    const clean = status && status !== "all" ? { status } : undefined;
    return apiClient.get("/api/ai/procurement-agent/requests", clean, { bypassCache: true });
  },
  approveAndPayProcurement: (requestId, payload = {}) =>
    apiClient.post(`/api/ai/procurement-agent/requests/${encodeURIComponent(requestId)}/approve-and-pay`, payload),
  rejectProcurement: (requestId, payload = {}) =>
    apiClient.post(`/api/ai/procurement-agent/requests/${encodeURIComponent(requestId)}/reject`, payload),
  parseInvoiceUpload: async (file) => {
    const base = getBackendUrl();
    const url = `${base}/api/ai/billing/parse-invoice`;
    const token = typeof window !== "undefined" ? localStorage.getItem("stockpilot-token") : null;
    const formData = new FormData();
    formData.append("file", file);

    const res = await fetch(url, {
      method: "POST",
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: formData,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data?.detail || data?.message || `Invoice parsing failed (HTTP ${res.status})`);
    }
    return data;
  },
  chat: (prompt = "", action = null) => apiClient.post("/api/ai/chat", { prompt, action }),
  streamChat: async (prompt = "", action = null, { onToken, onAction, onDone } = {}) => {
    const base = getBackendUrl();
    const url = `${base}/api/ai/chat`;
    const token = typeof window !== "undefined" ? localStorage.getItem("stockpilot-token") : null;

    try {
      const res = await fetch(url, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ prompt, action, stream: true }),
      });

      const contentType = res.headers.get("content-type") || "";
      if (!res.ok || !res.body || !contentType.includes("text/event-stream")) {
        // Fallback to standard JSON chat endpoint
        const fallback = await apiClient.post("/api/ai/chat", { prompt, action });
        if (fallback?.message && onToken) onToken(fallback.message);
        if (fallback?.action && onAction) onAction(fallback.action);
        if (onDone) onDone(fallback);
        return fallback;
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finalPayload = null;

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split("\n\n");
        buffer = frames.pop() || "";

        for (const frame of frames) {
          let eventName = "message";
          let dataStr = "";
          for (const line of frame.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
          }
          if (!dataStr) continue;
          try {
            const parsed = JSON.parse(dataStr);
            if (eventName === "token" && parsed.delta && onToken) {
              onToken(parsed.delta);
            } else if (eventName === "action" && onAction) {
              onAction(parsed);
            } else if (eventName === "done") {
              finalPayload = parsed;
              if (onDone) onDone(parsed);
            }
          } catch {
            // Ignore malformed SSE frame
          }
        }
      }
      return finalPayload;
    } catch {
      const fallback = await apiClient.post("/api/ai/chat", { prompt, action });
      if (fallback?.message && onToken) onToken(fallback.message);
      if (fallback?.action && onAction) onAction(fallback.action);
      if (onDone) onDone(fallback);
      return fallback;
    }
  },
};

export default aiService;
