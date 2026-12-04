import { useState, useEffect, useCallback } from "react";
import { Link } from "react-router-dom";
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from "recharts";
import {
  ShieldAlert,
  TrendingUp,
  Tag,
  ArrowRight,
  Sparkles,
  AlertTriangle,
} from "lucide-react";
import Card, { CardHeader } from "../common/Card";
import Badge from "../common/Badge";
import aiService from "../../services/aiService";
import { formatCurrency } from "../../utils/formatters";

function getRiskUiMeta(item) {
  if (item.riskTier === "Critical" || item.riskTier === "High" || item.riskScore >= 60) {
    return { label: "High", tone: "out" };
  }
  if (item.riskTier === "Moderate" || item.riskScore >= 25) {
    return { label: "Medium", tone: "low" };
  }
  return { label: "Low", tone: "in" };
}

export default function InventoryRiskWidget() {
  const [summary, setSummary] = useState(null);
  const [risks, setRisks] = useState(null);
  const [selectedSku, setSelectedSku] = useState("");
  const [productForecast, setProductForecast] = useState(null);
  const [loading, setLoading] = useState(true);
  const [chartLoading, setChartLoading] = useState(false);

  const loadIntelligence = useCallback(async () => {
    try {
      const [sumRes, riskRes] = await Promise.allSettled([
        aiService.getInsightsSummary(),
        aiService.getInventoryRisks(),
      ]);
      if (sumRes.status === "fulfilled" && sumRes.value) {
        setSummary(sumRes.value);
      }
      if (riskRes.status === "fulfilled" && riskRes.value) {
        setRisks(riskRes.value);
        const items = riskRes.value.allItems || [];
        if (items.length > 0) {
          setSelectedSku((prev) => prev || items[0].sku);
        }
      }
    } catch {
      // Keep UI resilient
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadIntelligence();
    const handleUpdate = () => loadIntelligence();
    window.addEventListener("stockpilot-data-updated", handleUpdate);
    return () => window.removeEventListener("stockpilot-data-updated", handleUpdate);
  }, [loadIntelligence]);

  useEffect(() => {
    if (!selectedSku) return;
    let cancelled = false;
    setChartLoading(true);
    aiService
      .getProductForecast(selectedSku)
      .then((res) => {
        if (!cancelled) setProductForecast(res);
      })
      .catch(() => {
        if (!cancelled) setProductForecast(null);
      })
      .finally(() => {
        if (!cancelled) setChartLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedSku]);

  const allItems = risks?.allItems || [];
  const alertItems = allItems
    .filter((i) => i.riskScore >= 25 || i.isDeadStock || i.isSlowMoving)
    .slice(0, 6);
  const displayItems = alertItems.length > 0 ? alertItems : allItems.slice(0, 6);

  const chartData = (productForecast?.dailyForecast || []).map((pt) => ({
    day: pt.label.replace("Day ", "D"),
    date: pt.date,
    p10: pt.p10,
    p50: pt.p50,
    p90: pt.p90,
  }));

  const invRisk = summary?.inventoryRisk || {};
  const billingHealth = summary?.billingHealth || {};
  const anomCounts = summary?.anomalyCounts || {};

  return (
    <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Left: Stockout Risk & Dead-Stock Alerts Card */}
      <Card className="lg:col-span-6 flex flex-col justify-between">
        <div>
          <CardHeader
            title="Stockout Risk & Dead-Stock Alerts"
            subtitle={
              loading
                ? "Analyzing SKU velocities, lead times & turnover..."
                : `Catalog avg risk ${invRisk.averageRiskScore ?? risks?.summary?.averageRiskScore ?? 0}% • ${invRisk.deadStockCount ?? risks?.summary?.deadStockCount ?? 0} dead-stock SKUs`
            }
            action={
              <Link
                to="/ai-insights"
                className="flex items-center gap-1 text-xs font-semibold text-signal-dim hover:underline dark:text-signal shrink-0"
              >
                Full AI Report <ArrowRight size={12} />
              </Link>
            }
          />

          {/* Compact Telemetry Strip */}
          <div className="mb-4 grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div className="rounded-tag border border-graphite-800/10 bg-graphite-800/[0.03] p-2.5 dark:border-paper-100/10 dark:bg-paper-100/[0.03]">
              <span className="manifest-label block text-[10px]">Avg Risk Score</span>
              <span className="font-mono text-sm font-bold text-graphite-900 dark:text-paper-100">
                {invRisk.averageRiskScore ?? risks?.summary?.averageRiskScore ?? 0}%
              </span>
            </div>
            <div className="rounded-tag border border-graphite-800/10 bg-graphite-800/[0.03] p-2.5 dark:border-paper-100/10 dark:bg-paper-100/[0.03]">
              <span className="manifest-label block text-[10px]">Dead-Stock Capital</span>
              <span className="font-mono text-sm font-bold text-stock-low">
                {formatCurrency(invRisk.deadStockCapitalAtRisk ?? risks?.summary?.deadStockCapitalAtRisk ?? 0)}
              </span>
            </div>
            <div className="rounded-tag border border-graphite-800/10 bg-graphite-800/[0.03] p-2.5 dark:border-paper-100/10 dark:bg-paper-100/[0.03]">
              <span className="manifest-label block text-[10px]">30d Cash Inflow</span>
              <span className="font-mono text-sm font-bold text-stock-in">
                {formatCurrency(billingHealth.projectedCash30d ?? 0)}
              </span>
            </div>
            <div className="rounded-tag border border-graphite-800/10 bg-graphite-800/[0.03] p-2.5 dark:border-paper-100/10 dark:bg-paper-100/[0.03]">
              <span className="manifest-label block text-[10px]">Risk Alerts</span>
              <span className="font-mono text-sm font-bold text-stock-out">
                {anomCounts.total ?? 0} active
              </span>
            </div>
          </div>

          {loading ? (
            <div className="space-y-2.5">
              {[1, 2, 3, 4].map((i) => (
                <div key={i} className="h-12 animate-pulse rounded-tag bg-graphite-200/50 dark:bg-paper-100/5" />
              ))}
            </div>
          ) : displayItems.length === 0 ? (
            <div className="py-8 text-center text-xs text-graphite-500 dark:text-paper-300/60">
              No stockout or dead-stock risks detected.
            </div>
          ) : (
            <ul className="space-y-2 max-h-64 overflow-y-auto pr-1">
              {displayItems.map((item) => {
                const riskMeta = getRiskUiMeta(item);
                const isSelected = selectedSku === item.sku;
                return (
                  <li
                    key={item.productId}
                    onClick={() => setSelectedSku(item.sku)}
                    className={`cursor-pointer rounded-tag border p-2.5 transition-all ${
                      isSelected
                        ? "border-signal bg-signal/10"
                        : "border-graphite-800/10 bg-graphite-800/[0.02] hover:border-graphite-800/25 dark:border-paper-100/10 dark:bg-paper-100/[0.02] dark:hover:border-paper-100/25"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[11px] font-semibold text-graphite-500 dark:text-paper-300/70">
                            {item.sku}
                          </span>
                          <span className="truncate text-xs font-semibold text-graphite-900 dark:text-paper-100">
                            {item.productName}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-graphite-500 dark:text-paper-300/70">
                          <span>Stock: <strong className="font-mono">{item.currentStock}</strong></span>
                          <span>ROP: <strong className="font-mono">{item.dynamicReorderPoint}</strong></span>
                          {item.isDeadStock && (
                            <span className="inline-flex items-center gap-1 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold text-amber-600 dark:text-amber-400">
                              <Tag size={10} /> Dead-Stock ({item.recommendedDiscountPct}% Off)
                            </span>
                          )}
                          {!item.isDeadStock && item.isSlowMoving && (
                            <span className="inline-flex items-center gap-1 rounded bg-graphite-800/10 px-1.5 py-0.5 text-[10px] font-semibold text-graphite-700 dark:bg-paper-100/10 dark:text-paper-200">
                              Slow ({item.recommendedDiscountPct}% Off)
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0">
                        <Badge tone={riskMeta.tone}>
                          {riskMeta.label} • {item.riskScore}%
                        </Badge>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="mt-3 flex items-center justify-between border-t border-graphite-800/10 pt-2.5 text-[11px] text-graphite-500 dark:border-paper-100/10 dark:text-paper-300/60">
          <span className="flex items-center gap-1">
            <ShieldAlert size={13} className="text-signal-dim dark:text-signal" />
            Click any SKU to inspect 14-day p10–p90 demand forecast
          </span>
          <Link to="/billing" className="font-semibold text-signal-dim hover:underline dark:text-signal">
            Billing AI →
          </Link>
        </div>
      </Card>

      {/* Right: Recharts Area Chart with p10-p90 Confidence Bounds */}
      <Card className="lg:col-span-6 flex flex-col justify-between">
        <div>
          <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h3 className="font-display text-lg font-semibold text-graphite-900 dark:text-paper-100 flex items-center gap-2">
                <TrendingUp size={17} className="text-signal-dim dark:text-signal" />
                <span>Predicted Demand (p10–p90)</span>
              </h3>
              <p className="mt-0.5 text-xs text-graphite-500 dark:text-paper-300/60">
                14-day forecast band • Model:{" "}
                <span className="font-mono font-semibold text-graphite-800 dark:text-paper-200">
                  {productForecast?.selectedModel || "loading..."}
                </span>
              </p>
            </div>

            {allItems.length > 0 && (
              <select
                aria-label="Select SKU for demand forecast"
                value={selectedSku}
                onChange={(e) => setSelectedSku(e.target.value)}
                className="rounded-tag border border-graphite-800/15 bg-transparent px-2.5 py-1.5 font-mono text-xs text-graphite-800 dark:border-paper-100/15 dark:bg-graphite-900 dark:text-paper-100"
              >
                {allItems.map((i) => (
                  <option key={i.sku} value={i.sku} className="dark:bg-graphite-900">
                    {i.sku} — {i.productName}
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="h-64 w-full">
            {chartLoading || (loading && chartData.length === 0) ? (
              <div className="flex h-full w-full items-center justify-center">
                <div className="h-48 w-full animate-pulse rounded-lg bg-graphite-200/50 dark:bg-paper-100/5" />
              </div>
            ) : chartData.length === 0 ? (
              <div className="flex h-full flex-col items-center justify-center text-center text-xs text-graphite-500">
                <AlertTriangle size={22} className="mb-1.5 text-graphite-400" />
                Select a product to view p10–p90 demand projections.
              </div>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chartData} margin={{ left: -18, right: 10, top: 10, bottom: 0 }}>
                  <defs>
                    <linearGradient id="p90Band" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#4C8DFF" stopOpacity={0.22} />
                      <stop offset="100%" stopColor="#4C8DFF" stopOpacity={0.03} />
                    </linearGradient>
                    <linearGradient id="p50Fill" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor="#F5C518" stopOpacity={0.35} />
                      <stop offset="100%" stopColor="#F5C518" stopOpacity={0.05} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid
                    strokeDasharray="3 3"
                    stroke="currentColor"
                    className="text-graphite-800/10 dark:text-paper-100/10"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="day"
                    tick={{ fontSize: 11 }}
                    stroke="currentColor"
                    className="text-graphite-400"
                    tickLine={false}
                    axisLine={false}
                  />
                  <YAxis
                    tick={{ fontSize: 11 }}
                    stroke="currentColor"
                    className="text-graphite-400"
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    formatter={(val, name) => [`${Number(val).toFixed(2)} units/day`, name]}
                    labelFormatter={(lbl, payload) =>
                      payload?.[0]?.payload?.date ? `${lbl} (${payload[0].payload.date})` : lbl
                    }
                    contentStyle={{
                      background: "#1C2027",
                      border: "none",
                      borderRadius: 6,
                      fontSize: 12,
                      color: "#F5F6F4",
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="p90"
                    stroke="#4C8DFF"
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    fill="url(#p90Band)"
                    name="Upper Bound (p90)"
                  />
                  <Area
                    type="monotone"
                    dataKey="p50"
                    stroke="#F5C518"
                    strokeWidth={2.5}
                    fill="url(#p50Fill)"
                    name="Median Forecast (p50)"
                  />
                  <Area
                    type="monotone"
                    dataKey="p10"
                    stroke="#33C481"
                    strokeWidth={1.5}
                    strokeDasharray="3 3"
                    fill="transparent"
                    name="Lower Bound (p10)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-graphite-800/10 pt-2.5 text-[11px] text-graphite-500 dark:border-paper-100/10 dark:text-paper-300/60">
          <div className="flex items-center gap-3">
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#4C8DFF]" /> p90 Upper</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#F5C518]" /> p50 Median</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-[#33C481]" /> p10 Lower</span>
          </div>
          {productForecast && (
            <span className="font-mono text-[11px] flex items-center gap-1">
              <Sparkles size={11} className="text-signal" />
              ROP: {productForecast.reorder.dynamicReorderPoint} • Safety: {productForecast.reorder.safetyStock}
            </span>
          )}
        </div>
      </Card>
    </div>
  );
}
