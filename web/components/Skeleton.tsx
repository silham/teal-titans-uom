// Placeholders shown while a page's data loads. The shimmer blocks are decorative; the container carries
// aria-busy and a screen-reader label.
import type { CSSProperties } from "react";

export function Skeleton({ width = "100%", height = "0.9em", radius, style }: {
  width?: number | string; height?: number | string; radius?: number | string; style?: CSSProperties;
}) {
  return <span className="sk" aria-hidden style={{ width, height, borderRadius: radius, ...style }} />;
}

const WIDTHS = ["92%", "76%", "84%", "60%", "70%"];

export function SkeletonText({ lines = 3 }: { lines?: number }) {
  return (
    <span className="sk-lines" aria-hidden>
      {Array.from({ length: lines }, (_, i) => <Skeleton key={i} width={WIDTHS[i % WIDTHS.length]} />)}
    </span>
  );
}

/** Rows for an existing <tbody>. */
export function SkeletonTableRows({ cols, rows = 5 }: { cols: number; rows?: number }) {
  return (
    <>
      {Array.from({ length: rows }, (_, row) => (
        <tr key={row} className="sk-row">
          {Array.from({ length: cols }, (_, col) => (
            <td key={col}>
              {row === 0 && col === 0 && <span className="sr-only">Loading…</span>}
              <Skeleton width={WIDTHS[(row + col * 2) % WIDTHS.length]} />
              {col === 0 && <Skeleton width="45%" height="0.7em" style={{ marginTop: "0.45rem" }} />}
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}

export function SkeletonStatGrid({ n, className = "stat-row" }: { n: number; className?: "stat-row" | "stat-grid" }) {
  return (
    <div className={className} aria-busy="true">
      {Array.from({ length: n }, (_, i) => (
        <div className="stat" key={i}>
          <Skeleton width="3rem" height="1.7rem" />
          <Skeleton width="70%" height="0.75rem" style={{ marginTop: "0.6rem" }} />
        </div>
      ))}
    </div>
  );
}

export function SkeletonCard({ lines = 3, title = true }: { lines?: number; title?: boolean }) {
  return (
    <div className="card stack" aria-busy="true">
      <span className="sr-only">Loading…</span>
      {title && <Skeleton width="40%" height="1.1rem" />}
      <SkeletonText lines={lines} />
    </div>
  );
}

export function SkeletonHead() {
  return (
    <div className="page-head" aria-hidden>
      <Skeleton width={54} height={54} radius={16} style={{ flex: "none" }} />
      <div style={{ flex: "1 1 auto" }}>
        <Skeleton width="min(18rem, 70%)" height="1.6rem" />
        <Skeleton width="min(32rem, 90%)" style={{ marginTop: "0.6rem" }} />
      </div>
    </div>
  );
}

/** A whole page: header, optional stat row and cards. `detail` is the two-column layout of a record view. */
export function PageSkeleton({ stats = 0, cards = 2, detail = false }: { stats?: number; cards?: number; detail?: boolean }) {
  const blocks = Array.from({ length: cards }, (_, i) => <SkeletonCard key={i} lines={i % 2 ? 4 : 3} />);
  return (
    <div className="stack" aria-busy="true">
      <span className="sr-only" role="status">Loading…</span>
      <SkeletonHead />
      {stats > 0 && <SkeletonStatGrid n={stats} />}
      {detail ? <div className="split"><SkeletonCard lines={7} /><div className="stack">{blocks}</div></div> : blocks}
    </div>
  );
}
