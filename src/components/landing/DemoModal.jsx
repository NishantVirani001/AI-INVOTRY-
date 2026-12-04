import React from "react";
import { X, Play, CheckCircle, Sparkles, ArrowRight } from "lucide-react";
import { CubeIcon } from "./StockTrackLogo";

export default function DemoModal({ isOpen, onClose, onGetStarted }) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 sm:p-6 bg-slate-900/60 backdrop-blur-sm animate-in fade-in duration-200">
      <div className="relative w-full max-w-3xl bg-white rounded-2xl shadow-2xl border border-slate-100 overflow-hidden animate-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 bg-[#0F2244] text-white">
          <div className="flex items-center gap-2.5">
            <CubeIcon size={24} />
            <div>
              <h3 className="font-bold text-base tracking-tight leading-none">
                StockTrack Product Walkthrough
              </h3>
              <span className="text-[11px] text-blue-200/80">
                Interactive 2-minute overview of real-time inventory controls
              </span>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/10 transition-colors"
          >
            <X size={20} />
          </button>
        </div>

        {/* Video / Interactive Player Simulation */}
        <div className="relative aspect-video bg-gradient-to-br from-slate-900 via-[#0B1F4B] to-slate-950 flex flex-col items-center justify-center text-center p-8 overflow-hidden">
          {/* Animated background glow */}
          <div className="absolute w-[300px] h-[300px] bg-blue-500/20 rounded-full blur-3xl pointer-events-none" />

          <div className="relative z-10 max-w-lg">
            <div className="w-16 h-16 rounded-full bg-[#1D6FF2] text-white flex items-center justify-center mx-auto mb-4 shadow-lg shadow-blue-500/40 hover:scale-110 transition-transform cursor-pointer">
              <Play size={28} className="fill-current translate-x-0.5" />
            </div>

            <h4 className="text-white text-xl sm:text-2xl font-bold mb-2">
              See How Modern Teams Track Stock in Real-Time
            </h4>
            <p className="text-blue-100/70 text-sm mb-6">
              Watch how automated restock triggers, barcode scanning, and multi-user
              audit trails save 15+ hours weekly.
            </p>

            <div className="inline-flex items-center gap-2 bg-white/10 backdrop-blur-md px-3.5 py-1.5 rounded-full text-xs text-blue-200 border border-white/15">
              <Sparkles size={14} className="text-[#38BDF8]" />
              <span>Full HD Interactive Demo • 2 min 14 sec</span>
            </div>
          </div>
        </div>

        {/* Footer with key highlights & CTA */}
        <div className="px-6 py-4 bg-slate-50 border-t border-slate-100 flex flex-col sm:flex-row items-center justify-between gap-4">
          <div className="flex items-center gap-4 text-xs text-slate-600 font-medium">
            <span className="flex items-center gap-1">
              <CheckCircle size={14} className="text-[#22C55E]" /> No setup required
            </span>
            <span className="flex items-center gap-1">
              <CheckCircle size={14} className="text-[#22C55E]" /> Cloud-synced
            </span>
          </div>

          <div className="flex items-center gap-3 w-full sm:w-auto">
            <button
              type="button"
              onClick={onClose}
              className="flex-1 sm:flex-none px-4 py-2 text-sm font-semibold text-slate-600 hover:text-slate-900"
            >
              Close
            </button>
            <button
              type="button"
              onClick={() => {
                onClose();
                if (onGetStarted) onGetStarted();
              }}
              className="flex-1 sm:flex-none px-5 py-2 rounded-lg bg-[#1D6FF2] text-white font-semibold text-sm hover:bg-[#1559C7] transition-all flex items-center justify-center gap-1.5 shadow"
            >
              <span>Start Free Trial</span>
              <ArrowRight size={15} />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
