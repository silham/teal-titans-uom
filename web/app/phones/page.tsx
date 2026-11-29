"use client";

import QRCode from "qrcode";
import { useCallback, useEffect, useState } from "react";
import Shell, { useSession } from "@/components/Shell";
import { EmptyRow } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import { SkeletonTableRows } from "@/components/Skeleton";
import { IconPhone } from "@/components/icons";
import { ApiError, api, formatClock, formatTime, postJson } from "@/lib/api";
import type { ScannerPhone } from "@/lib/types";

interface Pairing { pairing_id: string; code: string; qr: string; expires_at: string }
interface PairingStatus { status: "waiting" | "paired" | "expired"; device_label: string | null }

function Phones() {
  const { user } = useSession();
  const [phones, setPhones] = useState<ScannerPhone[] | null>(null);
  const [pairing, setPairing] = useState<Pairing | null>(null);
  const [image, setImage] = useState<string | null>(null);
  const [status, setStatus] = useState<PairingStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const owner = user.roles.includes("owner");

  const load = useCallback(() => {
    api<ScannerPhone[]>("/scanning/devices").then(setPhones).catch((err) => setError(err.message));
  }, []);
  useEffect(load, [load]);

  async function start() {
    setError(null);
    setStatus(null);
    try {
      const created = await postJson<Pairing>("/scanning/pairings", {});
      setPairing(created);
      setImage(await QRCode.toDataURL(created.qr, { margin: 1, width: 280, errorCorrectionLevel: "M" }));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  useEffect(() => {
    if (!pairing || status?.status === "paired" || status?.status === "expired") return;
    const timer = setInterval(() => {
      api<PairingStatus>(`/scanning/pairings/${pairing.pairing_id}`).then((latest) => {
        setStatus(latest);
        if (latest.status !== "waiting") load();
      }).catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [pairing, status, load]);

  async function unpair(phone: ScannerPhone) {
    if (!window.confirm(`Unpair ${phone.label ?? "this phone"}${phone.account_id !== user.account_id ? ` (${phone.member_name})` : ""}? It stops working at once.`)) return;
    try {
      await api(`/scanning/devices/${phone.device_id}`, { method: "DELETE" });
      load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reach the server.");
    }
  }

  const waiting = pairing && (!status || status.status === "waiting");
  return (
    <div className="stack">
      <PageHead icon={<IconPhone size={26} />} title="Scanner phones"
        subtitle="Pair a phone with the PharmaLens Scanner app to photograph prescriptions and scan patients' codes at the counter. A paired phone can only send scans: it cannot open prescriptions or patient records." />
      {error && <div className="notice error" role="alert">{error}</div>}

      <section className="card stack" aria-labelledby="pair-title">
        <h2 id="pair-title" style={{ margin: 0 }}>Pair a phone</h2>
        {!pairing || status?.status === "expired" || status?.status === "paired" ? (
          <>
            {status?.status === "paired" && <div className="notice info" role="status">Paired: {status.device_label ?? "your phone"}. Scans you send from it come to your screen.</div>}
            {status?.status === "expired" && <div className="notice warn" role="status">That code expired before a phone used it.</div>}
            <p className="muted small" style={{ margin: 0 }}>The phone is paired to you, {user.display_name}, at {user.organisation?.name}. What it sends is recorded under your name.</p>
            <div><button type="button" className="primary" onClick={start}>Show a pairing code</button></div>
          </>
        ) : (
          <div className="pair-box">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            {image && <img src={image} alt="Pairing code for the PharmaLens Scanner app" />}
            <div className="stack" style={{ flex: "1 1 16rem" }}>
              <p style={{ margin: 0 }}>Open PharmaLens Scanner on the phone and scan this code. It works once, until {formatClock(pairing.expires_at)}.</p>
              <div>
                <span className="muted small">Or type this code in the app:</span>
                <div className="pair-code">{pairing.code}</div>
              </div>
              {waiting && <p className="muted small row"><span className="spinner" aria-hidden /> Waiting for the phone…</p>}
              <div><button type="button" className="ghost" onClick={() => { setPairing(null); setImage(null); }}>Cancel</button></div>
            </div>
          </div>
        )}
      </section>

      <section className="card flush" aria-labelledby="phones-title">
        <div className="card-head"><h2 id="phones-title" style={{ margin: 0 }}>{owner ? "Phones paired in this pharmacy" : "Your paired phones"}</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Phone</th>{owner && <th>Member</th>}<th>Paired</th><th>Last used</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {phones === null && !error && <SkeletonTableRows cols={owner ? 5 : 4} rows={3} />}
            {phones?.length === 0 && <EmptyRow cols={owner ? 5 : 4} icon={<IconPhone size={22} />} title="No phones paired yet" />}
            {phones?.map((phone) => (
              <tr key={phone.device_id}>
                <td>{phone.label ?? "Phone"}<div className="muted small">{phone.platform === "ios" ? "iPhone" : "Android"}</div></td>
                {owner && <td>{phone.member_name}</td>}
                <td className="small">{formatTime(phone.created_at)}</td>
                <td className="small">{formatTime(phone.last_seen_at)}</td>
                <td><button className="ghost" onClick={() => unpair(phone)}>Unpair</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>
    </div>
  );
}

export default function Page() {
  return <Shell><Phones /></Shell>;
}
