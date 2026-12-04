import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import Navbar from "../components/landing/Navbar";
import Hero from "../components/landing/Hero";
import FeaturesStrip from "../components/landing/FeaturesStrip";
import WhyChooseUs from "../components/landing/WhyChooseUs";
import Footer from "../components/landing/Footer";
import DemoModal from "../components/landing/DemoModal";

export default function LandingPage() {
  const [demoOpen, setDemoOpen] = useState(false);
  const navigate = useNavigate();

  const handleGetStarted = () => {
    navigate("/signup");
  };

  const handleLogin = () => {
    navigate("/login");
  };

  return (
    <div className="min-h-screen bg-[#F7FAFF] font-sans text-[#0B1F4B] antialiased selection:bg-[#1D6FF2] selection:text-white dark:bg-[#0B1120] dark:text-slate-100 transition-colors duration-200">
      {/* 1. Unified Sticky Topbar Navigation */}
      <Navbar onGetStarted={handleGetStarted} onLogin={handleLogin} />

      {/* 2. Hero & Clean Interactive Workspace Preview */}
      <Hero
        onGetStarted={handleGetStarted}
        onWatchDemo={() => setDemoOpen(true)}
      />

      {/* 3. Platform Capabilities Grid (.panel Cards) */}
      <FeaturesStrip />

      {/* 4. Role & Operations Workflows */}
      <WhyChooseUs onGetStarted={handleGetStarted} />

      {/* 5. Navy Footer */}
      <Footer onGetStarted={handleGetStarted} />

      {/* Interactive Product Walkthrough Modal */}
      <DemoModal
        isOpen={demoOpen}
        onClose={() => setDemoOpen(false)}
        onGetStarted={handleGetStarted}
      />
    </div>
  );
}
