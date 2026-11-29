import type { Finding } from "@/lib/types";
import { SeverityBadge, severityKey } from "./Badges";
import FindingFlags from "./FindingFlags";

interface ImageInfo { src: string; width: number; height: number }

// Shows only the region of the prescription that a finding refers to.
export function CroppedRegion({ image, bbox, maxWidth = 440 }: { image: ImageInfo; bbox: number[]; maxWidth?: number }) {
  const [x1, y1, x2, y2] = bbox;
  const boxWidth = Math.max(1, x2 - x1);
  const boxHeight = Math.max(1, y2 - y1);
  const scale = Math.min(1, maxWidth / boxWidth);
  // Sized in percentages so the crop shrinks with a narrow screen instead of overflowing it.
  return (
    <div className="crop" style={{ width: `min(100%, ${boxWidth * scale}px)`, aspectRatio: `${boxWidth} / ${boxHeight}` }}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={image.src}
        alt="The part of the prescription this finding refers to"
        style={{ width: `${(image.width / boxWidth) * 100}%`, left: `${(-x1 / boxWidth) * 100}%`, top: `${(-y1 / boxHeight) * 100}%` }}
      />
    </div>
  );
}

const TYPE_LABEL: Record<string, string> = {
  allergy: "Allergy",
  contraindication: "Condition caution",
  interaction: "Interaction",
  dose: "Dose check",
  duplicate: "Duplicate therapy",
  missing_context: "Missing information",
};

const RESOLUTION: Record<string, string> = {
  acknowledged: "Acknowledged by the pharmacist",
  overridden: "Overridden by the pharmacist",
  escalated: "Escalated to the prescriber",
};

export default function FindingCard({ finding, image, overrideReasons }: {
  finding: Finding; image: ImageInfo | null; overrideReasons?: Record<string, string>;
}) {
  const key = severityKey(finding);
  const types = (finding.types?.length ? finding.types : [finding.type]).map((t) => TYPE_LABEL[t] ?? t).join(" + ");
  return (
    <article className={`finding ${key}`} aria-label={`${types}: ${finding.what}`}>
      <div className="row" style={{ gap: "0.5rem" }}>
        <SeverityBadge finding={finding} />
        <span className="pill neutral">{types}</span>
      </div>
      {/* Fixed order on every alert: what, why, what to do. */}
      <h4>{finding.what}</h4>
      <dl>
        <dt>Why</dt>
        <dd>{finding.why}</dd>
        <dt>What to do</dt>
        <dd>{finding.action}</dd>
      </dl>
      {finding.uncertainty.map((note) => (
        <div className="uncertainty" key={note}><strong>Uncertain:</strong> {note}</div>
      ))}
      <div className="evidence">
        {finding.evidence.filter((e) => e.kind !== "rule").map((e) => (
          <div className="evidence-item" key={`${e.kind}:${e.ref}`}>
            <span className="evidence-tag">{e.kind === "prescription_line" ? "Prescription" : "Patient record"}</span>
            <div>
              {e.kind === "prescription_line" && e.bbox && image && <CroppedRegion image={image} bbox={e.bbox} />}
              <div>{e.text}</div>
              {e.raw_text && <div className="muted small">As written: <span className="mono">{e.raw_text}</span></div>}
            </div>
          </div>
        ))}
      </div>
      <div className="source-line">
        <strong>Source:</strong> {finding.sources.join("; ")} · <strong>Rule:</strong>{" "}
        <span className="mono">{finding.rule_refs.join(", ")}</span>
      </div>
      <FindingFlags refs={finding.rule_refs} />
      {finding.resolution && (
        <div className="resolution">
          {RESOLUTION[finding.resolution]}
          {finding.override_reason && <> — {overrideReasons?.[finding.override_reason] ?? finding.override_reason}</>}
          {finding.override_note && <span className="muted"> ({finding.override_note})</span>}
        </div>
      )}
    </article>
  );
}
