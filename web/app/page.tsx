import CtaBand from "@/components/landing/CtaBand";
import GetTheApps from "@/components/landing/GetTheApps";
import Hero from "@/components/landing/Hero";
import HowItWorks from "@/components/landing/HowItWorks";
import LandingFooter from "@/components/landing/LandingFooter";
import LandingNav from "@/components/landing/LandingNav";
import Principles from "@/components/landing/Principles";
import ServicesGrid from "@/components/landing/ServicesGrid";

export default function LandingPage() {
  return (
    <div className="landing">
      <LandingNav />
      <Hero />
      <ServicesGrid />
      <HowItWorks />
      <GetTheApps />
      <Principles />
      <CtaBand />
      <LandingFooter />
    </div>
  );
}
