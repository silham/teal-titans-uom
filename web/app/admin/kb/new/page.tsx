"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import KbDirectForm from "@/components/KbDirectForm";
import Shell from "@/components/Shell";
import { api } from "@/lib/api";
import { KB_KIND, emptyBody } from "@/lib/kb";
import type { KbKind, KbOptions } from "@/lib/types";
import PageHead from "@/components/PageHead";
import { IconKnowledge, IconUpload } from "@/components/icons";

function NewEntry() {
  const router = useRouter();
  const [kind, setKind] = useState<KbKind>("drug");
  const [options, setOptions] = useState<KbOptions | null>(null);
  useEffect(() => { api<KbOptions>("/kb/options").then(setOptions).catch(() => undefined); }, []);

  return (
    <div className="stack">
      <div>
        <p className="small" style={{ margin: 0 }}><Link href="/admin/kb">← Knowledge base</Link></p>
        <PageHead icon={<IconKnowledge size={26} />} title="Add an entry"
          subtitle="This goes into screening as soon as you save it, without peer review. The AI check runs afterwards and flags it if the sources do not support it."
          actions={<Link className="button" href="/admin/kb/import"><IconUpload size={17} /> Import many from CSV</Link>} />
      </div>
      <section className="card stack">
        <div>
          <label htmlFor="new-kind">What are you adding?</label>
          <select id="new-kind" value={kind} style={{ maxWidth: "20rem" }} onChange={(e) => setKind(e.target.value as KbKind)}>
            {(["drug", "allergy_class", "interaction"] as KbKind[]).map((k) => <option key={k} value={k}>{KB_KIND[k]}</option>)}
          </select>
        </div>
        <KbDirectForm key={kind} kind={kind} action="add" initial={emptyBody(kind)} options={options}
          onSaved={(r) => router.push(`/admin/kb/entries/${kind}/${encodeURIComponent(r.key)}`)} />
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell area="admin"><NewEntry /></Shell>;
}
