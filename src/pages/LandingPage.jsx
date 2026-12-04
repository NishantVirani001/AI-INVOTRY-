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
    <div className="min-h-screen bg-[#F7FAFF] font-sans text-[#4B5B76] antialiased selection:bg-[#1D6FF2] selection:text-white">
      {/* 1. Sticky Navbar */}
      <Navbar onGetStarted={handleGetStarted} onLogin={handleLogin} />

      {/* 2. Hero Section with 2 columns & Dashboard Mockup */}
      <Hero
        onGetStarted={handleGetStarted}
        onWatchDemo={() => setDemoOpen(true)}
      />

      {/* 3. Features Strip (5 columns centered) */}
      <FeaturesStrip />

      {/* 4. Why Choose Us Section with divider */}
      <WhyChooseUs onGetStarted={handleGetStarted} />

      {/* 5. Footer */}
      <Footer onGetStarted={handleGetStarted} />

      {/* Interactive Demo Walkthrough Modal */}
      <DemoModal
        isOpen={demoOpen}
        onClose={() => setDemoOpen(false)}
        onGetStarted={handleGetStarted}
      />
    </div>
  );
}
