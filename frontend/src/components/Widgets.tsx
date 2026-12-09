import {
  Activity, AlertTriangle, Bell, Building2, CircleDollarSign, Factory, HeartPulse, Home, Pause, Play,
  RotateCcw, SkipForward, Store as StoreIcon, Wifi, WifiOff, Zap,
} from "lucide-react";
import { useMemo, useState } from "react";
import type { AgentSnapshot, Building } from "../api/types";
import { USE_FIXTURES } from "../api/client";
import { initials, label, money, moneyShort, STATUS_LABEL, statusOf, weekday, type Status } from "../lib/format";
import { useStore, type View } from "../state/store";
import { BarChart, Donut, SERIES } from "./Charts";
import { CountUp, HoldButton, RollingNumber, SlideSeg } from "../lib/motion";

export const STATUS_HEX: Record<Status, string> = { good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d" };

export function StatusPill({ status, text }: { status: Status; text?: string }) {
  return (
    <span className={`pill pill-${status}`}>
      {status === "good" ? <span className="dot" /> : <AlertTriangle size={11} />}
      {text ?? STATUS_LABEL[status]}
    </span>
  );
}

export function Meter({ name, value, max = 100, suffix = "%", hint }: { name: string; value: number; max?: number; suffix?: string; hint?: string }) {
  const st = statusOf(value, max);
  return (
    <div className="meter">
      <div className="meter-top">
        <span>{name}{hint && <small> · {hint}</small>}</span>
        <b><CountUp value={suffix === "%" ? (value / max) * 100 : value} format={(v) => (suffix === "%" ? Math.round(v).toString() : v.toFixed(1))} />{suffix}</b>
      </div>
      <div className="meter-track"><div className={`meter-fill fill-${st}`} style={{ width: `${Math.max(2, (value / max) * 100)}%` }} /></div>
    </div>
  );
}

export function Avatar({ a, size = 30 }: { a: AgentSnapshot; size?: number }) {
  const st = a.status !== "alive" ? "critical" : statusOf(Math.min(a.wellness, a.patience));
  const hue = (a.agent_id * 47) % 360;
  return (
    <span className={`avatar${a.status !== "alive" ? " gone" : ""}`} style={{ width: size, height: size, fontSize: size * 0.36, background: `hsl(${hue} 50% 88%)`, color: `hsl(${hue} 50% 28%)` }}>
      {initials(a.name)}
      <i style={{ background: STATUS_HEX[st] }} />
    </span>
  );
}

/* ---------------------------------------------------------------- top nav */
const TABS: { id: View; label: string }[] = [
  { id: "dashboard", label: "Dashboard" }, { id: "residents", label: "Residents" }, { id: "ledger", label: "Ledger" },
  { id: "market", label: "Market" }, { id: "analytics", label: "Analytics" },
];

export function TopNav() {
  const { view, setView, connected, run, events } = useStore();
  const [openBell, setOpenBell] = useState(false);
  const alerts = useMemo(() => events.filter((e) => ["disaster", "death", "exit", "ending", "alarm", "missed_rent"].includes(e.kind)).slice(-8).reverse(), [events]);
  return (
    <header className="topnav glass">
      <div className="brand">
        <span className="logo"><Home size={16} /></span>
        <b>Mohalla</b>
        <span className="brand-urdu" lang="ur">محلہ</span>
        <span className="brand-sub">a village of 20 agents</span>
      </div>
      <nav>
        <SlideSeg className="navseg" options={TABS.map((t) => ({ k: t.id, n: t.label }))} value={view} onChange={setView} />
      </nav>
      <div className="nav-right">
        <span className={`conn ${connected ? "ok" : "bad"}`} title={connected ? "Live stream connected" : "Not connected to the API"}>
          {connected ? <Wifi size={14} /> : <WifiOff size={14} />}
          {USE_FIXTURES ? "Fixtures" : connected ? "Live" : "Offline"}
        </span>
        {run && <span className="mode-chip" title="How agents decide">{run.mode === "llm" ? "LLM agents" : run.mode === "rules" ? "Rule agents" : "Random autopilot"}</span>}
        <div className="bell-wrap">
          <button className="icon-btn" onClick={() => setOpenBell((o) => !o)} aria-label="Alerts">
            <Bell size={16} />
            {alerts.length > 0 && <span className="bell-dot" />}
          </button>
          {openBell && (
            <div className="bell-menu glass">
              <b>Recent alerts</b>
              {alerts.length === 0 && <p className="muted">Nothing alarming yet.</p>}
              {alerts.map((e, i) => <p key={i}><span className="muted">Day {e.day}</span> {e.text}</p>)}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

/* ----------------------------------------------------------- day controls */
export function DayControls() {
  const { run, state, busy, nextDay, togglePlay, reset } = useStore();
  const [speed, setSpeed] = useState(1.5);
  const [showReset, setShowReset] = useState(false);
  const [scenario, setScenario] = useState<string>("");
  const [mode, setMode] = useState<string>("");
  const [seed, setSeed] = useState(42);
  const day = state?.day ?? 0;
  const weekPos = day <= 0 ? 0 : ((day - 1) % 7) + 1;
  const toPayday = day <= 0 ? 7 : 7 - weekPos;
  const over = !!state?.ending_label;
  return (
    <div className="card day-card">
      <div className="day-head">
        <div>
          <div className="eyebrow">Din · simulated day</div>
          <div className="day-big"><RollingNumber value={day} /><span>/ {run?.max_days ?? 21}</span></div>
          <div className="muted">{weekday(day)} · week {Math.max(1, Math.ceil(day / 7))} · {toPayday === 0 ? "payday today" : `payday in ${toPayday} day${toPayday > 1 ? "s" : ""}`}</div>
        </div>
        <SunArc day={day} running={!!run?.running} speed={speed} />
      </div>
      <div className="week-dots" aria-label="Week progress">
        {Array.from({ length: 7 }, (_, i) => <i key={i} className={i < weekPos ? (i === 6 ? "pay on" : "on") : i === 6 ? "pay" : ""} title={i === 6 ? "Payday" : `Day ${i + 1} of the week`} />)}
      </div>
      <div className="controls">
        <button className={`btn primary shine${busy ? " loading" : ""}`} disabled={busy || run?.running || over} onClick={() => void nextDay()}>
          <SkipForward size={15} /> Next day
        </button>
        <button className={`btn morph ${run?.running ? "warn" : ""}`} disabled={over && !run?.running} onClick={() => void togglePlay(speed)}>
          <span className="morph-icon" key={run?.running ? "p" : "s"}>{run?.running ? <Pause size={15} /> : <Play size={15} />}</span>
          {run?.running ? "Pause" : "Play"}
        </button>
        <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} title="Seconds between days" className="speed">
          <option value={4}>Slow</option><option value={1.5}>Normal</option><option value={0.5}>Fast</option>
        </select>
        <button className="icon-btn" onClick={() => setShowReset((s) => !s)} aria-label="Reset run" title="New run"><RotateCcw size={15} /></button>
      </div>
      {busy && run?.mode === "llm" && <div className="muted small">LLM agents are thinking…</div>}
      {showReset && run && (
        <div className="reset-box">
          <label>Scenario
            <select value={scenario} onChange={(e) => setScenario(e.target.value)}>
              <option value="">Normal start</option>
              {run.scenarios.map((s) => <option key={s} value={s}>{label(s)}</option>)}
            </select>
          </label>
          <label>Agents
            <select value={mode || run.mode} onChange={(e) => setMode(e.target.value)}>
              {run.modes.map((m) => <option key={m} value={m}>{m === "llm" ? `LLM (${run.llm_keys} key${run.llm_keys === 1 ? "" : "s"})` : label(m)}</option>)}
            </select>
          </label>
          <label>Seed<input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></label>
          <button className="btn primary" onClick={() => { void reset({ seed, mode: mode || run.mode, scenario: scenario || null }); setShowReset(false); }}>Start new run</button>
        </div>
      )}
    </div>
  );
}

/* The sun crosses the sky once per simulated day; at night a moon. */
function SunArc({ day, running, speed }: { day: number; running: boolean; speed: number }) {
  const dur = running ? Math.max(0.6, speed + 0.3) : 1.6;
  const path = "M8 52 Q 60 -14 112 52";
  return (
    <svg className="sun-arc" width="120" height="60" viewBox="0 0 120 60" aria-hidden>
      <path d={path} fill="none" stroke="#d8b98a" strokeWidth="1.4" strokeDasharray="3 4" />
      <line x1="2" y1="52" x2="118" y2="52" stroke="#c9a874" strokeWidth="1.2" />
      {[16, 30, 44, 76, 90, 104].map((x, i) => <path key={i} d={`M${x} 52 l3 -6 l3 6`} fill="#b88a55" opacity=".55" />)}
      <g key={day}>
        <circle r="7" fill="#f6b23e" stroke="#fff3d0" strokeWidth="2">
          <animateMotion dur={`${dur}s`} fill="freeze" path={path} keyPoints="0;1" keyTimes="0;1" calcMode="spline" keySplines=".4 0 .2 1" />
        </circle>
      </g>
    </svg>
  );
}

/* ------------------------------------------------------- building popup */
const KIND_LABEL: Record<string, string> = {
  apartment: "Haveli · rented rooms", house: "Kacha ghar", shop: "Khokha · shop", factory: "Bhatta · workplace",
  clinic: "Dispensary", police: "Thana", school: "School", park: "Open ground",
};
const KIND_ICON: Record<string, typeof Home> = { apartment: Building2, house: Home, shop: StoreIcon, factory: Factory, clinic: HeartPulse };

export function BuildingCard({ b }: { b: Building }) {
  const { state, selectAgent, selectBuilding } = useStore();
  const agents = state?.agents ?? [];
  const people = b.residents.map((id) => agents.find((a) => a.agent_id === id)).filter(Boolean) as AgentSnapshot[];
  const workers = b.workers.map((id) => agents.find((a) => a.agent_id === id)).filter(Boolean) as AgentSnapshot[];
  const alive = people.filter((a) => a.status === "alive");
  const avg = (f: (a: AgentSnapshot) => number) => (alive.length ? alive.reduce((s, a) => s + f(a), 0) / alive.length : 0);
  const owner = agents.find((a) => a.agent_id === b.owner_id);
  const Icon = KIND_ICON[b.kind] ?? Building2;
  const prices = state?.prices.filter((p) => p.seller_role_key === b.owner && b.kind === "shop") ?? [];
  const status: Status = alive.length ? statusOf(Math.min(avg((a) => a.wellness), avg((a) => a.patience))) : owner ? statusOf(Math.min(owner.wellness, owner.patience)) : "good";
  return (
    <div className="card bcard">
      <div className="bcard-head">
        <span className="bicon"><Icon size={15} /></span>
        <div><b>{b.name}</b><div className="muted small">{KIND_LABEL[b.kind] ?? label(b.kind)}{owner ? ` · owner ${owner.name}` : b.owner === "town" ? " · village-owned, for sale" : ""}</div></div>
        <button className="x" onClick={() => selectBuilding(null)} aria-label="Close">×</button>
      </div>
      <StatusPill status={status} />
      <dl className="kv">
        {people.length > 0 && <><dt>Residents</dt><dd>{alive.length}{people.length !== alive.length && <span className="neg"> ({people.length - alive.length} gone)</span>}</dd></>}
        {alive.length > 0 && <><dt>Avg wellness</dt><dd>{Math.round(avg((a) => a.wellness))}%</dd></>}
        {alive.length > 0 && <><dt>Avg patience</dt><dd>{Math.round(avg((a) => a.patience))}%</dd></>}
        {alive.length > 0 && <><dt>Avg cash</dt><dd>{money(avg((a) => a.cash_cents))}</dd></>}
        {b.condition != null && <><dt>Condition</dt><dd className={b.condition < 40 ? "neg" : ""}>{b.condition.toFixed(0)} / 100</dd></>}
        {(b.units ?? []).length > 0 && <><dt>Units</dt><dd>{(b.units ?? []).length} ({(b.units ?? []).length - people.length} empty)</dd></>}
        {owner && b.kind === "shop" && <><dt>Till (owner cash)</dt><dd>{money(owner.cash_cents)}</dd></>}
        {prices.map((p) => <span key={p.item} style={{ display: "contents" }}><dt>{label(p.item)}</dt><dd>{money(p.price_cents)}{p.stock != null && <small className="muted"> · {p.stock} left</small>}</dd></span>)}
      </dl>
      {(people.length > 0 || workers.length > 0) && (
        <div className="chips">
          {(people.length ? people : workers).map((a) => (
            <button key={a.agent_id} className="chip" onClick={() => selectAgent(a.agent_id)} title={a.name}>
              <Avatar a={a} size={22} />{a.name.replace(/ owner| officer/i, "")}
            </button>
          ))}
        </div>
      )}
      {people.length === 0 && workers.length > 0 && <div className="muted small">Works here</div>}
    </div>
  );
}

/* ------------------------------------------------------- right panels */
export function OverviewCard() {
  const { state, metrics } = useStore();
  if (!state) return <div className="card skeleton" style={{ height: 170 }} />;
  const alive = state.agents.filter((a) => a.status === "alive");
  const cash = alive.reduce((s, a) => s + a.cash_cents, 0);
  const m = metrics[metrics.length - 1];
  const ill = alive.filter((a) => a.is_ill).length;
  const out = state.agents.filter((a) => a.job_status === "locked_out").length;
  return (
    <div className="card">
      <div className="card-title"><span>Village overview</span><StatusPill status={state.money.ok ? "good" : "critical"} text={state.money.ok ? "Ledger balanced" : "Money check failed"} /></div>
      <dl className="kv big">
        <dt>Residents</dt><dd><CountUp value={state.alive_count} /> / {state.agents.length}</dd>
        <dt>Cash in households</dt><dd><CountUp value={cash} format={(v) => money(v, 0)} /></dd>
        <dt>Inequality (Gini)</dt><dd>{m ? <CountUp value={m.gini} format={(v) => v.toFixed(2)} /> : "—"}</dd>
        <dt>Ill · out of work</dt><dd>{ill} · {out}</dd>
      </dl>
      <div className="stat-row">
        <div><b><CountUp value={m?.aid_given_cents ?? 0} format={moneyShort} /></b><span>Aid today</span></div>
        <div><b><CountUp value={(m?.top_wealth_share ?? 0) * 100} />%</b><span>Wealth of top 20%</span></div>
        <div><b>{state.prices.find((p) => p.item === "food_cooked")?.stock ?? "—"}</b><span>Chai dhaba meals left</span></div>
      </div>
    </div>
  );
}

export function AidCard() {
  const { metrics } = useStore();
  const days = metrics.filter((m) => m.day > 0);
  const total = days.reduce((s, m) => s + m.aid_given_cents, 0);
  return (
    <div className="card">
      <div className="card-title"><span>Aid given per day</span><span className="muted small">{moneyShort(total)} total</span></div>
      {days.length ? <BarChart labels={days.map((m) => m.day)} values={days.map((m) => m.aid_given_cents)} color={SERIES[2]} height={120} format={(v) => moneyShort(v)} title="Aid given" minMax={1000} />
        : <p className="muted small">Run a day to see aid between neighbours.</p>}
    </div>
  );
}

export function WellbeingCard() {
  const { state } = useStore();
  const alive = state?.agents.filter((a) => a.status === "alive") ?? [];
  const avg = (f: (a: AgentSnapshot) => number) => (alive.length ? alive.reduce((s, a) => s + f(a), 0) / alive.length : 0);
  return (
    <div className="card">
      <div className="card-title"><span>Village wellbeing</span><Activity size={15} className="muted" /></div>
      <Meter name="Wellness" value={avg((a) => a.wellness)} />
      <Meter name="Patience" value={avg((a) => a.patience)} />
      <Meter name="Food" value={avg((a) => a.food_days_left)} max={9} suffix=" days" hint="avg left" />
    </div>
  );
}

export function WealthCard() {
  const { state } = useStore();
  const parts = useMemo(() => {
    const tier = (a: AgentSnapshot) => (["landlord_1", "landlord_2", "doctor"].includes(a.role_key) ? "Top earners"
      : ["factory_worker_1", "factory_worker_2", "factory_worker_3", "day_laborer", "domestic_helper", "security_guard", "student", "pensioner"].includes(a.role_key) ? "Low earners" : "Middle");
    const sums: Record<string, number> = { "Top earners": 0, Middle: 0, "Low earners": 0 };
    state?.agents.filter((a) => a.status === "alive").forEach((a) => { sums[tier(a)] += a.cash_cents; });
    return [
      { name: "Top earners", value: sums["Top earners"], color: SERIES[0] },
      { name: "Middle", value: sums.Middle, color: SERIES[1] },
      { name: "Low earners", value: sums["Low earners"], color: SERIES[2] },
    ];
  }, [state]);
  const total = parts.reduce((s, p) => s + p.value, 0);
  return (
    <div className="card">
      <div className="card-title"><span>Who holds the cash</span><CircleDollarSign size={15} className="muted" /></div>
      <Donut parts={parts} format={(v) => moneyShort(v)} center={<><b>{moneyShort(total)}</b><span>households</span></>} />
      <p className="muted small">Top: 2 landlords + doctor · Low: 8 lowest-paid roles.</p>
    </div>
  );
}

/* ------------------------------------------------------- live feed */
const FEED_FILTERS = ["all", "actions", "aid", "tool calls", "world"] as const;
export function LiveFeed({ compact = false }: { compact?: boolean }) {
  const { events, selectAgent } = useStore();
  const [filter, setFilter] = useState<(typeof FEED_FILTERS)[number]>("all");
  const shown = useMemo(() => {
    const f = events.filter((e) => {
      if (e.kind === "day_end" && filter !== "world" && filter !== "all") return false;
      switch (filter) {
        case "actions": return e.kind === "action" || e.kind === "request";
        case "aid": return e.kind === "aid" || e.kind === "request";
        case "tool calls": return e.kind === "tool_call";
        case "world": return !["action", "aid", "request", "tool_call"].includes(e.kind);
        default: return e.kind !== "tool_call" || !e.data?.skipped_llm;
      }
    });
    return f.slice(-(compact ? 60 : 250)).reverse();
  }, [events, filter, compact]);
  return (
    <div className={`card feed${compact ? " compact" : ""}`}>
      <div className="card-title"><span><span className="live-dot" /> Live feed</span><span className="muted small">{events.length} events</span></div>
      <SlideSeg options={FEED_FILTERS.map((f) => ({ k: f, n: label(f) }))} value={filter} onChange={setFilter} />
      <ul className="feed-list">
        {shown.length === 0 && <li className="muted small">No events yet. Press “Next day”.</li>}
        {shown.map((e, i) => (
          <li key={`${e.day}-${i}-${e.text.length}`} className={`ev ev-${e.kind}${e.data?.ok === false ? " rejected" : ""}`}
            onClick={() => e.agent_id && selectAgent(e.agent_id)}>
            <span className="ev-day">D{e.day}</span>
            <span className="ev-icon">{EV_ICON[e.kind] ?? "•"}</span>
            <span className="ev-text">{e.text}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
const EV_ICON: Record<string, string> = {
  aid: "🤝", request: "🙏", action: "›", tool_call: "⚙", disaster: "⚠", death: "✖", exit: "↗", illness: "🤒",
  recovery: "✚", payday: "💵", rent: "🏠", missed_rent: "!", day_end: "☾", system: "◆", ending: "■", job_return: "✔", alarm: "‼",
};

/* ------------------------------------------------------- inject + layers */
export function InjectCard() {
  const { run, inject, busy, state } = useStore();
  const [sev, setSev] = useState(2);
  const kinds: { k: string; name: string; icon: string }[] = [
    { k: "earthquake", name: "Zalzala (quake)", icon: "🏚️" }, { k: "job_loss", name: "Layoffs", icon: "⚒️" }, { k: "outbreak", name: "Bimari (outbreak)", icon: "🤒" },
  ];
  return (
    <div className="card inject">
      <div className="card-title"><span><Zap size={14} /> Inject event <small className="muted hold-hint">hold to trigger</small></span>
        <span className="sev">{[1, 2, 3].map((s) => <button key={s} className={sev === s ? "on" : ""} onClick={() => setSev(s)} title={`Severity ${s}`}>{s}</button>)}</span>
      </div>
      <div className="inject-row">
        {kinds.filter((k) => !run || run.event_kinds.includes(k.k)).map((k) => (
          <HoldButton key={k.k} className="inject-btn" disabled={busy || !!state?.ending_label} onConfirm={() => void inject(k.k, sev)}>
            <span>{k.icon}</span>{k.name}
          </HoldButton>
        ))}
      </div>
    </div>
  );
}

export function OverlayCard() {
  const { overlay, setOverlay } = useStore();
  const opts = [
    { k: "none", n: "Plain" }, { k: "wellness", n: "Wellness" }, { k: "patience", n: "Patience" }, { k: "food", n: "Food" }, { k: "cash", n: "Cash" },
  ] as const;
  return (
    <div className="card layers">
      <SlideSeg options={opts.map((o) => ({ k: o.k, n: o.n }))} value={overlay} onChange={setOverlay} />
      {overlay !== "none" && (
        <div className="legend status-legend">
          {(["good", "warning", "serious", "critical"] as Status[]).map((s) => <span key={s}><i style={{ background: STATUS_HEX[s] }} />{STATUS_LABEL[s]}</span>)}
        </div>
      )}
    </div>
  );
}


