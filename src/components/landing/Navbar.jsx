import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Menu, X, ArrowRight, LayoutDashboard } from "lucide-react";
import StockTrackLogo from "./StockTrackLogo";
import { useAuth } from "../../context/AuthContext";

export default function Navbar({ onGetStarted, onLogin }) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeLink, setActiveLink] = useState("Home");
  const navigate = useNavigate();
  const { user } = useAuth();

  const navLinks = [
    { name: "Home", href: "#hero" },
    { name: "Features", href: "#features" },
    { name: "Pricing", href: "#pricing" },
    { name: "About", href: "#why-choose-us" },
    { name: "Contact", href: "#contact" },
  ];

  const handleNavClick = (link) => {
    setActiveLink(link.name);
    setMobileMenuOpen(false);

    if (link.href.startsWith("#")) {
      const el = document.querySelector(link.href);
      if (el) {
        el.scrollIntoView({ behavior: "smooth" });
      }
    }
  };

  const handleLoginClick = () => {
    if (user) {
      navigate("/dashboard");
    } else if (onLogin) {
      onLogin();
    } else {
      navigate("/login");
    }
  };

  const handleGetStartedClick = () => {
    if (user) {
      navigate("/dashboard");
    } else if (onGetStarted) {
      onGetStarted();
    } else {
      navigate("/signup");
    }
  };

  return (
    <header className="sticky top-0 z-50 w-full bg-white border-b border-slate-100 shadow-[0_2px_15px_-4px_rgba(29,111,242,0.04)]">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-[88px] flex items-center justify-between">
        {/* Left: Logo */}
        <div className="flex items-center">
          <StockTrackLogo onClick={() => handleNavClick(navLinks[0])} />
        </div>

        {/* Center: Navigation Links (Desktop) */}
        <nav className="hidden md:flex items-center gap-8 lg:gap-10">
          {navLinks.map((link) => {
            const isActive = activeLink === link.name;
            return (
              <a
                key={link.name}
                href={link.href}
                onClick={(e) => {
                  e.preventDefault();
                  handleNavClick(link);
                }}
                className={`relative text-[16px] font-medium transition-colors duration-200 py-1 ${
                  isActive
                    ? "text-[#1D6FF2] font-semibold"
                    : "text-[#4B5B76] hover:text-[#1D6FF2]"
                }`}
              >
                {link.name}
                {isActive && (
                  <span className="absolute bottom-[-4px] left-0 right-0 h-[2.5px] bg-[#1D6FF2] rounded-full transition-all" />
                )}
              </a>
            );
          })}
        </nav>

        {/* Right: Auth Action Buttons (Desktop) */}
        <div className="hidden md:flex items-center gap-3.5">
          <button
            type="button"
            onClick={handleLoginClick}
            className="h-[44px] px-6 rounded-[8px] border border-[#1D6FF2] bg-white text-[#1D6FF2] font-semibold text-[15px] hover:bg-blue-50/70 hover:shadow-sm active:scale-[0.98] transition-all duration-200"
          >
            Login
          </button>
          <button
            type="button"
            onClick={handleGetStartedClick}
            className="h-[44px] px-6 rounded-[8px] bg-[#1D6FF2] text-white font-semibold text-[15px] hover:bg-[#1559C7] hover:shadow-md hover:shadow-blue-500/25 active:scale-[0.98] transition-all duration-200"
          >
            Get Started
          </button>
        </div>

        {/* Mobile menu hamburger button */}
        <div className="flex md:hidden items-center">
          <button
            type="button"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            className="p-2.5 rounded-lg text-[#0B1F4B] hover:bg-slate-100 transition-colors focus:outline-none"
            aria-label="Toggle Navigation Menu"
          >
            {mobileMenuOpen ? <X size={26} /> : <Menu size={26} />}
          </button>
        </div>
      </div>

      {/* Mobile Drawer Dropdown */}
      {mobileMenuOpen && (
        <div className="md:hidden bg-white border-b border-slate-100 px-6 py-5 shadow-xl animate-in slide-in-from-top-2 duration-200">
          <nav className="flex flex-col gap-4">
            {navLinks.map((link) => (
              <a
                key={link.name}
                href={link.href}
                onClick={(e) => {
                  e.preventDefault();
                  handleNavClick(link);
                }}
                className={`text-[17px] font-medium py-2 border-b border-slate-50 ${
                  activeLink === link.name
                    ? "text-[#1D6FF2] font-bold"
                    : "text-[#4B5B76] hover:text-[#1D6FF2]"
                }`}
              >
                {link.name}
              </a>
            ))}
            <div className="pt-3 flex flex-col gap-3">
              <button
                type="button"
                onClick={handleLoginClick}
                className="w-full h-[46px] rounded-[8px] border border-[#1D6FF2] bg-white text-[#1D6FF2] font-semibold text-[15px]"
              >
                Login
              </button>
              <button
                type="button"
                onClick={handleGetStartedClick}
                className="w-full h-[46px] rounded-[8px] bg-[#1D6FF2] text-white font-semibold text-[15px] flex items-center justify-center gap-2 shadow-md shadow-blue-500/20"
              >
                Get Started
                <ArrowRight size={18} />
              </button>
            </div>
          </nav>
        </div>
      )}
    </header>
  );
}
