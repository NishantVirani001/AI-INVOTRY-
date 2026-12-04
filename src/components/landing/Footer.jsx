import React, { useState } from "react";
import { Link } from "react-router-dom";
import StockTrackLogo from "./StockTrackLogo";
import { Github, Twitter, Linkedin, Mail, ArrowRight, CheckCircle2 } from "lucide-react";

export default function Footer({ onGetStarted }) {
  const [email, setEmail] = useState("");
  const [subscribed, setSubscribed] = useState(false);

  const handleSubscribe = (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    setSubscribed(true);
    setEmail("");
  };

  return (
    <footer id="contact" className="bg-[#0B1F4B] text-white pt-16 pb-12 border-t border-slate-800">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-10 pb-12 border-b border-white/10">
          {/* Col 1 & 2: Brand */}
          <div className="lg:col-span-2">
            <StockTrackLogo variant="light" size="default" />
            <p className="mt-4 text-blue-100/70 text-sm max-w-sm leading-relaxed">
              StockPilot is the all-in-one inventory intelligence platform designed
              to empower modern commerce, warehouses, and fulfillment teams with
              real-time visibility.
            </p>
            <div className="mt-6 flex items-center gap-3">
              <a
                href="#hero"
                className="w-9 h-9 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center text-blue-200 hover:text-white hover:bg-white/10 transition-colors"
                aria-label="Back to top"
              >
                <Github size={18} />
              </a>
              <a
                href="#features"
                className="w-9 h-9 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center text-blue-200 hover:text-white hover:bg-white/10 transition-colors"
                aria-label="Features"
              >
                <Twitter size={18} />
              </a>
              <a
                href="#why-choose-us"
                className="w-9 h-9 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center text-blue-200 hover:text-white hover:bg-white/10 transition-colors"
                aria-label="Solutions"
              >
                <Linkedin size={18} />
              </a>
              <a
                href="mailto:support@stockpilot.io"
                className="w-9 h-9 rounded-lg bg-white/5 border border-white/10 flex items-center justify-center text-blue-200 hover:text-white hover:bg-white/10 transition-colors"
                aria-label="Contact Email"
              >
                <Mail size={18} />
              </a>
            </div>
          </div>

          {/* Col 3: Product Links */}
          <div>
            <h4 className="text-sm font-bold tracking-wider uppercase text-blue-300 mb-4">
              Product
            </h4>
            <ul className="space-y-2.5 text-sm text-blue-100/70">
              <li>
                <a href="#features" className="hover:text-white transition-colors">
                  Real-Time Tracking
                </a>
              </li>
              <li>
                <a href="#features" className="hover:text-white transition-colors">
                  Automated Alerts
                </a>
              </li>
              <li>
                <a href="#features" className="hover:text-white transition-colors">
                  Custom Reporting
                </a>
              </li>
              <li>
                <Link to="/signup" className="hover:text-white transition-colors">
                  Create Free Account
                </Link>
              </li>
              <li>
                <Link to="/login" className="hover:text-white transition-colors">
                  Sign In to Portal
                </Link>
              </li>
            </ul>
          </div>

          {/* Col 4: Solutions */}
          <div>
            <h4 className="text-sm font-bold tracking-wider uppercase text-blue-300 mb-4">
              Solutions
            </h4>
            <ul className="space-y-2.5 text-sm text-blue-100/70">
              <li>
                <a href="#why-choose-us" className="hover:text-white transition-colors">
                  Retail & Omnichannel
                </a>
              </li>
              <li>
                <a href="#why-choose-us" className="hover:text-white transition-colors">
                  Warehouse Fulfillment
                </a>
              </li>
              <li>
                <a href="#why-choose-us" className="hover:text-white transition-colors">
                  Enterprise B2B Wholesale
                </a>
              </li>
              <li>
                <a href="#features" className="hover:text-white transition-colors">
                  Data Security
                </a>
              </li>
              <li>
                <a href="#hero" className="hover:text-white transition-colors">
                  Live Dashboard Overview
                </a>
              </li>
            </ul>
          </div>

          {/* Col 5: Newsletter / Updates */}
          <div>
            <h4 className="text-sm font-bold tracking-wider uppercase text-blue-300 mb-4">
              Stay Informed
            </h4>
            <p className="text-xs text-blue-100/60 leading-relaxed mb-3">
              Subscribe for product announcements, inventory optimization playbooks,
              and industry insights.
            </p>
            {subscribed ? (
              <div className="flex items-center gap-2 rounded-lg border border-emerald-400/30 bg-emerald-500/15 px-3 py-2.5 text-xs text-emerald-200">
                <CheckCircle2 size={15} className="shrink-0 text-emerald-400" />
                <span>Subscribed to StockPilot updates.</span>
              </div>
            ) : (
              <form onSubmit={handleSubscribe} className="space-y-2">
                <input
                  type="email"
                  placeholder="work-email@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="w-full px-3.5 py-2.5 rounded-lg bg-white/10 border border-white/15 text-white placeholder:text-blue-200/50 text-xs focus:outline-none focus:ring-2 focus:ring-[#1D6FF2]"
                />
                <button
                  type="submit"
                  className="w-full h-9 rounded-lg bg-[#1D6FF2] hover:bg-[#1559C7] text-white text-xs font-semibold flex items-center justify-center gap-1.5 transition-colors"
                >
                  <span>Subscribe</span>
                  <ArrowRight size={14} />
                </button>
              </form>
            )}
          </div>
        </div>

        {/* Bottom copyright */}
        <div className="pt-8 flex flex-col sm:flex-row items-center justify-between text-xs text-blue-200/60 gap-4">
          <p>© {new Date().getFullYear()} StockPilot Systems, Inc. All rights reserved.</p>
          <div className="flex items-center gap-6">
            <a href="#features" className="hover:text-white transition-colors">
              Security
            </a>
            <a href="#why-choose-us" className="hover:text-white transition-colors">
              Solutions
            </a>
            {onGetStarted ? (
              <button type="button" onClick={onGetStarted} className="hover:text-white transition-colors">
                Get Started
              </button>
            ) : (
              <Link to="/signup" className="hover:text-white transition-colors">
                Get Started
              </Link>
            )}
          </div>
        </div>
      </div>
    </footer>
  );
}
