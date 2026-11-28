"use client";

import { useEffect, useState } from "react";
import FlagButton from "@/components/FlagButton";
import { useSession } from "@/components/Shell";
import { api } from "@/lib/api";
import { isClinician, ruleTarget } from "@/lib/kb";
import type { KbAnyKind } from "@/lib/types";

type Target = { kind: KbAnyKind; key: string };

// One request serves every finding on a page; it is repeated after half a minute.
let cached: { at: number; request: Promise<Target[]> } | null = null;

function flaggedTargets(): Promise<Target[]> {
  if (!cached || Date.now() - cached.at > 30_000) {
    cached = { at: Date.now(), request: api<Target[]>("/kb/flag-targets").catch(() => []) };
  }
  return cached.request;
}

/** Under a finding: whether a rule it rests on is flagged, and a way for a clinician to flag it. */
export default function FindingFlags({ refs }: { refs: string[] }) {
  const { user } = useSession();
  const [flagged, setFlagged] = useState<Target[]>([]);
  const targets = refs.map(ruleTarget).filter((t): t is Target => t !== null);
  const member = user.kind === "professional" && user.organisation?.status === "verified";

  useEffect(() => {
    let current = true;
    if (member) flaggedTargets().then((rows) => { if (current) setFlagged(rows); });
    return () => { current = false; };
  }, [member]);

  if (targets.length === 0) return null;
  const underReview = targets.filter((t) => flagged.some((f) => f.kind === t.kind && f.key === t.key));
  return (
    <div className="row" style={{ marginTop: "0.5rem" }}>
      {underReview.length > 0 && <span className="pill moderate">Rule flagged, under review: {underReview.map((t) => t.key).join(", ")}</span>}
      {isClinician(user) && targets.map((t) => (
        <FlagButton key={`${t.kind}:${t.key}`} target={{ target_type: "entry", ...t }}
          label={targets.length > 1 ? `Flag rule ${t.key}` : "Flag this rule"} onRaised={() => { cached = null; }} />
      ))}
    </div>
  );
}
