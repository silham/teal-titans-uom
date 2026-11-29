// The sidebar and command palette share one description of where a user can go.
import type { ReactElement, SVGProps } from "react";
import {
  IconAccounts, IconAudit, IconKnowledge, IconMonitoring, IconNewRx, IconPatients, IconPhone, IconQueue,
  IconRecord, IconRegistrations, IconRx, IconTeam, IconUpload,
} from "@/components/icons";
import { isClinician } from "./kb";
import type { User } from "./types";

/** Keys of `GET /api/nav/counts`. */
export type BadgeKey = "registrations" | "kb_decide" | "kb_review" | "queue";
export type NavCounts = Partial<Record<BadgeKey, number>>;

export interface NavItem {
  href: string;
  label: string;
  icon: (p: SVGProps<SVGSVGElement> & { size?: number }) => ReactElement;
  /** Other path prefixes that belong to this item, e.g. a detail page under another path. */
  match?: string[];
  badge?: BadgeKey;
}
export interface NavGroup { label: string; items: NavItem[] }

export function navFor(user: User): NavGroup[] {
  if (user.kind === "admin") {
    return [
      { label: "Overview", items: [{ href: "/admin", label: "Registrations", icon: IconRegistrations, badge: "registrations" }] },
      {
        label: "Knowledge", items: [
          { href: "/admin/kb", label: "Knowledge base", icon: IconKnowledge, badge: "kb_decide" },
          { href: "/admin/kb/import", label: "Bulk import", icon: IconUpload },
        ],
      },
      { label: "People", items: [{ href: "/admin/accounts", label: "Accounts", icon: IconAccounts }] },
      {
        label: "Oversight", items: [
          { href: "/admin/monitoring", label: "Monitoring", icon: IconMonitoring },
          { href: "/admin/audit", label: "Audit log", icon: IconAudit },
        ],
      },
    ];
  }
  if (user.kind === "patient") return [{ label: "", items: [{ href: "/me", label: "My record", icon: IconRecord }] }];

  const verified = user.organisation?.status === "verified";
  const pharmacy = user.organisation?.kind === "pharmacy";
  const has = (...roles: string[]) => roles.some((r) => user.roles.includes(r));
  const work: NavItem[] = [];
  if (verified && pharmacy) {
    work.push({ href: "/queue", label: "Queue", icon: IconQueue, match: ["/rx"], badge: "queue" });
    work.push({ href: "/new", label: "New prescription", icon: IconNewRx });
    if (has("staff", "pharmacist")) work.push({ href: "/phones", label: "Phones", icon: IconPhone });
  }
  if (verified && !pharmacy && has("doctor")) work.push({ href: "/erx", label: "Prescriptions", icon: IconRx });
  const groups: NavGroup[] = [
    { label: "Work", items: work },
    { label: "Patients", items: verified ? [{ href: "/records", label: "Patients", icon: IconPatients }] : [] },
    { label: "Knowledge", items: isClinician(user) ? [{ href: "/kb", label: "Knowledge base", icon: IconKnowledge, badge: "kb_review" }] : [] },
    {
      label: "Organisation", items: [
        ...(has("owner") ? [{ href: "/team", label: "Team", icon: IconTeam }] : []),
        ...(verified && pharmacy && has("pharmacist") ? [{ href: "/audit", label: "Audit log", icon: IconAudit }] : []),
      ],
    },
  ];
  return groups.filter((g) => g.items.length > 0);
}

/** The item the current path belongs to: the longest matching prefix wins, so "/admin/kb/import" is not also
 * "/admin/kb", and "/admin" is only itself. */
export function activeHref(groups: NavGroup[], pathname: string): string | null {
  let best: { href: string; length: number } | null = null;
  for (const item of groups.flatMap((g) => g.items)) {
    for (const prefix of [item.href, ...(item.match ?? [])]) {
      const hit = pathname === prefix || (prefix !== "/admin" && pathname.startsWith(prefix + "/"));
      if (hit && (!best || prefix.length > best.length)) best = { href: item.href, length: prefix.length };
    }
  }
  return best?.href ?? null;
}

export function homeFor(user: User): string {
  if (user.kind === "admin") return "/admin";
  if (user.kind === "patient") return "/me";
  if (user.organisation?.status !== "verified") return "/team";
  return user.organisation.kind === "clinic" ? "/records" : "/queue";
}

const ROLE_LABEL: Record<string, string> = {
  admin: "Administrator", patient: "Patient", staff: "Counter staff", pharmacist: "Pharmacist", doctor: "Doctor",
  owner: "Owner", member: "Member",
};
export const roleLabel = (role: string) => ROLE_LABEL[role] ?? role;
