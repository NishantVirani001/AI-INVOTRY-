import React, { useState } from "react";
import {
  LayoutDashboard,
  Boxes,
  ShoppingCart,
  Receipt,
  Sparkles,
  IndianRupee,
  ArrowDownLeft,
  AlertTriangle,
  Bot,
  CheckCircle2,
} from "lucide-react";
import Badge from "../common/Badge";
import { CubeIcon } from "./StockTrackLogo";

const PREVIEWS = {
  Dashboard: {
    eyebrow: "Live Warehouse Telemetry",
    kpis: [
      { label: "Total Revenue", value: "₹1,42,850", tone: "text-[#1D6FF2]" },
      { label: "Money Received", value: "₹1,28,400", tone: "text-[#22C55E]" },
      { label: "Low Stock", value: "3 SKUs", tone: "text-[#F59E0B]" },
    ],
    chartTitle: "Revenue, Customer Cash Inflow & Purchases",
    rows: [
      { title: "18V Cordless Drill (PWR-2201)", meta: "Stock: 42 units • ROP: 15", badge: { tone: "in", label: "Healthy" } },
      { title: "Angle Grinder Pro (AGR-4410)", meta: "Stock: 4 units • Predicted stockout 2d", badge: { tone: "low", label: "Low Stock" } },
    ],
  },
  Billing: {
    eyebrow: "Finance, Receivables & Payables",
    kpis: [
      { label: "Money In", value: "+₹1,28,400", tone: "text-[#22C55E]" },
      { label: "Money Out", value: "-₹54,200", tone: "text-[#EF4444]" },
      { label: "Net Cash", value: "+₹74,200", tone: "text-[#1D6FF2]" },
    ],
    chartTitle: "30 / 60 / 90-Day Projected Cash-Flow",
    rows: [
      { title: "BILL-1012 • Customer Invoice", meta: "Order INV-10246 • UPI Settled", badge: { tone: "in", label: "Paid" } },
      { title: "PBILL-2013 • Supplier Payable", meta: "Apex Tools PO-5592 • 18% Tax", badge: { tone: "info", label: "Ready" } },
    ],
  },
  Procurement: {
    eyebrow: "AI Procurement Agent • Approvals",
    kpis: [
      { label: "Pending Drafts", value: "2 Bills", tone: "text-[#F59E0B]" },
      { label: "Forecast Window", value: "14 Days", tone: "text-[#1D6FF2]" },
      { label: "Auto-Drafted", value: "₹18,450", tone: "text-[#0B1F4B] dark:text-slate-100" },
    ],
    chartTitle: "Predicted Demand (p10–p90 Confidence Band)",
    rows: [
      { title: "AI Reorder • Heavy Duty Hammer", meta: "0 left (ROP 14) • Draft PO-5594", badge: { tone: "out", label: "Out of Stock" } },
      { title: "AI Reorder • Safety Goggles", meta: "6 left (ROP 18) • Awaiting Admin Pay", badge: { tone: "signal", label: "Approve & Pay" } },
    ],
  },
};

export default function DashboardMockup() {
  const [activeTab, setActiveTab] = useState("Dashboard");
  const current = PREVIEWS[activeTab];

  const menuItems = [
    { id: "Dashboard", label: "Dashboard", icon: LayoutDashboard },
    { id: "Billing", label: "Billing Ledger", icon: Receipt },
    { id: "Procurement", label: "AI Reorder Agent", icon: Bot },
  ];

  const staticMenus = [
    { label: "Products", icon: Boxes },
    { label: "Sales & Orders", icon: ShoppingCart },
    { label: "AI Insights", icon: Sparkles },
  ];

  return (
    <div className="panel overflow-hidden shadow-card">
      {/* Mirrors DashboardLayout: Navy Sidebar + Clean Header + Main Canvas */}
      <div className="flex flex-col sm:flex-row">
        {/* Mini Sidebar mirroring Sidebar.jsx (#0F2244) */}
        <aside className="w-full sm:w-48 shrink-0 bg-[#0F2244] p-3.5 text-slate-300 border-b sm:border-b-0 sm:border-r border-slate-800/60">
          <div className="flex items-center gap-2 px-2 pb-3 mb-3 border-b border-white/10">
            <CubeIcon size={22} />
            <div>
              <p className="text-sm font-extrabold leading-none text-white">StockTrack</p>
              <p className="text-[9px] font-semibold uppercase tracking-widest text-blue-300/80 mt-0.5">
                Inventory Cloud
              </p>
            </div>
          </div>

          <div className="grid grid-cols-3 sm:grid-cols-1 gap-1">
            {menuItems.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setActiveTab(item.id)}
                  className={`flex items-center gap-2 rounded-[8px] px-2.5 py-2 text-left text-xs font-semibold transition-all ${
                    isActive
                      ? "bg-[#1D6FF2] text-white shadow-sm"
                      : "text-slate-300/85 hover:bg-white/10 hover:text-white"
                  }`}
                >
                  <Icon size={14} />
                  <span className="truncate">{item.label}</span>
                </button>
              );
            })}
            <div className="hidden sm:block pt-1 space-y-1">
              {staticMenus.map((m) => (
                <div
                  key={m.label}
                  className="flex items-center gap-2 rounded-[8px] px-2.5 py-1.5 text-xs text-slate-400/80"
                >
                  <m.icon size={13} />
                  <span>{m.label}</span>
                </div>
              ))}
            </div>
          </div>
        </aside>

        {/* Preview Main Workspace mirroring Dashboard.jsx & Billing.jsx */}
        <div className="flex-1 bg-[#F7FAFF] p-4 dark:bg-[#0B1120]">
          {/* Mini Topbar */}
          <div className="mb-3.5 flex items-center justify-between border-b border-blue-100/80 pb-2.5 dark:border-slate-800">
            <div>
              <p className="text-[10px] font-bold uppercase tracking-[0.14em] text-[#1D6FF2]">
                {current.eyebrow}
              </p>
              <h3 className="text-sm font-extrabold text-[#0B1F4B] dark:text-slate-100">
                {activeTab === "Dashboard"
                  ? "Workspace Overview"
                  : activeTab === "Billing"
                  ? "Unified Cash Ledger"
                  : "Autonomous Replenishment"}
              </h3>
            </div>
            <Badge tone="in">
              <span className="h-1.5 w-1.5 rounded-full bg-[#22C55E]" /> Live Sync
            </Badge>
          </div>

          {/* 3 Mini StatCards matching StatCard.jsx */}
          <div className="grid grid-cols-3 gap-2.5 mb-3.5">
            {current.kpis.map((k, idx) => (
              <div
                key={idx}
                className="rounded-[10px] border border-blue-100/80 bg-white p-2.5 shadow-sm dark:border-slate-800 dark:bg-[#11192C]"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[9px] font-semibold uppercase tracking-wider text-[#4B5B76] dark:text-slate-400 truncate">
                    {k.label}
                  </span>
                  {idx === 0 ? (
                    <IndianRupee size={12} className="text-[#1D6FF2] shrink-0" />
                  ) : idx === 1 ? (
                    <ArrowDownLeft size={12} className="text-[#22C55E] shrink-0" />
                  ) : (
                    <AlertTriangle size={12} className="text-[#F59E0B] shrink-0" />
                  )}
                </div>
                <p className={`mt-1 font-mono text-sm sm:text-base font-bold ${k.tone}`}>
                  {k.value}
                </p>
              </div>
            ))}
          </div>

          {/* Mini Chart Card mirroring SalesChart / Cashflow */}
          <div className="mb-3.5 rounded-[12px] border border-blue-100/80 bg-white p-3 shadow-sm dark:border-slate-800 dark:bg-[#11192C]">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-xs font-bold text-[#0B1F4B] dark:text-slate-100">
                {current.chartTitle}
              </span>
              <span className="font-mono text-[10px] font-semibold text-[#22C55E]">
                +18.4%
              </span>
            </div>
            <svg viewBox="0 0 320 82" className="w-full h-20 overflow-visible">
              <defs>
                <linearGradient id="mockupArea" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="#1D6FF2" stopOpacity="0.28" />
                  <stop offset="100%" stopColor="#1D6FF2" stopOpacity="0" />
                </linearGradient>
              </defs>
              <line x1="0" y1="20" x2="320" y2="20" stroke="#E2EAF6" strokeDasharray="3 3" strokeWidth="1" className="dark:opacity-20" />
              <line x1="0" y1="45" x2="320" y2="45" stroke="#E2EAF6" strokeDasharray="3 3" strokeWidth="1" className="dark:opacity-20" />
              <line x1="0" y1="70" x2="320" y2="70" stroke="#E2EAF6" strokeDasharray="3 3" strokeWidth="1" className="dark:opacity-20" />
              <path
                d="M 8 62 C 50 56, 75 48, 115 44 C 155 40, 175 50, 215 30 C 250 14, 285 20, 312 10 L 312 72 L 8 72 Z"
                fill="url(#mockupArea)"
              />
              <path
                d="M 8 62 C 50 56, 75 48, 115 44 C 155 40, 175 50, 215 30 C 250 14, 285 20, 312 10"
                fill="none"
                stroke="#1D6FF2"
                strokeWidth="2.5"
                strokeLinecap="round"
              />
              <path
                d="M 8 68 C 55 64, 85 58, 125 54 C 165 50, 195 56, 235 42 C 265 32, 290 34, 312 24"
                fill="none"
                stroke="#22C55E"
                strokeWidth="2"
                strokeLinecap="round"
              />
            </svg>
          </div>

          {/* Live Status Rows */}
          <div className="space-y-2">
            {current.rows.map((r, i) => (
              <div
                key={i}
                className="flex items-center justify-between gap-2 rounded-[10px] border border-blue-100/80 bg-white px-3 py-2 text-xs shadow-sm dark:border-slate-800 dark:bg-[#11192C]"
              >
                <div className="min-w-0">
                  <p className="truncate font-semibold text-[#0B1F4B] dark:text-slate-100">
                    {r.title}
                  </p>
                  <p className="truncate text-[10px] text-[#4B5B76] dark:text-slate-400">
                    {r.meta}
                  </p>
                </div>
                <Badge tone={r.badge.tone} className="shrink-0">
                  <CheckCircle2 size={10} /> {r.badge.label}
                </Badge>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
