import apiClient, { getBackendUrl } from "./apiClient";

export const reportService = {
  getAnalytics: () => apiClient.get("/api/reports/analytics"),
  getExportCsvUrl: () => {
    const base = getBackendUrl();
    return base ? `${base}/api/reports/export` : "/api/reports/export";
  },
};

export default reportService;
