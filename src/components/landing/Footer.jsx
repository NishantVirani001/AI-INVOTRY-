import React, { useState } from "react";
import { Link } from "react-router-dom";
import StockTrackLogo from "./StockTrackLogo";
import Button from "../common/Button";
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
    <footer id="contact" className="border-t border-slate-800 bg-[#0F2244] pt-14 pb-10 text-white">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="grid grid-cols-1 gap-10 border-b border-white/10 pb-10 md:grid-cols-2 lg:grid-cols-5">
          {/* Brand Column matching Sidebar.jsx */}
          <div className="lg:col-span-2">
            <StockTrackLogo variant="light" size="default" />
            <p className="mt-4 max-w-sm text-sm leading-relaxed text-slate-300/80">
              StockTrack unifies warehouse inventory, multi-role operations, billing ledger
              telemetry, and autonomous AI procurement in one system.
            </p>
            <div className="mt-5 flex items-center gap-2.5">
              <a
                href="#hero"
                className="flex h-9 w-9 items-center justify-center rounded-[8px] border border-white/10 bg-white/5 text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
                aria-label="Back to top"
              >
                <Github size={16} />
              </a>
              <a
                href="#features"
                className="flex h-9 w-9 items-center justify-center rounded-[8px] border border-white/10 bg-white/5 text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
                aria-label="Features"
              >
                <Twitter size={16} />
              </a>
              <a
                href="#why-choose-us"
                className="flex h-9 w-9 items-center justify-center rounded-[8px] border border-white/10 bg-white/5 text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
                aria-label="Workflows"
              >
                <Linkedin size={16} />
              </a>
              <a
                href="mailto:support@stockpilot.io"
                className="flex h-9 w-9 items-center justify-center rounded-[8px] border border-white/10 bg-white/5 text-slate-300 hover:bg-white/10 hover:text-white transition-colors"
                aria-label="Contact Email"
              >
                <Mail size={16} />
              </a>
            </div>
          </div>

          {/* Product */}
          <div>
            <h4 className="mb-4 text-xs font-bold uppercase tracking-wider text-blue-300">
              Modules
            </h4>
            <ul className="space-y-2.5 text-sm text-slate-300/80">
              <li><a href="#features" className="hover:text-white transition-colors">Inventory Telemetry</a></li>
              <li><a href="#features" className="hover:text-white transition-colors">ML Demand &amp; ROP</a></li>
              <li><a href="#features" className="hover:text-white transition-colors">Billing &amp; Cash Ledger</a></li>
              <li><Link to="/signup" className="hover:text-white transition-colors">Create Account</Link></li>
              <li><Link to="/login" className="hover:text-white transition-colors">Sign In</Link></li>
            </ul>
          </div>

          {/* Workflows */}
          <div>
            <h4 className="mb-4 text-xs font-bold uppercase tracking-wider text-blue-300">
              Portals
            </h4>
            <ul className="space-y-2.5 text-sm text-slate-300/80">
              <li><a href="#why-choose-us" className="hover:text-white transition-colors">Admin &amp; Finance</a></li>
              <li><a href="#why-choose-us" className="hover:text-white transition-colors">Warehouse Manager</a></li>
              <li><a href="#why-choose-us" className="hover:text-white transition-colors">Customer Store Portal</a></li>
              <li><a href="#hero" className="hover:text-white transition-colors">Live Preview</a></li>
            </ul>
          </div>

          {/* Newsletter */}
          <div>
            <h4 className="mb-4 text-xs font-bold uppercase tracking-wider text-blue-300">
              Updates
            </h4>
            <p className="mb-3 text-xs leading-relaxed text-slate-300/75">
              Release notes and operational playbooks delivered to your inbox.
            </p>
            {subscribed ? (
              <div className="flex items-center gap-2 rounded-[8px] border border-emerald-400/30 bg-emerald-500/15 px-3 py-2.5 text-xs text-emerald-200">
                <CheckCircle2 size={15} className="shrink-0 text-emerald-400" />
                <span>Subscribed to StockTrack updates.</span>
              </div>
            ) : (
              <form onSubmit={handleSubscribe} className="space-y-2">
                <input
                  type="email"
                  placeholder="work-email@company.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="w-full rounded-[8px] border border-white/15 bg-white/10 px-3.5 py-2 text-xs text-white placeholder:text-slate-300/60 focus:border-[#1D6FF2] focus:outline-none"
                />
                <Button type="submit" size="sm" variant="primary" className="w-full">
                  <span>Subscribe</span>
                  <ArrowRight size={14} />
                </Button>
              </form>
            )}
          </div>
        </div>

        <div className="flex flex-col items-center justify-between gap-4 pt-6 text-xs text-slate-300/70 sm:flex-row">
          <p>© {new Date().getFullYear()} StockTrack Systems. All rights reserved.</p>
          <div className="flex items-center gap-6">
            <a href="#features" className="hover:text-white transition-colors">Security</a>
            <a href="#why-choose-us" className="hover:text-white transition-colors">Workflows</a>
            {onGetStarted ? (
              <button type="button" onClick={onGetStarted} className="hover:text-white transition-colors">
                Get Started
              </button>
            ) : (
              <Link to="/signup" className="hover:text-white transition-colors">Get Started</Link>
            )}
          </div>
        </div>
      </div>
    </footer>
  );
}
