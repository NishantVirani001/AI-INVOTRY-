import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Menu, X, Sun, Moon, LayoutDashboard } from "lucide-react";
import StockTrackLogo from "./StockTrackLogo";
import Button from "../common/Button";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";

export default function Navbar({ onGetStarted, onLogin }) {
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeLink, setActiveLink] = useState("Home");
  const navigate = useNavigate();
  const { user } = useAuth();
  const { theme, toggleTheme } = useTheme();

  const navLinks = [
    { name: "Home", href: "#hero" },
    { name: "Features", href: "#features" },
    { name: "Workflows", href: "#why-choose-us" },
    { name: "Contact", href: "#contact" },
  ];

  const handleNavClick = (link) => {
    setActiveLink(link.name);
    setMobileMenuOpen(false);
    if (link.href.startsWith("#")) {
      const el = document.querySelector(link.href);
      if (el) el.scrollIntoView({ behavior: "smooth" });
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
    <header className="sticky top-0 z-30 w-full border-b border-blue-100/80 bg-white/95 backdrop-blur dark:border-slate-800 dark:bg-[#0F172A]/95">
      <div className="mx-auto flex h-[64px] max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Left: Logo matching internal pages */}
        <StockTrackLogo
          variant={theme === "dark" ? "light" : "dark"}
          onClick={() => handleNavClick(navLinks[0])}
        />

        {/* Center: Navigation Links */}
        <nav className="hidden md:flex items-center gap-7">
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
                className={`relative rounded-[8px] px-2.5 py-1.5 text-sm font-semibold transition-colors ${
                  isActive
                    ? "text-[#1D6FF2] bg-[#E8F2FF]/70 dark:bg-blue-500/15 dark:text-blue-400"
                    : "text-[#4B5B76] hover:text-[#0B1F4B] dark:text-slate-300 dark:hover:text-white"
                }`}
              >
                {link.name}
              </a>
            );
          })}
        </nav>

        {/* Right: Theme Toggle + Actions matching Topbar */}
        <div className="hidden md:flex items-center gap-2.5">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark mode"
            className="rounded-[8px] p-2 text-[#4B5B76] hover:bg-blue-50 hover:text-[#1D6FF2] dark:text-slate-300 dark:hover:bg-slate-800 transition-colors"
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>

          {user ? (
            <Button variant="primary" icon={LayoutDashboard} onClick={() => navigate("/dashboard")}>
              Open Workspace
            </Button>
          ) : (
            <>
              <Button variant="outline" onClick={handleLoginClick}>
                Login
              </Button>
              <Button variant="primary" onClick={handleGetStartedClick}>
                Get Started
              </Button>
            </>
          )}
        </div>

        {/* Mobile actions */}
        <div className="flex md:hidden items-center gap-1.5">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark mode"
            className="rounded-[8px] p-2 text-[#4B5B76] hover:bg-blue-50 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}
          </button>
          <button
            type="button"
            onClick={() => setMobileMenuOpen((v) => !v)}
            className="rounded-[8px] p-2 text-[#0B1F4B] hover:bg-blue-50 dark:text-slate-200 dark:hover:bg-slate-800"
            aria-label="Toggle Navigation Menu"
          >
            {mobileMenuOpen ? <X size={22} /> : <Menu size={22} />}
          </button>
        </div>
      </div>

      {/* Mobile Dropdown */}
      {mobileMenuOpen && (
        <div className="border-t border-blue-100/80 bg-white px-4 py-4 space-y-2 md:hidden dark:border-slate-800 dark:bg-[#0F172A]">
          {navLinks.map((link) => (
            <a
              key={link.name}
              href={link.href}
              onClick={(e) => {
                e.preventDefault();
                handleNavClick(link);
              }}
              className={`block rounded-[8px] px-3 py-2 text-sm font-semibold ${
                activeLink === link.name
                  ? "bg-[#E8F2FF] text-[#1D6FF2] dark:bg-blue-500/15 dark:text-blue-400"
                  : "text-[#4B5B76] dark:text-slate-300"
              }`}
            >
              {link.name}
            </a>
          ))}
          <div className="pt-2 grid grid-cols-2 gap-2">
            <Button variant="outline" onClick={handleLoginClick}>
              Login
            </Button>
            <Button variant="primary" onClick={handleGetStartedClick}>
              Get Started
            </Button>
          </div>
        </div>
      )}
    </header>
  );
}
