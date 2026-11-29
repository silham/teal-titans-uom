"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { EmptyRow, EmptyState } from "@/components/EmptyState";
import PageHead from "@/components/PageHead";
import Shell from "@/components/Shell";
import { SkeletonCard, SkeletonTableRows } from "@/components/Skeleton";
import { IconMonitoring } from "@/components/icons";
import { ApiError, api, formatTime, postJson } from "@/lib/api";

type Severity = "low" | "medium" | "high";
interface Triage { priority: number; suggestion: "review_now" | "review_soon" | "likely_benign"; summary: string; provider: string; model: string; at: string }
interface Alert {
  alert_id: string; rule: string; subject_kind: "member" | "organisation" | "patient" | "admin"; severity: Severity;
  metrics: Record<string, number>; window_start: string; window_end: string; status: "open" | "dismissed" | "confirmed";
  triage: Triage | null; raised_at: string; reviewed_at: string | null; review_note: string | null; reviewed_by_name: string | null;
  account_id: string | null; account_name: string | null; account_email: string | null;
  organisation_id: string | null; organisation_name: string | null; patient_id: string | null;
  pause: { pause_id: string; started_at: string; lifted_at: string | null } | null;
}
interface Pause { pause_id: string; account_id: string; account_name: string; account_email: string; organisation_name: string; reason: string; rule: string | null; alert_status: string | null; started_at: string; started_by: string }
interface Rule { code: string; title: string; subject_kind: string; window_hours: number; describe: string; can_pause: boolean }
interface Event { id: number; at: string; action: string; actor_name: string | null; actor_id: string; organisation_name: string | null; patient_id: string | null; prescription_id: string | null; entity: string | null }

const SEVERITY_PILL: Record<Severity, string> = { high: "major", medium: "moderate", low: "neutral" };
const SUGGESTION: Record<Triage["suggestion"], string> = { review_now: "Review now", review_soon: "Review soon", likely_benign: "Likely harmless" };
const FILTERS = [["open", "Open"], ["confirmed", "Confirmed"], ["dismissed", "Dismissed"], ["all", "All"]] as const;

function subjectOf(a: Alert): string {
  if (a.subject_kind === "member") return `${a.account_name ?? a.account_id} · ${a.organisation_name ?? a.organisation_id}`;
  if (a.subject_kind === "organisation") return a.organisation_name ?? a.organisation_id ?? "";
  if (a.subject_kind === "patient") return `Patient ${a.patient_id}`;
  return `Administrator ${a.account_name ?? a.account_id}`;
}

const METRIC_LABEL: Record<string, string> = {
  attempts: "Attempts", not_approved: "Not approved", requests: "Requests sent", rate_limited: "Stopped by the rate limit", approved: "Approved",
  settled: "Answered or unanswerable", unmatched: "Matched no patient", approval_rate: "Approved share",
  refused_codes: "Codes refused", refused_reads: "Reads refused", patients_read: "Patients read",
  without_decision: "With no decided review", share_without_decision: "Share with no decided review",
  organisations: "Organisations", reads: "Reads", night_events: "At night", opens: "Records opened", patients: "Patients",
};
const METRIC_ORDER = Object.keys(METRIC_LABEL);
const isRatio = (key: string) => key.endsWith("_rate") || key.startsWith("share_");

function metricText(metrics: Record<string, number>): string {
  return Object.entries(metrics)
    .sort(([a], [b]) => METRIC_ORDER.indexOf(a) - METRIC_ORDER.indexOf(b))
    .map(([k, v]) => `${METRIC_LABEL[k] ?? k.replace(/_/g, " ")}: ${isRatio(k) ? `${Math.round(v * 100)}%` : v}`).join(" · ");
}

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : "Could not reach the server.";
}

function AlertCard({ alert, rule, onDone }: { alert: Alert; rule?: Rule; onDone: (message: string) => void }) {
  const [events, setEvents] = useState<Event[] | null>(null);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const paused = alert.pause && !alert.pause.lifted_at;

  async function showEvents() {
    if (events) { setEvents(null); return; }
    try { setEvents((await api<{ events: Event[] }>(`/admin/monitoring/alerts/${alert.alert_id}`)).events); }
    catch (err) { setError(errorText(err)); }
  }

  async function review(action: "dismiss" | "confirm") {
    setBusy(true); setError(null);
    try {
      const reply = await postJson<{ pause_lifted: boolean }>(`/admin/monitoring/alerts/${alert.alert_id}/review`, { action, note });
      onDone(action === "dismiss" ? `Alert dismissed${reply.pause_lifted ? "; the pause was lifted" : ""}.` : "Alert confirmed.");
    } catch (err) { setError(errorText(err)); } finally { setBusy(false); }
  }

  return (
    <article className="card stack" aria-labelledby={`a-${alert.alert_id}`} style={{ gap: "0.6rem" }}>
      <div className="spread">
        <div>
          <h3 id={`a-${alert.alert_id}`} style={{ margin: 0 }}>{rule?.title ?? alert.rule}</h3>
          <div className="muted small">{subjectOf(alert)}</div>
        </div>
        <div className="row">
          <span className={`pill ${SEVERITY_PILL[alert.severity]}`}>{alert.severity}</span>
          {paused && <span className="pill major">Access paused</span>}
          {alert.status !== "open" && <span className="pill neutral">{alert.status}</span>}
        </div>
      </div>
      <div className="small">{metricText(alert.metrics)}</div>
      <div className="muted small">Counted {formatTime(alert.window_start)} to {formatTime(alert.window_end)} · raised {formatTime(alert.raised_at)}</div>
      {alert.triage && alert.status === "open" && (
        <div className="notice info small">
          <strong>AI triage (advisory): priority {alert.triage.priority}, {SUGGESTION[alert.triage.suggestion]}.</strong> {alert.triage.summary}
          <div className="muted" style={{ marginTop: "0.2rem" }}>From counts only ({alert.triage.provider}{alert.triage.model ? ` ${alert.triage.model}` : ""}). It decides nothing; the rules raised this alert.</div>
        </div>
      )}
      {alert.status !== "open" && (
        <div className="small">{alert.status === "dismissed" ? "Dismissed" : "Confirmed"} by {alert.reviewed_by_name} {alert.reviewed_at && formatTime(alert.reviewed_at)}: {alert.review_note}</div>
      )}
      {error && <div className="notice error small" role="alert">{error}</div>}
      <div className="row">
        <button className="tiny" onClick={showEvents}>{events ? "Hide events" : "Show the events"}</button>
        {alert.subject_kind === "member" && <Link className="small" href="/admin/accounts">Suspend an account in Accounts</Link>}
      </div>
      {events && (
        <div className="card flush" style={{ maxHeight: "18rem", overflow: "auto", maxWidth: "100%" }}>
          <table>
            <thead><tr><th>When</th><th>Action</th><th>Who</th><th>Where</th><th>Patient</th></tr></thead>
            <tbody>
              {events.length === 0 && <tr><td colSpan={5} className="muted">No events in the window.</td></tr>}
              {events.map((e) => (
                <tr key={e.id}>
                  <td className="small">{formatTime(e.at)}</td>
                  <td className="mono small">{e.action}</td>
                  <td className="small">{e.actor_name ?? e.actor_id}</td>
                  <td className="small">{e.organisation_name ?? ""}</td>
                  <td className="mono small">{e.patient_id ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {alert.status === "open" && (
        <div className="stack" style={{ gap: "0.4rem" }}>
          <label htmlFor={`n-${alert.alert_id}`}>What you found</label>
          <textarea id={`n-${alert.alert_id}`} rows={2} value={note} onChange={(e) => setNote(e.target.value)}
            placeholder="For example: training day, the NICs were test numbers; or: owner informed, account suspended." />
          <div className="row">
            <button className="primary tiny" disabled={busy || note.trim().length < 10} onClick={() => review("confirm")}>Confirm misuse or keep investigating</button>
            <button className="tiny" disabled={busy || note.trim().length < 10} onClick={() => review("dismiss")}>
              Dismiss{paused ? " and lift the pause" : ""}
            </button>
          </div>
        </div>
      )}
    </article>
  );
}

function Monitoring() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number][0]>("open");
  const [alerts, setAlerts] = useState<Alert[] | null>(null);
  const [pauses, setPauses] = useState<Pause[] | null>(null);
  const [rules, setRules] = useState<{ rules: Rule[]; triage_provider: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const load = useCallback(() => {
    api<Alert[]>(`/admin/monitoring/alerts?status=${filter}`).then(setAlerts).catch((err) => setError(err.message));
    api<Pause[]>("/admin/monitoring/pauses").then(setPauses).catch(() => undefined);
  }, [filter]);
  useEffect(load, [load]);
  useEffect(() => { api<typeof rules>("/admin/monitoring/rules").then(setRules).catch(() => undefined); }, []);

  const ruleOf = (code: string) => rules?.rules.find((r) => r.code === code);

  async function runNow() {
    setRunning(true); setError(null);
    try {
      const r = await postJson<{ ran: boolean; raised: number; paused: number; triaged: number }>("/admin/monitoring/run", {});
      setNotice(r.ran ? `Checks ran: ${r.raised} new alert(s), ${r.paused} pause(s).` : "Checks are already running; try again in a moment.");
      load();
    } catch (err) { setError(errorText(err)); } finally { setRunning(false); }
  }

  async function lift(p: Pause) {
    const note = window.prompt(`Why lift the pause on ${p.account_name} (${p.organisation_name})? At least 10 characters.`);
    if (!note?.trim()) return;
    try {
      await postJson(`/admin/monitoring/pauses/${p.pause_id}/lift`, { note });
      setNotice(`Pause on ${p.account_name} lifted. Its alert stays open for review.`);
      load();
    } catch (err) { setError(errorText(err)); }
  }

  return (
    <div className="stack">
      <PageHead icon={<IconMonitoring size={26} />} title="Monitoring"
        subtitle="Fixed rules check the audit log for patterns of misuse every few minutes. At hard thresholds they pause a member's access to patient records until an administrator reviews it; the member can still screen prescriptions without a record. Every review is recorded in the audit log."
        actions={<button className="primary" onClick={runNow} disabled={running}>{running ? "Running…" : "Run checks now"}</button>} />
      {error && <div className="notice error" role="alert">{error}</div>}
      {notice && <div className="notice info" role="status">{notice}</div>}

      <section className="card flush" aria-labelledby="pauses-title">
        <div className="card-head"><h2 id="pauses-title" style={{ margin: 0 }}>Paused access</h2></div>
        <div className="table-scroll"><table>
          <thead><tr><th>Member</th><th>Organisation</th><th>Why</th><th>Since</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {pauses === null && !error && <SkeletonTableRows cols={5} rows={2} />}
            {pauses?.length === 0 && <EmptyRow cols={5} title="Nobody is paused" />}
            {pauses?.map((p) => (
              <tr key={p.pause_id}>
                <td>{p.account_name}<div className="muted small">{p.account_email}</div></td>
                <td>{p.organisation_name}</td>
                <td className="small">{p.reason}{p.started_by === "monitor" ? " (automatic)" : ""}{p.alert_status === "open" && <div className="muted">Alert still open</div>}</td>
                <td className="small">{formatTime(p.started_at)}</td>
                <td><button className="tiny" onClick={() => lift(p)}>Lift</button></td>
              </tr>
            ))}
          </tbody>
        </table></div>
      </section>

      <section className="stack" aria-labelledby="alerts-title">
        <h2 id="alerts-title" style={{ margin: 0 }}>Alerts</h2>
        <div className="tabs" role="tablist" aria-label="Filter alerts">
          {FILTERS.map(([key, label]) => (
            <button key={key} role="tab" aria-selected={filter === key} className={filter === key ? "active" : ""}
              onClick={() => { setAlerts(null); setFilter(key); }}>{label}</button>
          ))}
        </div>
        {alerts === null && !error && <><SkeletonCard /><SkeletonCard /></>}
        {alerts?.length === 0 && <div className="card"><EmptyState icon={<IconMonitoring size={22} />} title="No alerts here" /></div>}
        {alerts?.map((a) => (
          <AlertCard key={a.alert_id} alert={a} rule={ruleOf(a.rule)} onDone={(m) => { setNotice(m); load(); }} />
        ))}
      </section>

      {rules && (
        <section className="card" aria-labelledby="rules-title">
          <h2 id="rules-title">The rules</h2>
          <p className="muted small">AI triage: {rules.triage_provider === "mock" ? "offline ranking (mock)" : rules.triage_provider}. It sees only rule names and counts, never names, ids or records, and cannot raise, close or pause anything.</p>
          <div className="table-scroll"><table>
            <thead><tr><th>Rule</th><th>About</th><th>Window</th><th>Can pause</th></tr></thead>
            <tbody>
              {rules.rules.map((r) => (
                <tr key={r.code}>
                  <td>{r.title}<div className="muted small">{r.describe}</div></td>
                  <td className="small">{r.subject_kind}</td>
                  <td className="small">{r.window_hours >= 48 ? `${r.window_hours / 24} days` : `${r.window_hours} hours`}</td>
                  <td className="small">{r.can_pause ? "Yes" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
        </section>
      )}
    </div>
  );
}

export default function Page() {
  return <Shell area="admin"><Monitoring /></Shell>;
}
