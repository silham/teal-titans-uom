import Link from "next/link";

export default function LandingFooter() {
  return (
    <footer className="landing-footer" id="contact">
      <div className="landing-wrap">
        <div className="lfoot-grid">
          <div style={{ maxWidth: "22rem" }}>
            <h4>PharmaLens</h4>
            <p style={{ color: "#9fb0b8", fontSize: "0.88rem", margin: 0 }}>
              A pharmacist-in-the-loop intelligence layer that identifies medication risks before dispensing.
              Team Teal Titans · University of Moratuwa.
            </p>
          </div>
          <div>
            <h4>Product</h4>
            <ul>
              <li><a href="#services">Services</a></li>
              <li><a href="#how">How it works</a></li>
              <li><a href="#principles">Why PharmaLens</a></li>
            </ul>
          </div>
          <div>
            <h4>Get started</h4>
            <ul>
              <li><Link href="/login?audience=patient">I am a patient</Link></li>
              <li><Link href="/login?audience=hcp">I am a HCP</Link></li>
              <li><Link href="/register">Register a pharmacy or clinic</Link></li>
            </ul>
          </div>
        </div>
        <p className="lfoot-note">
          Prototype with synthetic data only. Not for clinical use. A pharmacist makes every decision; the system never dispenses or substitutes.
        </p>
      </div>
    </footer>
  );
}
