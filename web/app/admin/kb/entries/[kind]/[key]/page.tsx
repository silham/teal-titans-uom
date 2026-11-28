"use client";

import { useParams } from "next/navigation";
import KbEntryView from "@/components/KbEntryView";
import Shell from "@/components/Shell";
import type { KbAnyKind } from "@/lib/types";

export default function Page() {
  const params = useParams<{ kind: KbAnyKind; key: string }>();
  return <Shell area="admin"><KbEntryView kind={params.kind} entryKey={decodeURIComponent(params.key)} admin /></Shell>;
}
