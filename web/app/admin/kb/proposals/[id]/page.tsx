"use client";

import { useParams } from "next/navigation";
import KbProposalView from "@/components/KbProposalView";
import Shell from "@/components/Shell";

export default function Page() {
  const params = useParams<{ id: string }>();
  return <Shell area="admin"><KbProposalView id={params.id} admin /></Shell>;
}
