import React from "react";
import { Boxes, Sparkles, Receipt, Bot, Users } from "lucide-react";

export default function FeaturesStrip() {
  const features = [
    {
      id: "tracking",
      title: "Real-Time Stock",
      description:
        "Live inventory levels, expiry alerts, barcode scanning, and instant order allocation.",
      icon: Boxes,
      pillClass: "bg-[#E8F2FF] text-[#1D6FF2] dark:bg-blue-500/15 dark:text-blue-400",
    },
    {
      id: "forecasting",
      title: "ML Forecasting & ROP",
      description:
        "14-day demand confidence bands (p10–p90), dynamic reorder points, and dead-stock alerts.",
      icon: Sparkles,
      pillClass: "bg-[#F3E8FF] text-[#8B5CF6] dark:bg-purple-500/15 dark:text-purple-400",
    },
    {
      id: "billing",
      title: "Unified Billing Ledger",
      description:
        "Track Customer Receivables (Money In), Supplier Payables (Money Out), and itemized receipts.",
      icon: Receipt,
      pillClass: "bg-[#EBF9F1] text-[#22C55E] dark:bg-emerald-500/15 dark:text-emerald-400",
    },
    {
      id: "agent",
      title: "AI Reorder Agent",
      description:
        "Automatically detects low stock, drafts Supplier Bills, and routes payments for Admin approval.",
      icon: Bot,
      pillClass: "bg-[#FFF7ED] text-[#F59E0B] dark:bg-amber-500/15 dark:text-amber-400",
    },
    {
      id: "roles",
      title: "Multi-Role Portals",
      description:
        "Dedicated interfaces and permissions for Admins, Warehouse Managers, Staff, and Customers.",
      icon: Users,
      pillClass: "bg-[#E6FAF8] text-[#0D9488] dark:bg-teal-500/15 dark:text-teal-400",
    },
  ];

  return (
    <section
      id="features"
      className="border-b border-blue-100/80 bg-white py-14 md:py-20 dark:border-slate-800 dark:bg-[#0F172A]"
    >
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="mb-10 text-center max-w-2xl mx-auto">
          <p className="mb-1 text-[11px] font-bold uppercase tracking-[0.14em] text-[#1D6FF2]">
            Platform Modules
          </p>
          <h2 className="font-sans text-2xl sm:text-3xl font-extrabold tracking-tight text-[#0B1F4B] dark:text-slate-100">
            Every workflow unified in one system
          </h2>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {features.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.id}
                className="panel flex flex-col justify-between p-5 hover:-translate-y-0.5 hover:shadow-card transition-all duration-200"
              >
                <div>
                  <div className={`mb-4 inline-flex rounded-[10px] p-2.5 ${item.pillClass}`}>
                    <Icon size={20} />
                  </div>
                  <h3 className="font-sans text-base font-bold tracking-tight text-[#0B1F4B] dark:text-slate-100">
                    {item.title}
                  </h3>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#4B5B76] dark:text-slate-400">
                    {item.description}
                  </p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
