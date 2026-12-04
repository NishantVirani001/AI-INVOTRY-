import React from "react";
import { ArrowRight, Play, CheckCircle2, Sparkles } from "lucide-react";
import Button from "../common/Button";
import Badge from "../common/Badge";
import DashboardMockup from "./DashboardMockup";

export default function Hero({ onGetStarted, onWatchDemo }) {
  return (
    <section
      id="hero"
      className="relative overflow-hidden border-b border-blue-100/80 bg-[#F7FAFF] pt-10 pb-14 md:pt-14 md:pb-20 dark:border-slate-800 dark:bg-[#0B1120]"
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12 lg:gap-10">
          {/* Left Column: Crisp Copy & Unified Button Actions */}
          <div className="lg:col-span-5 flex flex-col justify-center text-left">
            <div className="mb-4 flex items-center gap-2">
              <Badge tone="signal">
                <Sparkles size={11} /> Live Warehouse &amp; AI Telemetry
              </Badge>
            </div>

            <h1 className="font-sans text-3xl sm:text-4xl lg:text-[46px] font-extrabold tracking-tight leading-[1.12] text-[#0B1F4B] dark:text-slate-100">
              Effortless Inventory &amp; Billing for a{" "}
              <span className="text-[#1D6FF2]">Smarter Supply Chain</span>
            </h1>

            <p className="mt-4 text-sm sm:text-base leading-relaxed text-[#4B5B76] dark:text-slate-400">
              Manage warehouse stock, customer orders, unified cashflow billing, and
              autonomous AI reorder approvals from one cohesive workspace built for Admins,
              Managers, Staff, and Customers.
            </p>

            {/* Unified Button Components matching all internal pages */}
            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Button size="lg" variant="primary" onClick={onGetStarted} className="gap-2">
                <span>Get Started Free</span>
                <ArrowRight size={16} />
              </Button>
              <Button size="lg" variant="outline" onClick={onWatchDemo} className="gap-2">
                <Play size={14} className="text-[#1D6FF2] fill-current" />
                <span>Watch Demo</span>
              </Button>
            </div>

            <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-blue-100/80 pt-5 text-xs font-medium text-[#4B5B76] dark:border-slate-800 dark:text-slate-400">
              <span className="flex items-center gap-1.5">
                <CheckCircle2 size={14} className="text-[#22C55E]" /> Real-time telemetry
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 size={14} className="text-[#22C55E]" /> ML demand forecasting
              </span>
              <span className="flex items-center gap-1.5">
                <CheckCircle2 size={14} className="text-[#22C55E]" /> Multi-role portals
              </span>
            </div>
          </div>

          {/* Right Column: Clean Unobstructed App Workspace Preview */}
          <div className="lg:col-span-7 w-full">
            <DashboardMockup />
          </div>
        </div>
      </div>
    </section>
  );
}
