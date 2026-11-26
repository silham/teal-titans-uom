import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PharmaLens",
  description: "Pharmacist-in-the-loop prescription safety assistant (prototype, synthetic data only)",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
