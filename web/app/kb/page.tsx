"use client";

import Link from "next/link";
import KbBrowser from "@/components/KbBrowser";
import PageHead from "@/components/PageHead";
import Shell, { useSession } from "@/components/Shell";
import { IconKnowledge } from "@/components/icons";
import { isClinician, isLicensedDoctor } from "@/lib/kb";

function KnowledgeBase() {
  const { user } = useSession();
  if (!isClinician(user)) {
    return <div className="notice warn">The knowledge base is open to doctors and pharmacists whose registration has been verified.</div>;
  }
  const doctor = isLicensedDoctor(user);
  return (
    <div className="stack">
      <PageHead
        icon={<IconKnowledge size={26} />}
        title="Knowledge base"
        subtitle="The medicines, allergy classes and rules screening uses. Flag anything that looks wrong."
        actions={<div className="row">
          <Link className="button" href="/kb/review">{doctor ? "Reviews and suggestions" : "Open suggestions and flags"}</Link>
          {doctor && <Link className="button primary" href="/kb/suggest">Suggest an entry</Link>}
        </div>}
      />
      <KbBrowser base="/kb" />
    </div>
  );
}

export default function Page() {
  return <Shell><KnowledgeBase /></Shell>;
}
