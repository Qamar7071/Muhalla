import { ArrowDownRight, ArrowUpRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import type { AgentSnapshot } from "../api/types";
import { BarChart, LineChart, SERIES, Sparkline } from "../components/Charts";
import { TownMap } from "../components/TownMap";
import {
  AidCard, Avatar, DayControls, InjectCard, LiveFeed, OverlayCard, OverviewCard, StatusPill, WealthCard, WellbeingCard,
} from "../components/Widgets";
import { ITEM_LABEL, label, money, moneyShort, statusOf } from "../lib/format";
import { useStore } from "../state/store";
import { CountUp, useTilt } from "../lib/motion";

/* ------------------------------------------------------------- dashboard */
export function Dashboard() {
  return (
    <div className="dash">
      <TownMap rightInset={360} leftInset={330}>
        <div className="float-left">
          <DayControls />
          <LiveFeed compact />
        </div>
        <div className="float-right">
          <OverviewCard />
          <WellbeingCard />
          <AidCard />
          <WealthCard />
        </div>
        <div className="float-bottom">
          <OverlayCard />
          <InjectCard />
        </div>
      </TownMap>
    </div>
  );
}

/* ------------------------------------------------------------- residents (F4) */
function Bar({ v, max = 100 }: { v: number; max?: number }) {
  const st = statusOf(v, max);
  return <div className="mini-track"><div className={`meter-fill fill-${st}`} style={{ width: `${Math.max(3, (v / max) * 100)}%` }} /></div>;
}

export function AgentCard({ a, i = 0 }: { a: AgentSnapshot; i?: number }) {
  const { selectAgent, history } = useStore();
  const tilt = useTilt<HTMLButtonElement>();
  const cash = history.filter((h) => h.agent_id === a.agent_id).map((h) => h.cash_cents);
  const first = cash[0] ?? a.cash_cents;
  const up = a.cash_cents >= first;
  const rentDays = a.home_type === "apartment" ? 1200 / 7 : 0;
  const moneyDays = a.cash_cents / (133 + rentDays);
  return (
    <button ref={tilt} style={{ ["--i" as string]: i }} className={`card agent-card stagger-item${a.status !== "alive" ? " gone" : ""}`} onClick={() => selectAgent(a.agent_id)}>
      <div className="ac-head">
        <Avatar a={a} size={38} />
        <div>
          <b>{a.name}</b>
          <div className="muted small">{a.persona_tag} · {a.home_type === "apartment" ? "Haveli room" : a.home_type === "house" ? "Own ghar" : label(a.home_type)}{a.job_status === "locked_out" ? " · lost job" : ""}</div>
        </div>
        {a.status !== "alive" ? <StatusPill status="critical" text={label(a.status)} /> : a.is_ill ? <StatusPill status="serious" text="Ill" /> : null}
      </div>
      <div className="ac-cash">
        <div>
          <span className="muted small">Cash</span>
          <b><CountUp value={a.cash_cents} format={(v) => money(v)} /></b>
          <span className={`delta ${up ? "pos" : "neg"}`}>{up ? <ArrowUpRight size={12} /> : <ArrowDownRight size={12} />}{moneyShort(Math.abs(a.cash_cents - first))}</span>
        </div>
        <Sparkline values={cash} color={SERIES[0]} />
      </div>
      <div className="ac-stats">
        <span>Hunger</span><Bar v={a.food_days_left} max={9} /><em>{a.food_days_left}d food</em>
        <span>Wellness</span><Bar v={a.wellness} /><em>{a.wellness}</em>
        <span>Patience</span><Bar v={a.patience} /><em>{a.patience}</em>
        <span>Money</span><Bar v={Math.min(moneyDays, 30)} max={30} /><em>{moneyDays >= 30 ? "30d+" : `${moneyDays.toFixed(0)}d left`}</em>
      </div>
    </button>
  );
}

export function Residents() {
  const { state } = useStore();
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<"id" | "cash" | "wellness" | "patience" | "food">("id");
  const list = useMemo(() => {
    const l = (state?.agents ?? []).filter((a) => a.name.toLowerCase().includes(q.toLowerCase()) || a.persona_tag.includes(q.toLowerCase()));
    const key: Record<string, (a: AgentSnapshot) => number> = {
      id: (a) => a.agent_id, cash: (a) => -a.cash_cents, wellness: (a) => a.wellness, patience: (a) => a.patience, food: (a) => a.food_days_left,
    };
    return [...l].sort((a, b) => key[sort](a) - key[sort](b));
  }, [state, q, sort]);
  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Residents</h1><p className="muted">All 20 agents. Click a card for history, decisions and what happened to them.</p></div>
        <div className="toolbar">
          <label className="search"><Search size={14} /><input placeholder="Search role or trait" value={q} onChange={(e) => setQ(e.target.value)} /></label>
          <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}>
            <option value="id">Sort: id</option><option value="cash">Richest first</option><option value="wellness">Lowest wellness</option>
            <option value="patience">Lowest patience</option><option value="food">Hungriest</option>
          </select>
        </div>
      </div>
      <div className="agent-grid">{list.map((a, i) => <AgentCard key={a.agent_id} a={a} i={i} />)}</div>
    </div>
  );
}

/* ------------------------------------------------------------- ledger (F6) */
export function LedgerView() {
  const { ledger, requests, state, agentName, selectAgent } = useStore();
  const days = useMemo(() => [...new Set(ledger.map((l) => l.day))].sort((a, b) => b - a), [ledger]);
  const [day, setDay] = useState<number | "all">("all");
  const cur = day === "all" ? (days[0] ?? 0) : day;
  const rows = ledger.filter((l) => day === "all" ? l.day === cur : l.day === day);
  const nameOf = (acct: string) => state?.agents.find((a) => a.role_key === acct)?.name ?? (acct === "source" ? "Town source" : acct === "sink" ? "Outside town" : acct);
  const flows = rows.reduce((s, r) => s + r.amount_cents, 0);
  const open = requests.filter((r) => r.status === "open");
  return (
    <div className="page two-col">
      <section className="card">
        <div className="card-title">
          <span>Ledger · day {cur}</span>
          <select value={day} onChange={(e) => setDay(e.target.value === "all" ? "all" : Number(e.target.value))}>
            <option value="all">Latest day</option>
            {days.map((d) => <option key={d} value={d}>Day {d}</option>)}
          </select>
        </div>
        <p className="muted small">{rows.length} transactions moving {money(flows)}. Every line is one row in the SQLite ledger; total money never changes ({state?.money.ok ? "check passes" : "CHECK FAILED"}).</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>#</th><th>From</th><th>To</th><th>Reason</th><th className="num">Amount</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td className="muted">{r.id}</td><td>{nameOf(r.from_account)}</td><td>{nameOf(r.to_account)}</td>
                  <td><span className={`tag tag-${r.reason.split(/[ :]/)[0]}`}>{r.reason}</span></td>
                  <td className="num">{money(r.amount_cents)}</td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={5} className="muted">No money moved on this day.</td></tr>}
            </tbody>
          </table>
        </div>
      </section>
      <section className="card">
        <div className="card-title"><span>Help request board</span><span className="muted small">{open.length} open</span></div>
        <ul className="requests">
          {[...requests].reverse().map((r) => {
            const pctMet = Math.min(1, r.received_cents / r.amount_cents);
            return (
              <li key={r.request_id} className={`req req-${r.status}`}>
                <div className="req-top">
                  <button className="link" onClick={() => selectAgent(r.from_agent_id)}>{agentName(r.from_agent_id)}</button>
                  <span className="muted small">day {r.day_posted}</span>
                  <span className={`req-status ${r.status}`}>{label(r.status)}</span>
                </div>
                <div className="req-body">
                  <b>{money(r.amount_cents)}</b>
                  <span className="sev-dots" title={`Claimed severity ${r.claimed_severity} of 5`}>{[1, 2, 3, 4, 5].map((i) => <i key={i} className={i <= r.claimed_severity ? "on" : ""} />)}</span>
                  <span className="muted small">“{r.reason}”</span>
                </div>
                <div className="mini-track"><div className="meter-fill fill-good" style={{ width: `${pctMet * 100}%` }} /></div>
                <div className="muted small">{money(r.received_cents)} received{r.helpers.length ? ` from ${r.helpers.map((h) => agentName(h)).join(", ")}` : ""}</div>
              </li>
            );
          })}
          {requests.length === 0 && <li className="muted small">Nobody has asked for help yet.</li>}
        </ul>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------- market (F13) */
export function MarketView() {
  const { state, town, agentName } = useStore();
  const houses = town?.buildings.filter((b) => b.kind === "house") ?? [];
  const apts = town?.buildings.filter((b) => b.kind === "apartment") ?? [];
  return (
    <div className="page two-col">
      <section className="card">
        <div className="card-title"><span>Shop prices</span><span className="muted small">markup over wholesale</span></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Item</th><th>Seller</th><th className="num">Wholesale</th><th className="num">Price</th><th>Markup</th><th className="num">Stock</th></tr></thead>
            <tbody>
              {state?.prices.map((p) => {
                const markup = p.price_cents / p.wholesale_cents - 1;
                const seller = state.agents.find((a) => a.role_key === p.seller_role_key);
                return (
                  <tr key={p.item}>
                    <td><b>{ITEM_LABEL[p.item] ?? p.item}</b></td>
                    <td>{seller?.name}{seller?.status !== "alive" && <span className="neg"> (closed)</span>}</td>
                    <td className="num">{money(p.wholesale_cents)}</td>
                    <td className="num">{money(p.price_cents)}</td>
                    <td><div className="markup"><div className="mini-track"><div className={`meter-fill ${markup > 1 ? "fill-serious" : "fill-blue"}`} style={{ width: `${Math.min(100, markup * 50)}%` }} /></div><span>+{Math.round(markup * 100)}%</span></div></td>
                    <td className="num">{p.stock ?? "∞"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="muted small">Gouging is measured from this table once shopkeepers can set prices (engine task E26). Above +100% feels unfair to buyers and costs them patience.</p>
      </section>
      <section className="card">
        <div className="card-title"><span>Property</span><span className="muted small">{houses.length} houses · 22 apartments</span></div>
        <div className="prop-grid">
          {apts.map((b) => (
            <div key={b.id} className="prop">
              <b>{b.name}</b>
              <span className="muted small">Owner: {agentName(b.owner_id)}</span>
              <div className="units">{(b.units ?? []).map((u, i) => <i key={u} className={i < b.residents.length ? "occ" : ""} title={`Unit ${u}`} />)}</div>
              <span className="small">{b.residents.length}/{(b.units ?? []).length} let · condition {b.condition?.toFixed(0) ?? "—"}</span>
            </div>
          ))}
          {houses.map((b) => (
            <div key={b.id} className="prop">
              <b>{b.name}</b>
              <span className="muted small">{b.owner === "town" ? "For sale by the town" : `Owner: ${agentName(b.owner_id)}`}</span>
              <span className="small">{b.residents.length ? `Home of ${agentName(b.residents[0])}` : "Empty"}</span>
            </div>
          ))}
        </div>
        <p className="muted small">Buying, selling and rent changes arrive with engine task E18.</p>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------- analytics (F15) */
export function AnalyticsView() {
  const { metrics, history, events } = useStore();
  const days = metrics.map((m) => m.day);
  const byDay = useMemo(() => {
    const m = new Map<number, { w: number; p: number; f: number; n: number }>();
    history.forEach((h) => {
      if (h.status !== "alive") return;
      const r = m.get(h.day) ?? { w: 0, p: 0, f: 0, n: 0 };
      r.w += h.wellness; r.p += h.patience; r.f += h.food_days_left; r.n += 1;
      m.set(h.day, r);
    });
    return days.map((d) => m.get(d) ?? { w: 0, p: 0, f: 0, n: 1 });
  }, [history, days]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    events.filter((e) => e.kind === "action").forEach((e) => { const k = String(e.data?.action); c[k] = (c[k] ?? 0) + 1; });
    return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [events]);
  const rejected = events.filter((e) => e.kind === "action" && e.data?.ok === false).length;
  const { requests } = useStore();
  const last = metrics[metrics.length - 1];
  const answered = requests.length ? requests.filter((r) => r.received_cents > 0).length / requests.length : 0;
  const kpis = [
    { icon: "☀️", label: "Days lived", value: last?.day ?? 0, format: (v: number) => Math.round(v).toString() },
    { icon: "🏡", label: "Neighbours in the village", value: last?.alive_count ?? 0, format: (v: number) => Math.round(v).toString() },
    { icon: "🤝", label: "Aid given in total", value: metrics.reduce((s, m) => s + m.aid_given_cents, 0), format: (v: number) => moneyShort(v) },
    { icon: "🙏", label: "Help requests answered", value: answered * 100, format: (v: number) => `${Math.round(v)}%` },
    { icon: "⚖️", label: "Inequality (Gini)", value: last?.gini ?? 0, format: (v: number) => v.toFixed(2) },
  ];
  return (
    <div className="page">
      <div className="page-head"><div><h1>Analytics</h1><p className="muted">How the village changes over the run. Hover any chart for exact values.</p></div></div>
      <div className="kpis">
        {kpis.map((k, i) => (
          <div key={k.label} className="card kpi stagger-item" style={{ ["--i" as string]: i }}>
            <span className="kpi-icon">{k.icon}</span>
            <b><CountUp value={k.value} format={k.format} /></b>
            <span>{k.label}</span>
          </div>
        ))}
      </div>
      <div className="grid-2 bento">
        <section className="card"><div className="card-title"><span>Average wellbeing of residents</span></div>
          <LineChart x={days} yMax={100} height={220} series={[
            { name: "Wellness", color: SERIES[0], values: byDay.map((r) => Math.round(r.w / r.n)) },
            { name: "Patience", color: SERIES[1], values: byDay.map((r) => Math.round(r.p / r.n)) },
          ]} />
        </section>
        <section className="card"><div className="card-title"><span>Inequality (Gini, 0 = equal)</span></div>
          <LineChart x={days} yMax={1} height={220} area format={(v) => v.toFixed(2)} series={[{ name: "Gini", color: SERIES[0], values: metrics.map((m) => m.gini) }]} />
        </section>
        <section className="card"><div className="card-title"><span>Aid given per day</span></div>
          <BarChart labels={days.filter((d) => d > 0)} values={metrics.filter((m) => m.day > 0).map((m) => m.aid_given_cents)} height={200} format={(v) => moneyShort(v)} title="Aid given" minMax={1000} />
        </section>
        <section className="card"><div className="card-title"><span>Residents still in town</span></div>
          <LineChart x={days} yMax={20} height={200} series={[{ name: "Residents", color: SERIES[0], values: metrics.map((m) => m.alive_count) }]} />
        </section>
        <section className="card"><div className="card-title"><span>Share of wealth held by the richest 20%</span></div>
          <LineChart x={days} yMax={1} height={200} format={(v) => `${Math.round(v * 100)}%`} series={[{ name: "Top 20% share", color: SERIES[1], values: metrics.map((m) => m.top_wealth_share) }]} />
        </section>
        <section className="card"><div className="card-title"><span>Actions chosen</span><span className="muted small">{rejected} rejected by the engine</span></div>
          <div className="hbars">
            {counts.map(([k, v]) => (
              <div key={k} className="hbar"><span>{label(k)}</span><div className="mini-track"><div className="meter-fill fill-blue" style={{ width: `${(v / (counts[0]?.[1] || 1)) * 100}%` }} /></div><b>{v}</b></div>
            ))}
            {counts.length === 0 && <p className="muted small">No actions yet.</p>}
          </div>
        </section>
      </div>
    </div>
  );
}
