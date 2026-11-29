import Link from "next/link";
import BrandMark from "../BrandMark";
import { PATIENT_APK, RELEASES, REPO, SCANNER_APK } from "@/lib/apps";

export default function LandingFooter() {
  return (
    <footer className="landing-footer" id="contact">
      <div className="landing-wrap">
        <div className="lfoot-grid">
          <div className="lfoot-about">
            <p className="lfoot-brand"><BrandMark /> PharmaLens</p>
            <p>
              A pharmacist-in-the-loop safety layer that identifies medication risks before dispensing.
              Team Teal Titans · University of Moratuwa.
            </p>
          </div>
          <div>
            <h4>Product</h4>
            <ul>
              <li><a href="#services">What it does</a></li>
              <li><a href="#how">How it works</a></li>
              <li><a href="#principles">Why PharmaLens</a></li>
            </ul>
          </div>
          <div>
            <h4>Apps</h4>
            <ul>
              <li><a href={PATIENT_APK}>Patient app (Android)</a></li>
              <li><a href={SCANNER_APK}>Scanner app (Android)</a></li>
              <li><a href={RELEASES}>All releases</a></li>
            </ul>
          </div>
          <div>
            <h4>Get started</h4>
            <ul>
              <li><Link href="/register">Register a pharmacy or clinic</Link></li>
              <li><Link href="/login?audience=hcp">Sign in: pharmacies and clinics</Link></li>
              <li><Link href="/login?audience=patient">Sign in: patients</Link></li>
              <li><a href={REPO}>Source code on GitHub</a></li>
            </ul>
          </div>
        </div>
        <p className="lfoot-note">
          A pharmacist makes every decision; the system never dispenses or substitutes.
        </p>
      </div>
    </footer>
  );
}
