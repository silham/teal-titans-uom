export default function SectionHeading({ eyebrow, title, align = "center" }: { eyebrow: string; title: string; align?: "center" | "left" }) {
  return (
    <div className={`section-head ${align === "left" ? "left" : ""}`}>
      <p className="eyebrow">{eyebrow}</p>
      <h2 className="display">{title}</h2>
      <div className="section-divider" />
    </div>
  );
}
