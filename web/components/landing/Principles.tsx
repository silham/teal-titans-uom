import type { JSX } from "react";
import SectionHeading from "./SectionHeading";
import { Chain, Eye, List, Lock } from "./icons";

const PRINCIPLES: { icon: JSX.Element; title: string; text: string }[] = [
  { icon: <Lock />, title: "Your consent, your record", text: "Patients decide who can see their record. Pharmacies and clinics ask first, and access can be stopped at any time." },
  { icon: <Eye />, title: "A pharmacist decides", text: "A pharmacist makes every decision. The system never dispenses, substitutes or approves a medicine on its own." },
  { icon: <Chain />, title: "Every alert has a source", text: "Findings cite the rule and reference they came from, with uncertainty shown." },
  { icon: <List />, title: "Everything is recorded", text: "Reads, confirmations and decisions are kept in an append-only audit trail." },
];

export default function Principles() {
  return (
    <section className="section" id="principles">
      <div className="landing-wrap">
        <SectionHeading eyebrow="Why PharmaLens" title="Built for safe dispensing" />
        <div className="principle-grid">
          {PRINCIPLES.map((p) => (
            <div key={p.title} className="principle">
              <span className="principle-icon" aria-hidden>{p.icon}</span>
              <h3>{p.title}</h3>
              <p>{p.text}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
