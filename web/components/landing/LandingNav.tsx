import Link from "next/link";
import BrandMark from "../BrandMark";
import { User } from "./icons";

const LINKS = [
  { href: "#services", label: "Services" },
  { href: "#how", label: "How it works" },
  { href: "#apps", label: "Apps" },
  { href: "#principles", label: "Why PharmaLens" },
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
          <Link href="/login" className="button lnav-signin">Sign in</Link>
          <Link href="/login" className="icon-btn lnav-signin-icon" aria-label="Sign in"><User aria-hidden /></Link>
          <Link href="/register" className="button primary">
            <span className="lnav-long">Register a pharmacy</span>
            <span className="lnav-short">Register</span>
          </Link>
        </div>
      </div>
    </nav>
  );
}
