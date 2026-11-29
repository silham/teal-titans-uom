import SectionHeading from "./SectionHeading";

const PRINCIPLES = [
  { text: "Patients decide who can see their record. Pharmacies and clinics ask first, and access can be stopped at any time.", who: "Your consent, your record", role: "Privacy" },
  { text: "A pharmacist makes every decision. The system never dispenses, substitutes or approves a medicine on its own.", who: "Human-in-the-loop", role: "Core principle" },
  { text: "Every alert is linked to its source. Findings cite the rule and reference they came from, with uncertainty shown.", who: "Evidence-linked", role: "Transparency" },
  { text: "Everything is auditable. Reads, confirmations and decisions are recorded in an append-only trail.", who: "Full audit trail", role: "Accountability" },
];

export default function Principles() {
  return (
    <section className="section" id="principles">
      <div className="landing-wrap">
        <SectionHeading eyebrow="Why PharmaLens" title="Built for safe dispensing" />
        <div className="quote-grid">
          {PRINCIPLES.map((p) => (
            <div key={p.who} className="quote-card">
              <span className="mark" aria-hidden>&ldquo;</span>
              <p>{p.text}</p>
              <div className="who">
                <span className="avatar" aria-hidden>{p.who.charAt(0)}</span>
                <div><strong>{p.who}</strong><div className="muted small">{p.role}</div></div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}
