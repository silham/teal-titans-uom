import Link from "next/link";
import { SeverityBadge } from "../Badges";
import PhoneFrame from "./PhoneFrame";
import { Arrow, Check, Download } from "./icons";

const TRUST = ["Patients consent first", "Every alert cites its source", "Every decision is recorded"];

// The example finding is rule I001 in data/rules/interactions.csv, word for word.
function ExampleReview() {
  return (
    <div className="hero-review" aria-label="Example of a prescription review">
      <div className="hr-head">
        <span className="hr-title">Prescription review</span>
        <span className="pill neutral">Example</span>
      </div>
      <ul className="hr-lines">
        <li>
          <strong>Warfarin 5 mg</strong> <span className="muted">once daily</span>
          <span className="hr-tag">On record</span>
        </li>
        <li>
          <strong>Ibuprofen 400 mg</strong> <span className="muted">three times daily, 5 days</span>
          <span className="hr-tag new">New</span>
        </li>
      </ul>
      <div className="finding major">
        <div className="row" style={{ gap: "0.5rem" }}>
          <SeverityBadge finding={{ disposition: "alert", severity: "major" }} />
          <span className="pill neutral">Interaction</span>
        </div>
        <p className="f-title">Warfarin with ibuprofen</p>
        <dl>
          <dt>Why</dt>
          <dd>Additive bleeding risk plus NSAID GI mucosal injury.</dd>
          <dt>What to do</dt>
          <dd>Avoid if possible; if used, add gastroprotection and monitor INR and for bleeding.</dd>
        </dl>
        <div className="source-line">
          <strong>Source:</strong> openFDA label: warfarin (Drug Interactions) · <strong>Rule:</strong> <span className="mono">I001</span>
        </div>
      </div>
      <div className="hr-actions" aria-hidden>
        <span>Acknowledge</span>
        <span>Override with a reason</span>
        <span>Escalate</span>
      </div>
    </div>
  );
}

export default function Hero() {
  return (
    <section className="hero">
      <div className="hero-copy">
        <p className="hero-eyebrow">Prescription safety for pharmacies and clinics</p>
        <h1 className="display">
          Catch medication risks <strong>before dispensing</strong>
        </h1>
        <p className="hero-lead">
          PharmaLens reads the prescription, checks it against the patient&apos;s allergies, current medicines and
          conditions, and shows each risk with its source. The pharmacist makes every decision.
        </p>
        <div className="hero-actions">
          <Link href="/register" className="button dark big">
            Register a pharmacy or clinic <Arrow aria-hidden />
          </Link>
          <a href="#apps" className="button big">
            <Download aria-hidden /> Get the patient app
          </a>
        </div>
        <ul className="hero-trust">
          {TRUST.map((t) => <li key={t}><Check aria-hidden />{t}</li>)}
        </ul>
      </div>
      <div className="hero-visual">
        <ExampleReview />
        <PhoneFrame src="/apps/patient.jpg" alt="The PharmaLens patient app: you decide who sees your record" className="hero-phone" />
      </div>
    </section>
  );
}
