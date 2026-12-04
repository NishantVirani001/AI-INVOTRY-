import React, { useState } from "react";
import {
  TrendingUp,
  ShieldCheck,
  Zap,
  Layers,
  ArrowRight,
  CheckCircle2,
  Building2,
  Store,
  Warehouse,
} from "lucide-react";
import Button from "../common/Button";
import Badge from "../common/Badge";

export default function WhyChooseUs({ onGetStarted }) {
  const [activeTab, setActiveTab] = useState("retail");

  const pillars = [
    {
      id: "accuracy",
      icon: Zap,
      pillClass: "bg-[#E8F2FF] text-[#1D6FF2] dark:bg-blue-500/15 dark:text-blue-400",
      title: "Zero Discrepancy Tracking",
      desc: "Synchronize inventory deductions, customer orders, and invoice generation inside a single atomic ledger.",
      stats: "99.98%",
      statsLabel: "Inventory Accuracy",
    },
    {
      id: "automation",
      icon: TrendingUp,
      pillClass: "bg-[#EBF9F1] text-[#22C55E] dark:bg-emerald-500/15 dark:text-emerald-400",
      title: "Autonomous Reorder Agent",
      desc: "Predictive ML calculates dynamic reorder points, drafts Supplier POs, and queues payment approvals automatically.",
      stats: "4.2x",
      statsLabel: "Faster Replenishment",
    },
    {
      id: "governance",
      icon: ShieldCheck,
      pillClass: "bg-[#F3E8FF] text-[#8B5CF6] dark:bg-purple-500/15 dark:text-purple-400",
      title: "Audit-Grade Finance & Roles",
      desc: "Itemized PDF receipts, AR cashflow forecasting, security alert emails, and granular role access across portals.",
      stats: "100%",
      statsLabel: "Audit Traceability",
    },
  ];

  const tiers = {
    retail: {
      icon: Store,
      title: "Retail & Customer Portals",
      headline: "Self-serve ordering with instant UPI, Card, or Pay-on-Delivery checkout.",
      points: [
        "Customers browse live stock and pay pending bills directly in My Orders",
        "Auto-generated itemized invoices synced to Admin cashflow KPIs",
        "Pay After Receiving Product workflow with 1-click delivery confirmation",
        "Printable & emailable PDF receipts for every transaction",
      ],
      tag: "Customer & Storefront Ready",
    },
    warehouse: {
      icon: Warehouse,
      title: "Fulfillment & Warehouse Operations",
      headline: "Approve orders, scan barcodes, and keep shelves replenished automatically.",
      points: [
        "Background AI reorder scanner drafts POs whenever stock hits ROP",
        "Human-in-the-loop Admin approval queue with supplier receipt dispatch",
        "Shelf audit modal, expiry tracking, and dead-stock markdown alerts",
        "OCR supplier invoice scanner with automated PO price reconciliation",
      ],
      tag: "Warehouse Manager Ready",
    },
    enterprise: {
      icon: Building2,
      title: "Finance & Executive Telemetry",
      headline: "Unified Money-In vs. Money-Out cash ledger with 30/60/90-day forecasts.",
      points: [
        "Single cashflow view combining customer sales & supplier procurement bills",
        "30/60/90-day AR collection & supplier payables forecasting charts",
        "AI Copilot with tool-calling actions for stock checks and dunning emails",
        "Automated security login alerts and SMTP receipt notifications",
      ],
      tag: "Admin & Finance Ready",
    },
  };

  return (
    <section
      id="why-choose-us"
      className="bg-[#F7FAFF] py-16 md:py-22 dark:bg-[#0B1120]"
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        {/* Section Header matching PageHeader.jsx */}
        <div className="mb-12 text-center max-w-3xl mx-auto">
          <p className="mb-1 text-[11px] font-bold uppercase tracking-[0.14em] text-[#1D6FF2]">
            Why Choose StockTrack
          </p>
          <h2 className="font-sans text-2xl sm:text-3xl lg:text-4xl font-extrabold tracking-tight text-[#0B1F4B] dark:text-slate-100">
            Built for End-to-End Supply Chain Clarity
          </h2>
          <p className="mt-3 text-sm sm:text-base leading-relaxed text-[#4B5B76] dark:text-slate-400">
            The exact same design language and real-time telemetry powers your public storefront,
            customer portal, warehouse manager console, and executive billing ledger.
          </p>
        </div>

        {/* 3 Core Value Pillar Cards using .panel */}
        <div className="mb-12 grid grid-cols-1 gap-5 md:grid-cols-3">
          {pillars.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.id}
                className="panel flex flex-col justify-between p-6 hover:-translate-y-0.5 hover:shadow-card transition-all duration-200"
              >
                <div>
                  <div className={`mb-4 inline-flex rounded-[10px] p-2.5 ${item.pillClass}`}>
                    <Icon size={22} />
                  </div>
                  <h3 className="font-sans text-lg font-bold tracking-tight text-[#0B1F4B] dark:text-slate-100">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-[#4B5B76] dark:text-slate-400">
                    {item.desc}
                  </p>
                </div>

                <div className="mt-6 flex items-baseline justify-between border-t border-blue-100/80 pt-4 dark:border-slate-800">
                  <span className="font-mono text-2xl font-bold text-[#0B1F4B] dark:text-slate-100">
                    {item.stats}
                  </span>
                  <span className="manifest-label">{item.statsLabel}</span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Interactive Segment Switcher matching Billing/Sales filter pills */}
        <div className="panel p-6 sm:p-8">
          <div className="mb-6 flex flex-col gap-4 border-b border-blue-100/80 pb-5 sm:flex-row sm:items-center sm:justify-between dark:border-slate-800">
            <div>
              <p className="text-[11px] font-bold uppercase tracking-[0.14em] text-[#1D6FF2]">
                Tailored Workflows
              </p>
              <h3 className="mt-1 font-sans text-xl font-bold text-[#0B1F4B] dark:text-slate-100">
                Engineered for every role in your operation
              </h3>
            </div>

            <div className="flex flex-wrap gap-2">
              {[
                { key: "retail", label: "Customer Portal" },
                { key: "warehouse", label: "Warehousing & AI" },
                { key: "enterprise", label: "Finance & Billing" },
              ].map((t) => {
                const active = activeTab === t.key;
                return (
                  <button
                    key={t.key}
                    type="button"
                    onClick={() => setActiveTab(t.key)}
                    className={`rounded-[8px] px-3.5 py-2 text-xs sm:text-sm font-semibold transition-all ${
                      active
                        ? "bg-[#1D6FF2] text-white shadow-sm shadow-blue-500/20"
                        : "border border-slate-200 bg-white text-[#4B5B76] hover:border-blue-200 hover:text-[#0B1F4B] dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-slate-800"
                    }`}
                  >
                    {t.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <Badge tone="signal" className="mb-3">
                {tiers[activeTab].tag}
              </Badge>
              <h4 className="font-sans text-2xl font-extrabold text-[#0B1F4B] dark:text-slate-100 mb-2">
                {tiers[activeTab].title}
              </h4>
              <p className="text-sm sm:text-base text-[#4B5B76] dark:text-slate-400 mb-5">
                {tiers[activeTab].headline}
              </p>

              <div className="space-y-3">
                {tiers[activeTab].points.map((pt, idx) => (
                  <div key={idx} className="flex items-start gap-2.5">
                    <CheckCircle2 size={18} className="text-[#22C55E] shrink-0 mt-0.5" />
                    <span className="text-sm font-medium text-[#0B1F4B] dark:text-slate-200">
                      {pt}
                    </span>
                  </div>
                ))}
              </div>

              <div className="mt-7">
                <Button size="lg" variant="primary" onClick={onGetStarted}>
                  <span>Launch Workspace</span>
                  <ArrowRight size={16} />
                </Button>
              </div>
            </div>

            <div className="lg:col-span-5 rounded-[14px] border border-blue-100 bg-[#F0F6FF]/70 p-6 flex flex-col justify-between min-h-[240px] dark:border-slate-800 dark:bg-slate-900/60">
              <div>
                <div className="mb-3 flex items-center gap-2 manifest-label">
                  <Layers size={14} className="text-[#1D6FF2]" />
                  <span>Operational Benchmark</span>
                </div>
                <blockquote className="text-base font-semibold leading-relaxed text-[#0B1F4B] dark:text-slate-100">
                  “Unifying customer billing, warehouse dispatch, and the AI Procurement
                  Agent cut our stockout events by 78% and eliminated manual spreadsheet
                  reconciliation.”
                </blockquote>
              </div>

              <div className="mt-6 flex items-center gap-3 border-t border-blue-200/50 pt-4 dark:border-slate-800">
                <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#1D6FF2] text-xs font-bold text-white shadow-sm">
                  JD
                </div>
                <div>
                  <div className="text-sm font-bold text-[#0B1F4B] dark:text-slate-100">
                    Jordan Davies
                  </div>
                  <div className="text-xs text-[#4B5B76] dark:text-slate-400">
                    VP of Operations, Nova Supply Co.
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
