import type {
  AgentDetail, DayResult, HelpRequest, HistoryPoint, LedgerLine, MetricsSnapshot, RunInfo,
  TownLayout, TownSnapshot, WorldEvent,
} from "./types";

// F9: one variable switches fixtures <-> real API.
export const USE_FIXTURES = import.meta.env.VITE_USE_FIXTURES === "true";
const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";

type Fixtures = {
  run: RunInfo; state: TownSnapshot; town: TownLayout; metrics: MetricsSnapshot[];
  history: HistoryPoint[]; events: WorldEvent[]; ledger: LedgerLine[]; requests: HelpRequest[];
  agents: Record<string, AgentDetail>;
};
let fixtures: Promise<Fixtures> | null = null;
const fx = () => (fixtures ??= import("./fixtures.json").then((m) => m.default as unknown as Fixtures));

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(BASE + path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* not json */ }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}
const post = <T,>(path: string, body?: unknown) =>
  http<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });

const readonly = () => Promise.reject(new Error("Fixture mode is read-only. Set VITE_USE_FIXTURES=false to drive the real engine."));

export const api = {
  run: () => (USE_FIXTURES ? fx().then((f) => f.run) : http<RunInfo>("/run")),
  state: () => (USE_FIXTURES ? fx().then((f) => f.state) : http<TownSnapshot>("/state")),
  town: () => (USE_FIXTURES ? fx().then((f) => f.town) : http<TownLayout>("/town")),
  metrics: () => (USE_FIXTURES ? fx().then((f) => f.metrics) : http<MetricsSnapshot[]>("/metrics")),
  history: () => (USE_FIXTURES ? fx().then((f) => f.history) : http<HistoryPoint[]>("/history")),
  events: () => (USE_FIXTURES ? fx().then((f) => f.events) : http<WorldEvent[]>("/events?limit=800")),
  ledger: (day?: number) =>
    USE_FIXTURES
      ? fx().then((f) => (day === undefined ? f.ledger : f.ledger.filter((l) => l.day === day)))
      : http<LedgerLine[]>(`/ledger?limit=600${day === undefined ? "" : `&day=${day}`}`),
  requests: () => (USE_FIXTURES ? fx().then((f) => f.requests) : http<HelpRequest[]>("/requests")),
  agent: (id: number) => (USE_FIXTURES ? fx().then((f) => f.agents[String(id)]) : http<AgentDetail>(`/agents/${id}`)),
  nextDay: () => (USE_FIXTURES ? readonly() : post<DayResult>("/day/next")),
  play: (speed_seconds: number) => (USE_FIXTURES ? readonly() : post<RunInfo>("/run/play", { speed_seconds })),
  pause: () => (USE_FIXTURES ? readonly() : post<RunInfo>("/run/pause")),
  reset: (body: { seed?: number; mode?: string; scenario?: string | null; max_days?: number }) =>
    USE_FIXTURES ? readonly() : post<RunInfo>("/run/reset", body),
  inject: (kind: string, severity: number) =>
    USE_FIXTURES ? readonly() : post<DayResult>("/events/inject", { kind, severity }),
  /** F7: live feed. Returns a close function. */
  stream: (
    onEvent: (e: WorldEvent, live: boolean) => void,
    onReset: () => void,
    onStatus: (ok: boolean) => void,
    onOpen: () => void,
  ) => {
    if (USE_FIXTURES) {
      onStatus(true);
      return () => {};
    }
    const es = new EventSource(`${BASE}/stream`);
    let live = false;
    es.onopen = () => { live = false; onStatus(true); onOpen(); };   // every (re)connect replays the run
    es.onerror = () => onStatus(false);
    es.onmessage = (m) => {
      try { onEvent(JSON.parse(m.data), live); } catch { /* ignore */ }
    };
    es.addEventListener("ready", () => { live = true; });
    es.addEventListener("reset", () => { live = true; onReset(); });
    return () => es.close();
  },
};
