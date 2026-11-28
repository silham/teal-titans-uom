import Link from "next/link";
import BrandMark from "../BrandMark";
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
          <BrandMark />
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
