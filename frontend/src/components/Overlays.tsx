import { AlertTriangle, Flag, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { AgentDetail } from "../api/types";
import { api } from "../api/client";
import { ITEM_LABEL, label, money, statusOf } from "../lib/format";
import { useStore } from "../state/store";
import { LineChart, SERIES } from "./Charts";
import { Avatar, Meter, StatusPill } from "./Widgets";

/* F11: banner for earthquake / layoffs / outbreak. */
export function EventBanner() {
  const { banner, dismissBanner } = useStore();
  useEffect(() => {
    if (!banner) return;
    const t = window.setTimeout(dismissBanner, 7000);
    return () => window.clearTimeout(t);
  }, [banner, dismissBanner]);
  if (!banner || banner.kind === "ending") return null;
  const kind = String(banner.data?.event ?? banner.kind);
  const title = ({ earthquake: "Earthquake", job_loss: "Layoffs", outbreak: "Outbreak", alarm: "Ledger alarm" } as Record<string, string>)[kind] ?? label(kind);
  return (
    <div className={`banner banner-${kind}`} role="alert">
      <span className="banner-icon"><AlertTriangle size={18} /></span>
      <div><b>{title}{banner.data?.severity ? ` · severity ${String(banner.data.severity)}` : ""}</b><p>{banner.text}</p></div>
      <button onClick={dismissBanner} aria-label="Dismiss"><X size={16} /></button>
    </div>
  );
}

/* F14: ending screen with the cause label. */
export function EndingModal() {
  const { state, metrics, events, reset, run } = useStore();
  const [hidden, setHidden] = useState<string | null>(null);
  const labelText = state?.ending_label;
  const id = `${run?.seed}-${run?.scenario}-${state?.day}`;
  if (!labelText || hidden === id) return null;
  const survived = labelText === "survived";
  const m = metrics[metrics.length - 1];
  const aid = metrics.reduce((s, x) => s + x.aid_given_cents, 0);
  const exits = events.filter((e) => e.kind === "death" || e.kind === "exit");
  const nextSeed = (run?.seed ?? 42) + 1;
  return (
    <div className="modal-back">
      <div className="modal card">
        <div className={`ending-badge ${survived ? "ok" : "bad"}`}><Flag size={20} /></div>
        <div className="eyebrow">Run ended on day {state?.day}</div>
        <h2>{survived ? "Mohalla survived" : "Mohalla collapsed"}</h2>
        <p className="cause">Cause label: <b>{labelText}</b></p>
        <div className="stat-row">
          <div><b>{state?.alive_count}</b><span>Residents left</span></div>
          <div><b>{money(aid, 0)}</b><span>Aid given in total</span></div>
          <div><b>{m?.gini.toFixed(2)}</b><span>Final Gini</span></div>
        </div>
        {exits.length > 0 && <ul className="exits">{exits.map((e, i) => <li key={i}><span className="muted">Day {e.day}</span> {e.text}</li>)}</ul>}
        <div className="controls">
          <button className="btn" onClick={() => setHidden(id)}>Look around</button>
          <button className="btn primary" onClick={() => void reset({ seed: nextSeed, scenario: run?.scenario ?? null })}>New run (seed {nextSeed})</button>
        </div>
      </div>
    </div>
  );
}

/* F10 + F12: agent detail with history charts. */
export function AgentDrawer() {
  const { selectedAgent, selectAgent, state } = useStore();
  const day = state?.day;
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  useEffect(() => {
    if (selectedAgent == null) { setDetail(null); return; }
    let live = true;
    void api.agent(selectedAgent).then((d) => { if (live) setDetail(d); }).catch(() => {});
    return () => { live = false; };
  }, [selectedAgent, day]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") selectAgent(null); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [selectAgent]);
  if (selectedAgent == null) return null;
  const a = state?.agents.find((x) => x.agent_id === selectedAgent);
  const hist = detail?.history ?? [];
  const home = detail?.home as { home_type?: string; weekly_rent_cents?: number; condition?: number } | undefined;
  return (
    <div className="drawer-back" onClick={() => selectAgent(null)}>
      <aside className="drawer" onClick={(e) => e.stopPropagation()} aria-label="Resident details">
        {!a ? <p className="muted">Loading…</p> : (
          <>
            <div className="drawer-head">
              <Avatar a={a} size={48} />
              <div>
                <h3>{a.name}</h3>
                <div className="muted small">#{a.agent_id} · {label(detail?.tier ?? "")} tier · {a.persona_tag || "—"} · income: {label(detail?.income_type ?? "")}</div>
              </div>
              <button className="x" onClick={() => selectAgent(null)} aria-label="Close"><X size={18} /></button>
            </div>
            <div className="drawer-pills">
              {a.status !== "alive"
                ? <StatusPill status="critical" text={`${label(a.status)}${detail?.cause_of_exit ? ` · ${detail.cause_of_exit}` : ""}`} />
                : <StatusPill status={statusOf(Math.min(a.wellness, a.patience))} />}
              {a.is_ill && <StatusPill status="serious" text={`Ill${detail?.illness ? ` · ${String(detail.illness.name)}` : ""}`} />}
              {a.job_status === "locked_out" && <StatusPill status="warning" text="Lost job" />}
              {(detail?.missed_rent_weeks ?? 0) > 0 && <StatusPill status="serious" text={`Missed rent ×${detail?.missed_rent_weeks}`} />}
            </div>
            <div className="stat-row">
              <div><b>{money(a.cash_cents)}</b><span>Cash</span></div>
              <div><b>{money(detail?.weekly_income_cents ?? 0)}</b><span>Weekly pay</span></div>
              <div><b>{home?.home_type === "apartment" ? "Haveli room" : home?.home_type === "house" ? "Own ghar" : home?.home_type ? label(home.home_type) : "—"}</b><span>{home?.weekly_rent_cents ? `${money(home.weekly_rent_cents)}/wk rent` : "No rent"}</span></div>
            </div>
            <Meter name="Wellness" value={a.wellness} />
            <Meter name="Patience" value={a.patience} />
            <Meter name="Food" value={a.food_days_left} max={9} suffix=" days" />
            {home?.condition != null && <Meter name="Home condition" value={home.condition} />}
            <h4>Wellness and patience</h4>
            <LineChart x={hist.map((h) => h.day)} yMax={100} height={160} series={[
              { name: "Wellness", color: SERIES[0], values: hist.map((h) => h.wellness) },
              { name: "Patience", color: SERIES[1], values: hist.map((h) => h.patience) },
            ]} />
            <h4>Food days left</h4>
            <LineChart x={hist.map((h) => h.day)} yMax={9} yTicks={3} height={110}
              series={[{ name: "Food days", color: SERIES[2], values: hist.map((h) => h.food_days_left) }]} />
            <h4>Cash</h4>
            <LineChart x={hist.map((h) => h.day)} area height={130} format={(v) => `$${Math.round(v / 100)}`}
              series={[{ name: "Cash", color: SERIES[0], values: hist.map((h) => h.cash_cents) }]} />
            {detail && Object.keys(detail.inventory).length > 0 && (
              <><h4>Inventory</h4><div className="chips">{Object.entries(detail.inventory).map(([k, v]) => <span key={k} className="chip static">{ITEM_LABEL[k] ?? k} × {v}</span>)}</div></>
            )}
            <h4>Decisions</h4>
            <ul className="timeline">
              {(detail?.actions ?? []).slice().reverse().map((x, i) => {
                const act = x.action as { type: string; reason?: string };
                return (
                  <li key={i} className={x.ok ? "" : "rejected"}>
                    <span className="muted">D{String(x.day)}</span>
                    <b>{label(act.type)}</b>
                    <span>{x.ok ? String(x.message) : `rejected: ${String(x.error_code)}`}</span>
                    {act.reason ? <em>“{act.reason}”</em> : null}
                  </li>
                );
              })}
              {detail && detail.actions.length === 0 && <li className="muted">No decisions yet.</li>}
            </ul>
            <h4>What happened to them</h4>
            <ul className="timeline">
              {(detail?.events ?? []).filter((e) => e.kind !== "action").slice().reverse().slice(0, 30).map((e, i) => (
                <li key={i}><span className="muted">D{e.day}</span><span>{e.text}</span></li>
              ))}
            </ul>
          </>
        )}
      </aside>
    </div>
  );
}
