import React from "react";
import {
  Box,
  Cog,
  BarChart3,
  Users,
  ShieldCheck,
} from "lucide-react";

export default function FeaturesStrip() {
  const features = [
    {
      id: "tracking",
      title: "Real-Time Tracking",
      description:
        "Know what's in stock, what's low, and what's running out — instantly.",
      icon: Box,
      iconColor: "#1D6FF2",
      bgColor: "#E8F2FF",
      hoverBorder: "hover:border-blue-200",
    },
    {
      id: "alerts",
      title: "Automated Alerts",
      description:
        "Get notified about low stock, expiring items, and more.",
      icon: Cog,
      iconColor: "#22C55E",
      bgColor: "#EBF9F1",
      hoverBorder: "hover:border-emerald-200",
    },
    {
      id: "reporting",
      title: "Easy Reporting",
      description:
        "Make smarter decisions with clear and detailed reports.",
      icon: BarChart3,
      iconColor: "#8B5CF6",
      bgColor: "#F3E8FF",
      hoverBorder: "hover:border-purple-200",
    },
    {
      id: "access",
      title: "Multi-User Access",
      description:
        "Collaborate with your team and manage roles.",
      icon: Users,
      iconColor: "#F97316",
      bgColor: "#FFF1E6",
      hoverBorder: "hover:border-orange-200",
    },
    {
      id: "security",
      title: "Secure & Reliable",
      description:
        "Your data is safe with industry-standard security.",
      icon: ShieldCheck,
      iconColor: "#0D9488",
      bgColor: "#E6FAF8",
      hoverBorder: "hover:border-teal-200",
    },
  ];

  return (
    <section id="features" className="relative bg-white pt-6 pb-20 md:pb-28">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        {/* 5 Columns centered grid */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-8 lg:gap-6 items-start text-center">
          {features.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.id}
                className="group flex flex-col items-center p-4 rounded-2xl transition-all duration-300 hover:-translate-y-1"
              >
                {/* Circular tinted icon (~70px) */}
                <div
                  className="w-[72px] h-[72px] rounded-full flex items-center justify-center transition-all duration-300 group-hover:scale-105 group-hover:shadow-lg mb-5"
                  style={{
                    backgroundColor: item.bgColor,
                    boxShadow: `0 8px 20px -4px ${item.iconColor}22`,
                  }}
                >
                  <Icon
                    size={34}
                    style={{ color: item.iconColor }}
                    className="stroke-[2.2] transition-transform duration-300 group-hover:rotate-6"
                  />
                </div>

                {/* Title */}
                <h3 className="text-[#0B1F4B] text-[18px] lg:text-[19px] font-bold tracking-tight mb-2.5 transition-colors group-hover:text-[#1D6FF2]">
                  {item.title}
                </h3>

                {/* 2-3 line description */}
                <p className="text-[#4B5B76] text-[14px] leading-relaxed font-normal max-w-[220px]">
                  {item.description}
                </p>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
