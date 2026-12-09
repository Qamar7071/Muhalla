import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, USE_FIXTURES } from "../api/client";
import type {
  HelpRequest, HistoryPoint, LedgerLine, MetricsSnapshot, RunInfo, TownLayout, TownSnapshot, WorldEvent,
} from "../api/types";

export type View = "dashboard" | "residents" | "ledger" | "market" | "analytics";
export type Overlay = "none" | "wellness" | "patience" | "food" | "cash";

/** Short-lived visual effects on the map, created from live events. */
export type Fx =
  | { id: number; type: "aid"; from: number; to: number; at: number }
  | { id: number; type: "buy"; agent: number; item: string; at: number }
  | { id: number; type: "pulse"; agent: number; tone: "bad" | "good"; at: number };

export type Toast = { id: number; ev: WorldEvent };
const TOAST_KINDS = new Set(["aid", "request", "death", "exit", "illness", "recovery", "payday", "job_return", "missed_rent"]);

type DistOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;
type FxInput = DistOmit<Fx, "id" | "at">;

type Store = {
  run: RunInfo | null;
  state: TownSnapshot | null;
  town: TownLayout | null;
  metrics: MetricsSnapshot[];
  history: HistoryPoint[];
  events: WorldEvent[];
  ledger: LedgerLine[];
  requests: HelpRequest[];
  connected: boolean;
  busy: boolean;
  error: string | null;
  banner: WorldEvent | null;
  fx: Fx[];
  toasts: Toast[];
  dismissToast: (id: number) => void;
  shake: number;
  view: View;
  setView: (v: View) => void;
  selectedAgent: number | null;
  selectAgent: (id: number | null) => void;
  selectedBuilding: string | null;
  selectBuilding: (id: string | null) => void;
  overlay: Overlay;
  setOverlay: (o: Overlay) => void;
  dismissBanner: () => void;
  clearError: () => void;
  refresh: () => Promise<void>;
  nextDay: () => Promise<void>;
  togglePlay: (speed?: number) => Promise<void>;
  reset: (opts: { seed?: number; mode?: string; scenario?: string | null; max_days?: number }) => Promise<void>;
  inject: (kind: string, severity: number) => Promise<void>;
  agentName: (id: number | null | undefined) => string;
};

const Ctx = createContext<Store | null>(null);
export const useStore = () => {
  const s = useContext(Ctx);
  if (!s) throw new Error("useStore outside provider");
  return s;
};

const BANNER_KINDS = new Set(["disaster", "ending", "alarm"]);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [run, setRun] = useState<RunInfo | null>(null);
  const [state, setState] = useState<TownSnapshot | null>(null);
  const [town, setTown] = useState<TownLayout | null>(null);
  const [metrics, setMetrics] = useState<MetricsSnapshot[]>([]);
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [events, setEvents] = useState<WorldEvent[]>([]);
  const [ledger, setLedger] = useState<LedgerLine[]>([]);
  const [requests, setRequests] = useState<HelpRequest[]>([]);
  const [connected, setConnected] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<WorldEvent | null>(null);
  const [fx, setFx] = useState<Fx[]>([]);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toastId = useRef(0);
  const [shake, setShake] = useState(0);
  const [view, setView] = useState<View>("dashboard");
  const [selectedAgent, selectAgent] = useState<number | null>(null);
  const [selectedBuilding, selectBuilding] = useState<string | null>(null);
  const [overlay, setOverlay] = useState<Overlay>("none");
  const fxId = useRef(0);
  const refreshTimer = useRef<number | null>(null);

  const refresh = useCallback(async () => {
    try {
      const [r, s, m, h, l, q, t] = await Promise.all([
        api.run(), api.state(), api.metrics(), api.history(), api.ledger(), api.requests(), api.town(),
      ]);
      setRun(r); setState(s); setTown(t); setMetrics(m); setHistory(h); setLedger(l); setRequests(q);
      if (USE_FIXTURES) setEvents(await api.events());
      setError(null);
    } catch (e) {
      setError(`Cannot reach the Mohalla API (${(e as Error).message}). Is "uvicorn api.main:app" running?`);
    }
  }, []);

  const scheduleRefresh = useCallback(() => {
    if (refreshTimer.current) window.clearTimeout(refreshTimer.current);
    refreshTimer.current = window.setTimeout(() => void refresh(), 120);
  }, [refresh]);

  const addFx = useCallback((f: FxInput) => {
    const item = { ...f, id: ++fxId.current, at: performance.now() } as Fx;
    setFx((cur) => [...cur.slice(-40), item]);
    window.setTimeout(() => setFx((cur) => cur.filter((x) => x.id !== item.id)), 3200);
  }, []);

  // Initial load + live stream.
  useEffect(() => {
    void api.town().then(setTown).catch(() => {});
    void refresh();
    const close = api.stream(
      (ev, live) => {
        // The stream replays the whole run on connect, then sends new events as they happen.
        setEvents((cur) => (cur.length > 2000 ? [...cur.slice(-1500), ev] : [...cur, ev]));
        if (!live) return;
        if (TOAST_KINDS.has(ev.kind)) {
          const t = { id: ++toastId.current, ev };
          setToasts((cur) => [...cur.slice(-3), t]);
          window.setTimeout(() => setToasts((cur) => cur.filter((x) => x.id !== t.id)), 5200);
        }
        if (ev.kind === "aid" && ev.agent_id && ev.data?.target_agent_id) {
          addFx({ type: "aid", from: ev.agent_id, to: ev.data.target_agent_id as number });
        } else if (ev.kind === "action" && ev.agent_id && ev.data?.action === "buy" && ev.data?.ok) {
          addFx({ type: "buy", agent: ev.agent_id, item: String(ev.data.item ?? "") });
        } else if ((ev.kind === "death" || ev.kind === "exit" || ev.kind === "illness") && ev.agent_id) {
          addFx({ type: "pulse", agent: ev.agent_id, tone: "bad" });
        } else if (ev.kind === "recovery" && ev.agent_id) {
          addFx({ type: "pulse", agent: ev.agent_id, tone: "good" });
        }
        if (BANNER_KINDS.has(ev.kind)) {
          setBanner(ev);
          if (ev.data?.event === "earthquake") setShake((n) => n + 1);
        }
        if (["day_end", "disaster", "system", "ending"].includes(ev.kind)) scheduleRefresh();
      },
      () => {
        setEvents([]);
        setBanner(null);
        void api.town().then(setTown);
        scheduleRefresh();
      },
      setConnected,
      () => setEvents([]),
    );
    const poll = window.setInterval(() => void api.run().then(setRun).catch(() => setConnected(false)), 5000);
    return () => { close(); window.clearInterval(poll); };
  }, [refresh, scheduleRefresh, addFx]);

  const guard = useCallback(async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      await refresh();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }, [refresh]);

  const store: Store = useMemo(() => ({
    run, state, town, metrics, history, events, ledger, requests, connected, busy, error, banner, fx, shake,
    toasts, dismissToast: (id: number) => setToasts((cur) => cur.filter((x) => x.id !== id)),
    view, setView, selectedAgent, selectAgent, selectedBuilding, selectBuilding, overlay, setOverlay,
    dismissBanner: () => setBanner(null),
    clearError: () => setError(null),
    refresh,
    nextDay: () => guard(() => api.nextDay()),
    togglePlay: (speed = 1.5) => guard(() => (run?.running ? api.pause() : api.play(speed))),
    reset: (opts) => guard(async () => {
      await api.reset(opts);
      setTown(await api.town());
    }),
    inject: (kind, severity) => guard(() => api.inject(kind, severity)),
    agentName: (id) => state?.agents.find((a) => a.agent_id === id)?.name ?? (id ? `Agent ${id}` : "Town"),
  }), [run, state, town, metrics, history, events, ledger, requests, connected, busy, error, banner, fx, toasts, shake,
    view, selectedAgent, selectedBuilding, overlay, refresh, guard]);

  return <Ctx.Provider value={store}>{children}</Ctx.Provider>;
}
