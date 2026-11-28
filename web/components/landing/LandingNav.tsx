import Link from "next/link";
import { User } from "./icons";

const LINKS = [
  { href: "#services", label: "Services" },
  { href: "#how", label: "How it works" },
  { href: "#principles", label: "Why PharmaLens" },
  { href: "#contact", label: "Contact" },
];

export default function LandingNav() {
  return (
    <nav className="lnav" aria-label="Main">
      <div className="lnav-inner">
        <Link href="/" className="brand">
          <span className="brand-mark" aria-hidden>
            <svg width="17" height="17" viewBox="0 0 16 16"><circle cx="7" cy="7" r="4.2" fill="none" stroke="#fff" strokeWidth="1.8" /><path d="M10.2 10.2 14 14" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /></svg>
          </span>
          PharmaLens
        </Link>
        <div className="lnav-links">
          {LINKS.map((l) => <a key={l.href} href={l.href}>{l.label}</a>)}
        </div>
        <div className="lnav-cta">
          <Link href="/login?audience=patient" className="button accent">I am a patient</Link>
          <Link href="/login?audience=hcp" className="button">I am a HCP</Link>
          <Link href="/login" className="icon-btn" aria-label="Sign in"><User aria-hidden /></Link>
        </div>
      </div>
    </nav>
  );
}
