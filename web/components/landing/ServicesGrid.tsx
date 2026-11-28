import Link from "next/link";
import SectionHeading from "./SectionHeading";
import { Alert, Arrow, Doc, Lock, Phone, Pills, ShieldCheck } from "./icons";
import type { JSX } from "react";

type Service = { icon: JSX.Element; title: string; body: string; href: string };

const SERVICES: Service[] = [
  { icon: <ShieldCheck />, title: "Prescription risk screening", body: "Every order is checked against deterministic clinical rules before dispensing — the rules decide, not the model.", href: "/login?audience=hcp" },
  { icon: <Pills />, title: "Drug-interaction checks", body: "Concurrent medicines are screened for documented interactions, each alert linked to its source.", href: "/login?audience=hcp" },
  { icon: <Alert />, title: "Allergy-conflict alerts", body: "Prescribed ingredients are matched against recorded allergies and cross-reactive classes.", href: "/login?audience=hcp" },
  { icon: <Lock />, title: "Patient consent & records", body: "Patients decide who sees their record and for how long. Every read and change is audited.", href: "/login?audience=patient" },
  { icon: <Doc />, title: "E-prescriptions", body: "Doctors sign prescriptions; patients carry a one-time code; pharmacies fill it once, safely.", href: "/login?audience=hcp" },
  { icon: <Phone />, title: "Pharmacy scanner app", body: "Pair a phone at the counter to capture prescription images and patient codes straight into a review.", href: "/login?audience=hcp" },
];

export default function ServicesGrid() {
  return (
    <section className="section" id="services">
      <div className="landing-wrap">
        <SectionHeading eyebrow="Our service" title="Explore what PharmaLens does" />
        <div className="feature-grid">
          {SERVICES.map((s) => (
            <Link key={s.title} href={s.href} className="notch-card">
              <span className="n-icon">{s.icon}</span>
              <h3>{s.title}</h3>
              <div className="n-line" />
              <p>{s.body}</p>
              <span className="arrow-btn" aria-hidden><Arrow /></span>
            </Link>
          ))}
        </div>
      </div>
    </section>
  );
}
