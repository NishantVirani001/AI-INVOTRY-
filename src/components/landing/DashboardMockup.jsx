import React, { useState, useEffect } from "react";
import {
  LayoutDashboard,
  Box,
  Layers,
  ShoppingCart,
  Truck,
  BarChart2,
  Settings,
  CheckCircle2,
  AlertTriangle,
  XCircle,
  Package,
  Laptop,
  Maximize2,
  X,
  TrendingUp,
} from "lucide-react";
import { CubeIcon } from "./StockTrackLogo";

// Animated counter component
function Counter({ target, duration = 1200 }) {
  const [count, setCount] = useState(0);

  useEffect(() => {
    let start = 0;
    const end = parseInt(target, 10);
    if (isNaN(end)) return;
    const incrementTime = 25;
    const step = Math.ceil(end / (duration / incrementTime));

    const timer = setInterval(() => {
      start += step;
      if (start >= end) {
        setCount(end);
        clearInterval(timer);
      } else {
        setCount(start);
      }
    }, incrementTime);

    return () => clearInterval(timer);
  }, [target, duration]);

  return <span>{count}</span>;
}

export default function DashboardMockup() {
  const [activeMenu, setActiveMenu] = useState("Dashboard");
  const [hoveredPoint, setHoveredPoint] = useState(null);

  const menuItems = [
    { name: "Dashboard", icon: LayoutDashboard },
    { name: "Products", icon: Box },
    { name: "Inventory", icon: Layers },
    { name: "Orders", icon: ShoppingCart },
    { name: "Suppliers", icon: Truck },
    { name: "Reports", icon: BarChart2 },
    { name: "Settings", icon: Settings },
  ];

  // SVG Chart points: (x, y) coordinates mapped to values
  // Y ranges: 150 = y:20, 100 = y:56, 50 = y:92, 0 = y:128
  const chartData = [
    { day: "Mon", val: 42, x: 26, y: 98 },
    { day: "Tue", val: 58, x: 68, y: 86 },
    { day: "Wed", val: 76, x: 110, y: 73 },
    { day: "Thu", val: 68, x: 152, y: 79 },
    { day: "Fri", val: 98, x: 194, y: 57 },
    { day: "Sat", val: 112, x: 236, y: 47 },
    { day: "Sun", val: 124, x: 278, y: 38 },
  ];

  // Path coordinates
  const pathD = "M 26 98 C 45 92, 50 86, 68 86 C 88 86, 92 73, 110 73 C 130 73, 134 79, 152 79 C 172 79, 176 57, 194 57 C 214 57, 218 47, 236 47 C 256 47, 260 38, 278 38";
  const areaD = `${pathD} L 278 132 L 26 132 Z`;

  return (
    <div className="relative select-none max-w-[690px] w-full">
      {/* Soft ambient colored glow behind mockup */}
      <div className="absolute -inset-4 bg-gradient-to-r from-blue-400/20 via-sky-300/20 to-blue-500/20 rounded-[28px] blur-2xl -z-10" />

      {/* Main Floating Dashboard Card */}
      <div className="bg-white rounded-[18px] border border-blue-100/70 shadow-mockup overflow-hidden flex flex-col sm:flex-row transition-transform duration-500 hover:-translate-y-1">
        {/* Left: Navy Sidebar */}
        <aside className="w-full sm:w-[172px] bg-[#0F2244] shrink-0 p-4 flex flex-col justify-between border-r border-slate-800/40">
          <div>
            {/* Sidebar Logo */}
            <div className="flex items-center gap-2 px-1.5 py-2 mb-4">
              <CubeIcon size={22} />
              <span className="text-white font-extrabold text-[15px] tracking-tight">
                StockTrack
              </span>
            </div>

            {/* Menu Items */}
            <nav className="space-y-1">
              {menuItems.map((item) => {
                const isActive = activeMenu === item.name;
                const IconComponent = item.icon;
                return (
                  <button
                    key={item.name}
                    type="button"
                    onClick={() => setActiveMenu(item.name)}
                    className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-[8px] text-[12px] font-medium transition-all text-left ${
                      isActive
                        ? "bg-[#1D6FF2] text-white shadow-sm font-semibold"
                        : "text-slate-300/80 hover:text-white hover:bg-white/5"
                    }`}
                  >
                    <IconComponent
                      size={15}
                      className={isActive ? "text-white" : "text-slate-400"}
                    />
                    <span>{item.name}</span>
                  </button>
                );
              })}
            </nav>
          </div>

          {/* Quick status pill at sidebar bottom */}
          <div className="mt-6 pt-3 border-t border-white/10 hidden sm:block">
            <div className="flex items-center gap-2 px-2 text-[11px] text-blue-200/70">
              <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
              <span>Live System: Active</span>
            </div>
          </div>
        </aside>

        {/* Right: Main Dashboard Content Area */}
        <main className="flex-1 bg-white p-4 sm:p-5 flex flex-col justify-between gap-4">
          {/* Top Bar */}
          <div className="flex items-center justify-between border-b border-slate-100 pb-2.5">
            <div className="flex items-center gap-2">
              <h2 className="text-[#0B1F4B] text-[17px] font-bold tracking-tight">
                Dashboard
              </h2>
              <span className="text-[10px] bg-blue-50 text-[#1D6FF2] font-semibold px-2 py-0.5 rounded-full border border-blue-100">
                Real-Time
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-slate-400">
              <button
                type="button"
                className="p-1 hover:text-[#1D6FF2] hover:bg-slate-50 rounded transition-colors"
                title="Expand"
              >
                <Maximize2 size={13} />
              </button>
              <button
                type="button"
                className="p-1 hover:text-rose-500 hover:bg-slate-50 rounded transition-colors"
                title="Close"
              >
                <X size={14} />
              </button>
            </div>
          </div>

          {/* 4 Stat Cards in a row */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {/* Stat 1: Total Products */}
            <div className="bg-[#F8FAFD] border border-blue-100/60 rounded-[12px] p-2.5 flex flex-col justify-between transition-transform hover:scale-[1.02]">
              <div className="flex items-center gap-1.5 mb-1">
                <div className="w-5 h-5 rounded-md bg-blue-100/80 flex items-center justify-center text-[#1D6FF2]">
                  <Box size={12} />
                </div>
                <span className="text-[10px] font-medium text-[#4B5B76] truncate">
                  Total Products
                </span>
              </div>
              <div className="text-[19px] font-extrabold text-[#0B1F4B] leading-none mt-1">
                <Counter target={124} />
              </div>
            </div>

            {/* Stat 2: In Stock */}
            <div className="bg-[#F8FAFD] border border-emerald-100/60 rounded-[12px] p-2.5 flex flex-col justify-between transition-transform hover:scale-[1.02]">
              <div className="flex items-center gap-1.5 mb-1">
                <div className="w-5 h-5 rounded-md bg-emerald-100/80 flex items-center justify-center text-[#22C55E]">
                  <CheckCircle2 size={12} />
                </div>
                <span className="text-[10px] font-medium text-[#4B5B76] truncate">
                  In Stock
                </span>
              </div>
              <div className="text-[19px] font-extrabold text-[#0B1F4B] leading-none mt-1">
                <Counter target={98} />
              </div>
            </div>

            {/* Stat 3: Low Stock */}
            <div className="bg-[#F8FAFD] border border-amber-100/60 rounded-[12px] p-2.5 flex flex-col justify-between transition-transform hover:scale-[1.02]">
              <div className="flex items-center gap-1.5 mb-1">
                <div className="w-5 h-5 rounded-md bg-amber-100/80 flex items-center justify-center text-[#F59E0B]">
                  <AlertTriangle size={12} />
                </div>
                <span className="text-[10px] font-medium text-[#4B5B76] truncate">
                  Low Stock
                </span>
              </div>
              <div className="text-[19px] font-extrabold text-[#EA580C] leading-none mt-1">
                <Counter target={12} />
              </div>
            </div>

            {/* Stat 4: Out of Stock */}
            <div className="bg-[#F8FAFD] border border-rose-100/60 rounded-[12px] p-2.5 flex flex-col justify-between transition-transform hover:scale-[1.02]">
              <div className="flex items-center gap-1.5 mb-1">
                <div className="w-5 h-5 rounded-md bg-rose-100/80 flex items-center justify-center text-[#EF4444]">
                  <XCircle size={12} />
                </div>
                <span className="text-[10px] font-medium text-[#4B5B76] truncate">
                  Out of Stock
                </span>
              </div>
              <div className="text-[19px] font-extrabold text-[#EF4444] leading-none mt-1">
                <Counter target={14} />
              </div>
            </div>
          </div>

          {/* Lower Section: Stock Overview Chart & Recent Activity */}
          <div className="grid grid-cols-1 sm:grid-cols-12 gap-3 pt-1">
            {/* Chart Card (Mon - Sun Line Chart) */}
            <div className="sm:col-span-7 bg-white rounded-[12px] border border-slate-100 p-3 shadow-sm flex flex-col justify-between">
              <div className="flex items-center justify-between mb-2">
                <span className="text-[#0B1F4B] text-[12px] font-bold tracking-tight">
                  Stock Overview
                </span>
                <span className="text-[9px] text-emerald-600 font-semibold bg-emerald-50 px-1.5 py-0.5 rounded flex items-center gap-1">
                  <TrendingUp size={10} /> +18.4%
                </span>
              </div>

              {/* Inline SVG Chart */}
              <div className="relative w-full h-[142px]">
                <svg
                  className="w-full h-full overflow-visible"
                  viewBox="0 0 305 152"
                  preserveAspectRatio="none"
                >
                  <defs>
                    <linearGradient
                      id="stockGradient"
                      x1="0"
                      y1="0"
                      x2="0"
                      y2="1"
                    >
                      <stop offset="0%" stopColor="#1D6FF2" stopOpacity="0.28" />
                      <stop offset="100%" stopColor="#1D6FF2" stopOpacity="0.0" />
                    </linearGradient>
                  </defs>

                  {/* Horizontal gridlines and Y axis labels */}
                  {[
                    { label: "150", y: 20 },
                    { label: "100", y: 56 },
                    { label: "50", y: 92 },
                    { label: "0", y: 128 },
                  ].map((grid) => (
                    <g key={grid.label}>
                      <text
                        x="16"
                        y={grid.y + 3}
                        textAnchor="end"
                        className="text-[9px] fill-slate-400 font-medium"
                      >
                        {grid.label}
                      </text>
                      <line
                        x1="24"
                        y1={grid.y}
                        x2="295"
                        y2={grid.y}
                        stroke="#F1F5F9"
                        strokeWidth="1"
                        strokeDasharray={grid.label === "0" ? "" : "3 3"}
                      />
                    </g>
                  ))}

                  {/* Gradient Area Fill under the line */}
                  <path d={areaD} fill="url(#stockGradient)" />

                  {/* Animated Blue Curve Line */}
                  <path
                    d={pathD}
                    fill="none"
                    stroke="#1D6FF2"
                    strokeWidth="2.5"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    className="animate-draw-chart"
                  />

                  {/* Data Points with interactive hover */}
                  {chartData.map((pt, i) => (
                    <g key={pt.day} className="cursor-pointer">
                      <circle
                        cx={pt.x}
                        cy={pt.y}
                        r="3.5"
                        fill="#FFFFFF"
                        stroke="#1D6FF2"
                        strokeWidth="2"
                        className="transition-transform duration-200 hover:scale-150"
                        onMouseEnter={() => setHoveredPoint(pt)}
                        onMouseLeave={() => setHoveredPoint(null)}
                      />
                      {/* X axis Day label */}
                      <text
                        x={pt.x}
                        y="144"
                        textAnchor="middle"
                        className="text-[9px] fill-slate-500 font-medium"
                      >
                        {pt.day}
                      </text>
                    </g>
                  ))}
                </svg>

                {/* Floating Tooltip if point hovered */}
                {hoveredPoint && (
                  <div
                    className="absolute -top-2 bg-[#0B1F4B] text-white text-[10px] font-bold px-2 py-0.5 rounded shadow-lg pointer-events-none transform -translate-x-1/2 transition-all"
                    style={{ left: `${(hoveredPoint.x / 305) * 100}%` }}
                  >
                    {hoveredPoint.day}: {hoveredPoint.val} units
                  </div>
                )}
              </div>
            </div>

            {/* Recent Activity Card */}
            <div className="sm:col-span-5 bg-white rounded-[12px] border border-slate-100 p-3 shadow-sm flex flex-col justify-between">
              <div className="flex items-center justify-between mb-2">
                <span className="text-[#0B1F4B] text-[12px] font-bold tracking-tight">
                  Recent Activity
                </span>
                <span className="text-[9px] text-[#1D6FF2] font-medium cursor-pointer hover:underline">
                  View all
                </span>
              </div>

              <div className="space-y-2.5">
                {/* Activity 1 */}
                <div className="flex items-start gap-2.5 p-1 rounded-lg hover:bg-slate-50 transition-colors">
                  <div className="w-6 h-6 rounded-md bg-blue-100 text-[#1D6FF2] flex items-center justify-center shrink-0 mt-0.5">
                    <Laptop size={12} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[11px] font-bold text-[#0B1F4B] leading-tight truncate">
                      New stock received
                    </div>
                    <div className="text-[10px] text-slate-500 truncate">
                      Laptop (Qty: 10)
                    </div>
                    <div className="text-[9px] text-slate-400 mt-0.5">
                      2 hours ago
                    </div>
                  </div>
                </div>

                {/* Activity 2 */}
                <div className="flex items-start gap-2.5 p-1 rounded-lg hover:bg-slate-50 transition-colors">
                  <div className="w-6 h-6 rounded-md bg-slate-100 text-slate-700 flex items-center justify-center shrink-0 mt-0.5">
                    <Truck size={12} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[11px] font-bold text-[#0B1F4B] leading-tight truncate">
                      Order shipped
                    </div>
                    <div className="text-[10px] text-slate-500 truncate">
                      Order #1024
                    </div>
                    <div className="text-[9px] text-slate-400 mt-0.5">
                      4 hours ago
                    </div>
                  </div>
                </div>

                {/* Activity 3 */}
                <div className="flex items-start gap-2.5 p-1 rounded-lg hover:bg-slate-50 transition-colors">
                  <div className="w-6 h-6 rounded-md bg-amber-100 text-[#EA580C] flex items-center justify-center shrink-0 mt-0.5">
                    <AlertTriangle size={12} />
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[11px] font-bold text-[#0B1F4B] leading-tight truncate">
                      Low stock alert
                    </div>
                    <div className="text-[10px] text-slate-500 truncate">
                      Wireless Mouse (Qty: 5)
                    </div>
                    <div className="text-[9px] text-slate-400 mt-0.5">
                      6 hours ago
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
