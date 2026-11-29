import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PharmaLens — Prescription safety, before dispensing",
  description: "Prescription safety review for pharmacies and clinics, with the pharmacist making every decision.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <head>
        {/* Progressive enhancement: load the display/body webfonts when the browser has network.
            If unreachable, the CSS font stacks in globals.css fall back cleanly. */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link rel="preconnect" href="https://fonts.gstatic.com" crossOrigin="anonymous" />
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Poppins:wght@400;500;600;700&display=swap"
        />
      </head>
      <body>{children}</body>
    </html>
  );
}
