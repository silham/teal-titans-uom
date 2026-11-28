"use client";

import { useParams } from "next/navigation";
import KbEntryView from "@/components/KbEntryView";
import Shell, { useSession } from "@/components/Shell";
import { isLicensedDoctor } from "@/lib/kb";
import type { KbAnyKind } from "@/lib/types";

function Entry({ kind, entryKey }: { kind: KbAnyKind; entryKey: string }) {
  const { user } = useSession();
  return <KbEntryView kind={kind} entryKey={entryKey} canSuggest={isLicensedDoctor(user)} />;
}

export default function Page() {
  const params = useParams<{ kind: KbAnyKind; key: string }>();
  return <Shell><Entry kind={params.kind} entryKey={decodeURIComponent(params.key)} /></Shell>;
}
