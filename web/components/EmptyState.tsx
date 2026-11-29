import type { ReactNode } from "react";
import { IconInbox } from "@/components/icons";

/** What a list shows when it has nothing in it. */
export function EmptyState({ icon, title, hint, action }: { icon?: ReactNode; title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <span className="empty-icon" aria-hidden>{icon ?? <IconInbox size={22} />}</span>
      <strong>{title}</strong>
      {hint && <p className="muted small">{hint}</p>}
      {action}
    </div>
  );
}

export function EmptyRow({ cols, ...props }: { cols: number } & Parameters<typeof EmptyState>[0]) {
  return <tr className="empty-row"><td colSpan={cols}><EmptyState {...props} /></td></tr>;
}
