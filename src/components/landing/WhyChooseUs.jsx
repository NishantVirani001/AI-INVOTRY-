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

export default function WhyChooseUs({ onGetStarted }) {
  const [activeTab, setActiveTab] = useState("retail");

  const pillars = [
    {
      id: "accuracy",
      icon: Zap,
      iconColor: "#1D6FF2",
      badgeColor: "bg-blue-50 text-[#1D6FF2]",
      title: "Zero Discrepancy Tracking",
      desc: "Eliminate stockouts and ghost inventory with sub-second synchronization across all sales channels and storage bins.",
      stats: "99.98%",
      statsLabel: "Inventory Accuracy",
    },
    {
      id: "automation",
      icon: TrendingUp,
      iconColor: "#22C55E",
      badgeColor: "bg-emerald-50 text-emerald-600",
      title: "Predictive Restock Automation",
      desc: "Smart algorithmic demand forecasting calculates safety stock and automatically drafts purchase orders before you run dry.",
      stats: "4.2x",
      statsLabel: "Faster Replenishment",
    },
    {
      id: "governance",
      icon: ShieldCheck,
      iconColor: "#8B5CF6",
      badgeColor: "bg-purple-50 text-purple-600",
      title: "Audit-Grade Governance",
      desc: "Granular role-based permissions, end-to-end stock movement audit trails, and multi-location security compliance.",
      stats: "100%",
      statsLabel: "Full Audit Traceability",
    },
  ];

  const tiers = {
    retail: {
      icon: Store,
      title: "Retail Stores & Boutiques",
      headline: "Sell online and in-store without ever double-selling an item.",
      points: [
        "Barcode scanner support on any mobile camera or USB gun",
        "Instant low-stock alerts sent to your phone or Slack",
        "Single catalog management across Shopify, WooCommerce & POS",
        "Easy returns and exchanges that update stock instantly",
      ],
      tag: "Best for 1-5 store locations",
    },
    warehouse: {
      icon: Warehouse,
      title: "Fulfillment & Warehouses",
      headline: "Optimized pick-pack-ship workflows that halve dispatch delays.",
      points: [
        "Aisle, rack, shelf, and bin-level location indexing",
        "Batch lot tracking with expiration date alerts",
        "Bulk inventory imports via CSV or direct API sync",
        "Supplier purchase order generation with one click",
      ],
      tag: "Best for multi-zone warehouses",
    },
    enterprise: {
      icon: Building2,
      title: "Multi-Brand Wholesalers",
      headline: "Unified inventory operations for complex enterprise supply chains.",
      points: [
        "Custom role hierarchies (Admins, Managers, Warehouse Staff)",
        "Automated inter-warehouse stock transfer approvals",
        "Dedicated account manager & 99.99% uptime SLA",
        "Custom ERP integration webhooks and REST endpoints",
      ],
      tag: "Best for high-volume enterprise",
    },
  };

  return (
    <section id="why-choose-us" className="relative bg-[#F7FAFF] pt-14 pb-24 lg:pb-32 overflow-hidden">
      {/* Wave Section Divider above */}
      <div className="absolute top-0 left-0 right-0 w-full overflow-hidden leading-none pointer-events-none transform -translate-y-[99%]">
        <svg
          viewBox="0 0 1440 60"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="w-full h-10 sm:h-14 text-[#F7FAFF] fill-current"
          preserveAspectRatio="none"
        >
          <path d="M0,15 C240,45 480,5 720,30 C960,55 1200,20 1440,35 L1440,60 L0,60 Z" />
        </svg>
      </div>

      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        {/* Section Header */}
        <div className="text-center max-w-3xl mx-auto mb-16">
          <div className="inline-flex items-center gap-2 mb-2">
            <span className="text-[#1D6FF2] font-bold text-[13px] tracking-[0.18em] uppercase">
              WHY CHOOSE US
            </span>
          </div>
          <h2 className="text-3xl sm:text-4xl lg:text-[42px] font-extrabold tracking-tight text-[#0B1F4B] leading-tight">
            Built for Businesses of All Sizes
          </h2>
          <p className="mt-4 text-[#4B5B76] text-base sm:text-lg leading-relaxed">
            Whether you run a single retail storefront or a nationwide network of
            fulfillment centers, StockTrack gives you the clarity, control, and
            confidence to grow without friction.
          </p>
        </div>

        {/* 3 Core Value Pillar Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-8 mb-16">
          {pillars.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.id}
                className="bg-white rounded-[16px] p-8 border border-blue-100/70 shadow-card hover:shadow-card-hover transition-all duration-300 hover:-translate-y-1 flex flex-col justify-between"
              >
                <div>
                  <div
                    className="w-14 h-14 rounded-2xl flex items-center justify-center mb-6"
                    style={{ backgroundColor: `${item.iconColor}15` }}
                  >
                    <Icon size={28} style={{ color: item.iconColor }} />
                  </div>
                  <h3 className="text-[#0B1F4B] text-[20px] font-bold tracking-tight mb-3">
                    {item.title}
                  </h3>
                  <p className="text-[#4B5B76] text-[15px] leading-relaxed">
                    {item.desc}
                  </p>
                </div>

                <div className="mt-8 pt-6 border-t border-slate-100 flex items-baseline justify-between">
                  <span className="text-3xl font-extrabold text-[#0B1F4B] tracking-tight">
                    {item.stats}
                  </span>
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    {item.statsLabel}
                  </span>
                </div>
              </div>
            );
          })}
        </div>

        {/* Interactive Segment Switcher: Retail / Warehouse / Enterprise */}
        <div className="bg-white rounded-[20px] border border-blue-100/80 shadow-card p-6 sm:p-10">
          <div className="flex flex-col sm:flex-row items-center justify-between gap-4 border-b border-slate-100 pb-6 mb-8">
            <div>
              <span className="text-xs font-bold uppercase tracking-widest text-[#1D6FF2]">
                Tailored Solutions
              </span>
              <h3 className="text-xl sm:text-2xl font-bold text-[#0B1F4B] mt-1">
                Engineered for your exact operational workflow
              </h3>
            </div>

            {/* Tab Buttons */}
            <div className="flex items-center bg-slate-100/80 p-1.5 rounded-xl">
              <button
                type="button"
                onClick={() => setActiveTab("retail")}
                className={`px-4 py-2 rounded-lg text-xs sm:text-sm font-semibold transition-all ${
                  activeTab === "retail"
                    ? "bg-white text-[#1D6FF2] shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Retail & Stores
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("warehouse")}
                className={`px-4 py-2 rounded-lg text-xs sm:text-sm font-semibold transition-all ${
                  activeTab === "warehouse"
                    ? "bg-white text-[#1D6FF2] shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Warehousing
              </button>
              <button
                type="button"
                onClick={() => setActiveTab("enterprise")}
                className={`px-4 py-2 rounded-lg text-xs sm:text-sm font-semibold transition-all ${
                  activeTab === "enterprise"
                    ? "bg-white text-[#1D6FF2] shadow-sm"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Enterprise B2B
              </button>
            </div>
          </div>

          {/* Active Tab Panel */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center">
            <div className="lg:col-span-7">
              <div className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-blue-50 text-[#1D6FF2] mb-3">
                {tiers[activeTab].tag}
              </div>
              <h4 className="text-2xl font-extrabold text-[#0B1F4B] mb-2">
                {tiers[activeTab].title}
              </h4>
              <p className="text-slate-600 text-base mb-6">
                {tiers[activeTab].headline}
              </p>

              <div className="space-y-3.5">
                {tiers[activeTab].points.map((pt, idx) => (
                  <div key={idx} className="flex items-start gap-3">
                    <CheckCircle2
                      size={20}
                      className="text-[#22C55E] shrink-0 mt-0.5"
                    />
                    <span className="text-slate-700 font-medium text-[15px]">
                      {pt}
                    </span>
                  </div>
                ))}
              </div>

              <div className="mt-8">
                <button
                  type="button"
                  onClick={onGetStarted}
                  className="h-11 px-6 rounded-[8px] bg-[#1D6FF2] text-white font-semibold text-sm inline-flex items-center gap-2 hover:bg-[#1559C7] transition-all shadow-md shadow-blue-500/20"
                >
                  <span>Explore this plan</span>
                  <ArrowRight size={16} />
                </button>
              </div>
            </div>

            <div className="lg:col-span-5 bg-gradient-to-br from-blue-50/70 to-slate-50 p-6 rounded-2xl border border-blue-100 flex flex-col justify-between h-full min-h-[260px]">
              <div>
                <div className="flex items-center gap-2 text-xs font-bold text-slate-500 uppercase tracking-wider mb-3">
                  <Layers size={15} className="text-[#1D6FF2]" />
                  <span>Real Customer Benchmark</span>
                </div>
                <blockquote className="text-[#0B1F4B] font-semibold text-base sm:text-lg italic leading-relaxed">
                  "Switching to StockTrack slashed our monthly inventory stockouts
                  by 78% in the first 45 days. The live scanner integration alone saved
                  our team 12 hours a week."
                </blockquote>
              </div>

              <div className="mt-6 pt-4 border-t border-blue-200/40 flex items-center gap-3">
                <div className="w-10 h-10 rounded-full bg-gradient-to-tr from-[#1D6FF2] to-sky-400 text-white font-bold flex items-center justify-center text-sm shadow">
                  JD
                </div>
                <div>
                  <div className="text-sm font-bold text-[#0B1F4B]">
                    Jordan Davies
                  </div>
                  <div className="text-xs text-slate-500">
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
