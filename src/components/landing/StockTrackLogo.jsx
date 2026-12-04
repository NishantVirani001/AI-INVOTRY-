import React from "react";

export function CubeIcon({ size = 36, className = "" }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 48 48"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`shrink-0 drop-shadow-sm transition-transform duration-300 hover:scale-105 ${className}`}
    >
      {/* Top Face */}
      <path
        d="M24 4L42 14.5L24 25L6 14.5L24 4Z"
        fill="#38BDF8"
        stroke="#FFFFFF"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />
      {/* Left Face */}
      <path
        d="M6 14.5L24 25V44L6 33.5V14.5Z"
        fill="#1D6FF2"
        stroke="#FFFFFF"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />
      {/* Right Face */}
      <path
        d="M24 25L42 14.5V33.5L24 44V25Z"
        fill="#0B409C"
        stroke="#FFFFFF"
        strokeWidth="1.2"
        strokeLinejoin="round"
      />
      {/* Inner highlight line */}
      <path
        d="M24 4L24 25"
        stroke="rgba(255, 255, 255, 0.4)"
        strokeWidth="1"
        strokeLinecap="round"
      />
    </svg>
  );
}

export default function StockTrackLogo({
  variant = "dark",
  size = "default",
  showSubtitle = true,
  onClick,
}) {
  const isLight = variant === "light";

  return (
    <div
      onClick={onClick}
      className="flex items-center gap-3 cursor-pointer select-none group"
    >
      <CubeIcon size={size === "small" ? 28 : 42} />
      <div className="flex flex-col">
        <span
          className={`font-sans font-extrabold tracking-tight leading-none ${
            size === "small" ? "text-lg text-white" : "text-2xl md:text-[30px]"
          } ${isLight ? "text-white" : "text-[#0B1F4B]"}`}
        >
          StockTrack
        </span>
        {showSubtitle && (
          <span
            className={`text-[11px] md:text-[12px] font-medium leading-tight mt-0.5 tracking-tight ${
              isLight ? "text-blue-200/80" : "text-[#4B5B76]"
            }`}
          >
            Inventory Management System
          </span>
        )}
      </div>
    </div>
  );
}
