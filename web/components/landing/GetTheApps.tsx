import Link from "next/link";
import QRCode from "qrcode";
import type { ReactNode } from "react";
import { PATIENT_APK, RELEASES, SCANNER_APK } from "@/lib/apps";
import PhoneFrame from "./PhoneFrame";
import SectionHeading from "./SectionHeading";
import { Android, Check, Download } from "./icons";

type App = {
  name: string;
  audience: string;
  points: string[];
  apk: string;
  screenshot: string;
  screenshotAlt: string;
  extra?: ReactNode;
};

const APPS: App[] = [
  {
    name: "PharmaLens",
    audience: "For patients",
    points: [
      "See your allergies, medicines and conditions, and who added them",
      "Allow or decline each pharmacy or clinic that asks, and stop access any time",
      "Show a one-time code at the pharmacy instead of your NIC",
      "In English, Sinhala and Tamil",
    ],
    apk: PATIENT_APK,
    screenshot: "/apps/patient.jpg",
    screenshotAlt: "The patient app's first page: you decide who sees your record",
    extra: <p className="small muted app-alt">No Android phone? <Link href="/login?audience=patient">Sign in on the web</Link>.</p>,
  },
  {
    name: "PL Scanner",
    audience: "For pharmacy counter staff",
    points: [
      "Photograph a prescription and it appears on your screen in the web app",
      "Scan a patient's code or e-prescription at the counter",
      "Pair it from Phones in the web app; it can only send scans",
    ],
    apk: SCANNER_APK,
    screenshot: "/apps/scanner.jpg",
    screenshotAlt: "The scanner app's pairing screen",
  },
];

// Made when the page is built, so the page loads no QR library.
async function QrCode({ url, label }: { url: string; label: string }) {
  const svg = await QRCode.toString(url, { type: "svg", margin: 1, color: { dark: "#141b20", light: "#ffffff" } });
  return <div className="app-qr" role="img" aria-label={label} dangerouslySetInnerHTML={{ __html: svg }} />;
}

export default function GetTheApps() {
  return (
    <section className="section tinted" id="apps">
      <div className="landing-wrap">
        <SectionHeading eyebrow="Mobile apps" title="Get the apps" />
        <div className="app-grid">
          {APPS.map((app) => (
            <article key={app.name} className="app-card">
              <div className="app-body">
                <p className="eyebrow">{app.audience}</p>
                <h3>{app.name}</h3>
                <ul className="app-points">
                  {app.points.map((p) => <li key={p}><Check aria-hidden />{p}</li>)}
                </ul>
                <div className="app-download">
                  <a href={app.apk} className="button dark big" download>
                    <Download aria-hidden /> Download for Android
                  </a>
                  <QrCode url={app.apk} label={`QR code to download ${app.name} on your phone`} />
                </div>
                <p className="small muted app-req">
                  <Android aria-hidden /> <span>Android 7.0 or later · iPhone: coming later.<span className="app-qr-hint"> On a computer? Scan the code with your phone&apos;s camera.</span></span>
                </p>
                {app.extra}
              </div>
              <PhoneFrame src={app.screenshot} alt={app.screenshotAlt} className="app-phone" />
            </article>
          ))}
        </div>
        <div className="install-note">
          <strong>Installing an APK.</strong> Open the downloaded file on the phone. If Android asks, allow your browser to
          install apps, then tap Install. Updates install over the old version.{" "}
          <a href={RELEASES}>All releases and SHA-256 checksums</a>.
        </div>
      </div>
    </section>
  );
}
