"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Arrow } from "./icons";

const SLIDES = [
  { eyebrow: "Prescription safety", lead: "Catch risks", rest: "before dispensing" },
  { eyebrow: "Pharmacist-in-the-loop", lead: "Evidence-linked", rest: "safety alerts" },
  { eyebrow: "Agentic AI workflow", lead: "Read, reconcile,", rest: "screen & review" },
];

export default function Hero() {
  const [i, setI] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setI((n) => (n + 1) % SLIDES.length), 5000);
    return () => clearInterval(t);
  }, []);
  const s = SLIDES[i];
  return (
    <section className="hero" aria-roledescription="carousel">
      <div className="hero-bg" style={{ backgroundImage: "radial-gradient(1200px 500px at 15% 20%, rgba(255,255,255,0.55), transparent), radial-gradient(900px 500px at 90% 90%, rgba(15,118,110,0.25), transparent)" }} aria-hidden />
      <div className="hero-tint" aria-hidden />
      <div className="hero-inner">
        <p className="hero-eyebrow">{s.eyebrow}</p>
        <h1 className="display">
          {s.lead} <strong>{s.rest}</strong>
        </h1>
        <Link href="/login" className="button dark" style={{ padding: "0.8rem 1.5rem", fontSize: "1rem" }}>
          Get started <Arrow aria-hidden />
        </Link>
        <div className="carousel-dots" role="tablist" aria-label="Slides">
          {SLIDES.map((_, n) => (
            <button key={n} className={n === i ? "on" : ""} aria-label={`Slide ${n + 1}`} aria-selected={n === i} role="tab" onClick={() => setI(n)} />
          ))}
        </div>
      </div>
    </section>
  );
}
