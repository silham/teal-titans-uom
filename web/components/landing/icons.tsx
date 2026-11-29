// Simple stroked line icons for the landing page (currentColor, 1.6 stroke).
import type { SVGProps } from "react";

const base = (props: SVGProps<SVGSVGElement>) => ({
  width: 40, height: 40, viewBox: "0 0 24 24", fill: "none",
  stroke: "currentColor", strokeWidth: 1.5, strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  ...props,
});

export function ShieldCheck(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M12 3 4 6v6c0 4.5 3.2 7.3 8 9 4.8-1.7 8-4.5 8-9V6l-8-3Z" /><path d="m9 12 2 2 4-4" /></svg>;
}
export function Pills(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><rect x="3" y="9" width="12" height="6" rx="3" /><path d="M9 9v6" /><circle cx="17" cy="15" r="4" /><path d="m15.5 13.5 3 3" /></svg>;
}
export function Alert(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M12 4 3 19h18L12 4Z" /><path d="M12 10v4" /><path d="M12 17h.01" /></svg>;
}
export function Lock(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><rect x="5" y="10" width="14" height="10" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3" /><path d="M12 14v2" /></svg>;
}
export function Doc(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8l-5-5Z" /><path d="M14 3v5h5" /><path d="M9 13h6M9 17h6" /></svg>;
}
export function Phone(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><rect x="7" y="2" width="10" height="20" rx="2.5" /><path d="M11 18h2" /></svg>;
}
export function Arrow(p: SVGProps<SVGSVGElement>) {
  return <svg {...base({ width: 18, height: 18, ...p })}><path d="M7 17 17 7" /><path d="M8 7h9v9" /></svg>;
}
export function User(p: SVGProps<SVGSVGElement>) {
  return <svg {...base({ width: 20, height: 20, ...p })}><circle cx="12" cy="8" r="4" /><path d="M4 20a8 8 0 0 1 16 0" /></svg>;
}
export function Download(p: SVGProps<SVGSVGElement>) {
  return <svg {...base({ width: 20, height: 20, ...p })}><path d="M12 4v11" /><path d="m7 10 5 5 5-5" /><path d="M5 20h14" /></svg>;
}
export function Android(p: SVGProps<SVGSVGElement>) {
  return <svg {...base({ width: 20, height: 20, ...p })}><path d="M5 16V11a7 7 0 0 1 14 0v5H5Z" /><path d="m7 5 1.5 2.5M17 5l-1.5 2.5" /><path d="M9.5 11h.01M14.5 11h.01" /></svg>;
}
export function Check(p: SVGProps<SVGSVGElement>) {
  return <svg {...base({ width: 16, height: 16, ...p })}><path d="m5 12.5 4.5 4.5L19 7.5" /></svg>;
}
export function Eye(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M2.5 12S6 5 12 5s9.5 7 9.5 7-3.5 7-9.5 7-9.5-7-9.5-7Z" /><circle cx="12" cy="12" r="3" /></svg>;
}
export function Chain(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" /><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" /></svg>;
}
export function List(p: SVGProps<SVGSVGElement>) {
  return <svg {...base(p)}><path d="M9 6h11M9 12h11M9 18h11" /><path d="M4 6h.01M4 12h.01M4 18h.01" /></svg>;
}
