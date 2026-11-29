import SectionHeading from "./SectionHeading";

const STAGES = [
  { n: 1, title: "Capture", body: "Read the prescription from an image or typed entry; uncertain text is flagged for a human.", agent: "Prescription Understanding" },
  { n: 2, title: "Reconcile", body: "Match each medicine to the curated catalogue — exact, similar spelling, or unresolved.", agent: "Medication Identity" },
  { n: 3, title: "Contextualize", body: "Read allergies, current medicines and conditions through the consent gate; ask for what is missing.", agent: "Patient Context" },
  { n: 4, title: "Screen", body: "Apply interaction, allergy, duplicate and missing-context rules to raise prioritized alerts.", agent: "Clinical Evidence" },
  { n: 5, title: "Review", body: "A pharmacist approves, overrides with a reason, or escalates. Every step is recorded.", agent: "Review Orchestrator" },
];

export default function HowItWorks() {
  return (
    <section className="section tinted" id="how">
      <div className="landing-wrap">
        <SectionHeading eyebrow="How it works" title="Five stages, one guided review" />
        <ol className="steps">
          {STAGES.map((s) => (
            <li key={s.n} className="step">
              <span className="step-n" aria-hidden>{s.n}</span>
              <h3>{s.title}</h3>
              <p>{s.body}</p>
              <span className="step-agent">{s.agent}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
