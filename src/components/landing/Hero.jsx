import React from "react";
import { ArrowRight, Play, CheckCircle } from "lucide-react";
import DashboardMockup from "./DashboardMockup";

export default function Hero({ onGetStarted, onWatchDemo }) {
  return (
    <section
      id="hero"
      className="relative overflow-hidden bg-gradient-to-b from-[#F7FAFF] via-[#F0F6FF] to-[#E9F3FF] pt-12 md:pt-16 lg:pt-20 pb-20 md:pb-32"
    >
      {/* Decorative ambient background curves and blobs */}
      <div className="absolute top-0 left-1/4 w-[600px] h-[400px] bg-blue-200/30 rounded-full blur-[100px] pointer-events-none -z-10" />
      <div className="absolute top-1/3 right-0 w-[550px] h-[550px] bg-sky-200/40 rounded-full blur-[120px] pointer-events-none -z-10" />
      <div className="absolute -bottom-10 left-0 w-full h-[180px] bg-gradient-to-t from-white/80 to-transparent pointer-events-none -z-10" />

      {/* Main Container */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 lg:gap-8 items-center">
          {/* Left Column: Hero Content & CTAs */}
          <div className="lg:col-span-6 flex flex-col justify-center z-10 text-left">
            {/* Eyebrow badge */}
            <div className="inline-flex items-center gap-2 mb-4">
              <span className="text-[#1D6FF2] font-bold text-[12px] sm:text-[13px] tracking-[0.16em] uppercase">
                SMART INVENTORY. BETTER BUSINESS.
              </span>
            </div>

            {/* H1 Heading (3 lines, extra-bold) */}
            <h1 className="text-4xl sm:text-5xl md:text-[58px] lg:text-[62px] font-extrabold tracking-tight leading-[1.08] text-[#0B1F4B]">
              <span>Effortless Inventory</span>
              <br />
              <span>Management for a</span>
              <br />
              <span className="text-[#1D6FF2]">Smarter Tomorrow</span>
            </h1>

            {/* Description Paragraph */}
            <p className="mt-6 text-[#4B5B76] text-base sm:text-lg lg:text-[18px] leading-relaxed max-w-xl font-normal">
              Track, manage, and control your stock in real-time. Our Inventory
              Management System helps you stay organized, reduce waste, and keep
              your business running smoothly.
            </p>

            {/* CTA Buttons */}
            <div className="mt-8 sm:mt-10 flex flex-wrap items-center gap-4">
              <button
                type="button"
                onClick={onGetStarted}
                className="h-[52px] px-8 rounded-[8px] bg-[#1D6FF2] text-white font-semibold text-[16px] flex items-center justify-center gap-2.5 shadow-[0_10px_25px_rgba(29,111,242,0.30)] hover:bg-[#1559C7] hover:shadow-[0_14px_30px_rgba(29,111,242,0.40)] hover:-translate-y-0.5 active:translate-y-0 transition-all duration-200"
              >
                <span>Get Started Free</span>
                <ArrowRight size={19} className="stroke-[2.5]" />
              </button>

              <button
                type="button"
                onClick={onWatchDemo}
                className="h-[52px] px-7 rounded-[8px] border border-[#1D6FF2] bg-white text-[#1D6FF2] font-semibold text-[16px] flex items-center justify-center gap-2.5 shadow-sm hover:bg-blue-50/70 hover:shadow-md hover:-translate-y-0.5 active:translate-y-0 transition-all duration-200 group"
              >
                <div className="w-7 h-7 rounded-full bg-blue-100/70 text-[#1D6FF2] flex items-center justify-center group-hover:bg-[#1D6FF2] group-hover:text-white transition-colors">
                  <Play size={13} className="fill-current translate-x-0.5" />
                </div>
                <span>Watch Demo</span>
              </button>
            </div>

            {/* Quick feature highlights / social proof bullets */}
            <div className="mt-8 pt-6 border-t border-blue-200/50 flex flex-wrap items-center gap-6 text-[13px] text-[#4B5B76] font-medium">
              <div className="flex items-center gap-1.5">
                <CheckCircle size={16} className="text-[#22C55E]" />
                <span>No credit card required</span>
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle size={16} className="text-[#22C55E]" />
                <span>Instant 14-day free trial</span>
              </div>
              <div className="flex items-center gap-1.5">
                <CheckCircle size={16} className="text-[#22C55E]" />
                <span>99.9% uptime SLA</span>
              </div>
            </div>
          </div>

          {/* Right Column: Floating Dashboard Mockup + Staged Props */}
          <div className="lg:col-span-6 relative flex items-center justify-center pt-6 lg:pt-0">
            {/* Background Organic Curved Shape for Mockup Backdrop */}
            <div className="absolute -inset-4 md:-inset-8 bg-gradient-to-tr from-blue-200/50 via-sky-200/40 to-blue-300/30 rounded-[48px] -rotate-1 pointer-events-none -z-10" />

            {/* The Floating HTML/CSS Dashboard Mockup Card */}
            <div className="w-full transform transition-all duration-700 ease-out z-10">
              <DashboardMockup />
            </div>

            {/* Decorative Prop 1: Potted Indoor Plant (Bottom Left of Mockup) */}
            <div className="absolute -bottom-8 sm:-bottom-12 -left-6 sm:-left-12 w-[110px] sm:w-[150px] md:w-[170px] z-20 pointer-events-none select-none transition-transform duration-500 hover:scale-105">
              <img
                src="/plant.jpg"
                alt="Decorative potted plant"
                className="w-full h-auto drop-shadow-xl mix-blend-multiply rounded-full object-contain"
                onError={(e) => {
                  // Fallback to SVG if image not available
                  e.currentTarget.style.display = "none";
                }}
              />
            </div>

            {/* Decorative Prop 2: Warehouse Shelves with boxes & barcode scanner (Right Edge) */}
            <div className="hidden sm:block absolute -right-8 lg:-right-16 xl:-right-24 bottom-[-20px] top-[10%] w-[180px] lg:w-[230px] xl:w-[270px] z-20 pointer-events-none select-none opacity-95 transition-transform duration-500 hover:scale-102">
              <img
                src="/warehouse-shelves.jpg"
                alt="Warehouse shelves with stacked shipping boxes and barcode scanner"
                className="w-full h-auto drop-shadow-2xl mix-blend-multiply object-contain"
                onError={(e) => {
                  e.currentTarget.style.display = "none";
                }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Smooth flowing bottom wave transition */}
      <div className="absolute bottom-0 left-0 right-0 w-full overflow-hidden leading-none pointer-events-none">
        <svg
          viewBox="0 0 1440 96"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
          className="w-full h-12 sm:h-16 lg:h-20 text-white fill-current"
          preserveAspectRatio="none"
        >
          <path d="M0,32 C320,80 640,16 960,64 C1280,108 1380,48 1440,32 L1440,96 L0,96 Z" />
        </svg>
      </div>
    </section>
  );
}
