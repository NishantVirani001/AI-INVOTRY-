import React from "react";
import { X, Play, CheckCircle2, Sparkles, ArrowRight } from "lucide-react";
import Button from "../common/Button";
import { CubeIcon } from "./StockTrackLogo";

export default function DemoModal({ isOpen, onClose, onGetStarted }) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#0B1F4B]/55 p-4 sm:p-6 backdrop-blur-sm">
      <div className="panel relative w-full max-w-3xl overflow-hidden shadow-mockup">
        {/* Header matching Modal.jsx & Sidebar.jsx */}
        <div className="flex items-center justify-between border-b border-white/10 bg-[#0F2244] px-6 py-4 text-white">
          <div className="flex items-center gap-2.5">
            <CubeIcon size={24} />
            <div>
              <h3 className="font-sans text-base font-bold tracking-tight leading-none">
                StockTrack Platform Overview
              </h3>
              <span className="text-[11px] text-blue-200/80">
                Interactive walkthrough of inventory, billing &amp; autonomous AI procurement
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close demo dialog"
            className="rounded-[8px] p-1.5 text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
          >
            <X size={18} />
          </button>
        </div>

        {/* Simulation Viewport */}
        <div className="relative flex aspect-video flex-col items-center justify-center overflow-hidden bg-gradient-to-br from-[#0F2244] via-[#0B1F4B] to-[#0B1120] p-8 text-center">
          <div className="pointer-events-none absolute h-[280px] w-[280px] rounded-full bg-[#1D6FF2]/20 blur-3xl" />

          <div className="relative z-10 max-w-lg">
            <div className="mx-auto mb-4 flex h-16 w-16 cursor-pointer items-center justify-center rounded-full bg-[#1D6FF2] text-white shadow-lg shadow-blue-500/40 transition-transform hover:scale-105">
              <Play size={26} className="fill-current translate-x-0.5" />
            </div>

            <h4 className="mb-2 font-sans text-xl sm:text-2xl font-bold text-white">
              Unified Operations from Warehouse Floor to Cash Ledger
            </h4>
            <p className="mb-6 text-sm text-blue-100/75">
              Explore live stock telemetry, p10–p90 demand forecasts, customer self-pay
              orders, and 1-click Admin supplier payment approvals.
            </p>

            <div className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3.5 py-1.5 text-xs text-blue-200 backdrop-blur-md">
              <Sparkles size={14} className="text-[#38BDF8]" />
              <span>Interactive Tour • All Modules Included</span>
            </div>
          </div>
        </div>

        {/* Footer matching Modal.jsx */}
        <div className="flex flex-col items-center justify-between gap-4 border-t border-blue-100/80 bg-[#F7FAFF] px-6 py-4 sm:flex-row dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-4 text-xs font-medium text-[#4B5B76] dark:text-slate-300">
            <span className="flex items-center gap-1.5">
              <CheckCircle2 size={14} className="text-[#22C55E]" /> Real-time sync
            </span>
            <span className="flex items-center gap-1.5">
              <CheckCircle2 size={14} className="text-[#22C55E]" /> Role-based portals
            </span>
          </div>

          <div className="flex w-full items-center gap-2.5 sm:w-auto">
            <Button variant="outline" onClick={onClose} className="flex-1 sm:flex-none">
              Close
            </Button>
            <Button
              variant="primary"
              onClick={() => {
                onClose();
                if (onGetStarted) onGetStarted();
              }}
              className="flex-1 sm:flex-none"
            >
              <span>Get Started Free</span>
              <ArrowRight size={15} />
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
