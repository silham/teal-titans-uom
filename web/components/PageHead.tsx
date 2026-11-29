import type { ReactNode } from "react";

/** Consistent dashboard page header: icon tile + title + subtitle, with optional right-aligned actions. */
export default function PageHead({ icon, title, subtitle, actions }: {
  icon: ReactNode; title: ReactNode; subtitle?: ReactNode; actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <span className="ph-icon" aria-hidden>{icon}</span>
      <div>
        <h1>{title}</h1>
        {subtitle && <div className="ph-sub">{subtitle}</div>}
      </div>
      {actions && <div className="ph-actions">{actions}</div>}
    </div>
  );
}

/** A summary stat card (value + label + small icon). */
export function Stat({ icon, value, label }: { icon?: ReactNode; value: ReactNode; label: string }) {
  return (
    <div className="stat">
      <div className="stat-top">
        <span className="label" style={{ fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--muted)" }}>{label}</span>
        {icon && <span className="stat-ic" aria-hidden>{icon}</span>}
      </div>
      <div className="value">{value}</div>
    </div>
  );
}
