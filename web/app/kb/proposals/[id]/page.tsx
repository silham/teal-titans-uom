"use client";

import { useParams } from "next/navigation";
import KbProposalView from "@/components/KbProposalView";
import Shell, { useSession } from "@/components/Shell";
import { isLicensedDoctor } from "@/lib/kb";

function Proposal({ id }: { id: string }) {
  const { user } = useSession();
  return <KbProposalView id={id} doctor={isLicensedDoctor(user)} />;
}

export default function Page() {
  const params = useParams<{ id: string }>();
  return <Shell><Proposal id={params.id} /></Shell>;
}
