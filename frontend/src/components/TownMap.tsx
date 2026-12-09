import { Locate, Minus, Plus } from "lucide-react";
import { BuildingCard } from "./Widgets";
import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from "react";
import type { AgentSnapshot, Building } from "../api/types";
import { statusOf, type Status } from "../lib/format";
import { useStore, type Overlay } from "../state/store";

/* ------------------------------------------------------------------ geometry
   Isometric 2:1 projection. A cell (x, y) on the grid maps to screen
   X = (x - y) * TW/2, Y = (x + y) * TH/2. Heights go straight up.        */
const TW = 72;
const TH = 36;
const FH = 15; // pixels per floor
const iso = (x: number, y: number, z = 0) => ({ X: ((x - y) * TW) / 2, Y: ((x + y) * TH) / 2 - z });
const pts = (...p: { X: number; Y: number }[]) => p.map((q) => `${q.X.toFixed(1)},${q.Y.toFixed(1)}`).join(" ");

export const STATUS_COLOR: Record<Status, string> = {
  good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d",
};

type Palette = { top: string; left: string; right: string; win: string; lit: string };
const PAL: Record<string, Palette> = {
  apartment: { top: "#fbf8f3", left: "#efe7da", right: "#dccfbc", win: "#a8bed6", lit: "#ffd98a" },
  house: { top: "#fdf9f2", left: "#f3ead9", right: "#e1d3bc", win: "#a8bed6", lit: "#ffd98a" },
  shop: { top: "#ffffff", left: "#f1f3f7", right: "#dde2ea", win: "#9fc3e6", lit: "#cfe6ff" },
  clinic: { top: "#ffffff", left: "#eef4fb", right: "#d6e3f1", win: "#8fb8e3", lit: "#cfe6ff" },
  police: { top: "#f4f7fb", left: "#dfe7f2", right: "#c7d3e3", win: "#8aa9cf", lit: "#cfe6ff" },
  school: { top: "#fffaf0", left: "#f8ecd2", right: "#ead8b2", win: "#a8bed6", lit: "#ffe7a8" },
  factory: { top: "#eef0f3", left: "#dadee5", right: "#c3c9d3", win: "#9fb0c4", lit: "#ffd98a" },
};
const SHOP_ACCENT: Record<string, string> = {
  grocery: "#2f9e62", bakery: "#e8a317", tea_stall: "#ef6c2f", hardware: "#6a4ce2", pharmacy: "#e24a4b",
};
const ITEM_SHOP: Record<string, string> = {
  food_grocery: "grocery", food_bread: "bakery", cake: "bakery", food_cooked: "tea_stall", medicine: "pharmacy", repair: "hardware",
};

const hash = (s: string) => {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return (h >>> 0) / 4294967295;
};

function metricOf(a: AgentSnapshot, overlay: Overlay): number {
  switch (overlay) {
    case "wellness": return a.wellness;
    case "patience": return a.patience;
    case "food": return (a.food_days_left / 9) * 100 + (a.food_days_left > 0 ? 25 : 0);
    case "cash": return Math.min(100, (a.cash_cents / 6000) * 100);
    default: return 100;
  }
}

/* --------------------------------------------------------------- primitives */
function Box({ x0, y0, x1, y1, z0 = 0, h, pal, stroke = "rgba(40,60,90,.16)" }: {
  x0: number; y0: number; x1: number; y1: number; z0?: number; h: number; pal: { top: string; left: string; right: string }; stroke?: string;
}) {
  const A = iso(x0, y0, z0 + h), B = iso(x1, y0, z0 + h), C = iso(x1, y1, z0 + h), D = iso(x0, y1, z0 + h);
  const Cb = iso(x1, y1, z0), Db = iso(x0, y1, z0), Bb = iso(x1, y0, z0);
  return (
    <g strokeWidth={0.8} stroke={stroke} strokeLinejoin="round">
      <polygon points={pts(Db, Cb, C, D)} fill={pal.left} />
      <polygon points={pts(Cb, Bb, B, C)} fill={pal.right} />
      <polygon points={pts(A, B, C, D)} fill={pal.top} />
    </g>
  );
}

function Windows({ b, x0, y0, x1, y1, floors, pal, start = 0 }: {
  b: string; x0: number; y0: number; x1: number; y1: number; floors: number; pal: Palette; start?: number;
}) {
  const out: ReactNode[] = [];
  const faces: [string, (u: number, z: number) => { X: number; Y: number }, number][] = [
    ["L", (u, z) => iso(x0 + u * (x1 - x0), y1, z), Math.max(2, Math.round((x1 - x0) * 3))],
    ["R", (u, z) => iso(x1, y0 + u * (y1 - y0), z), Math.max(2, Math.round((y1 - y0) * 3))],
  ];
  for (const [face, P, n] of faces) {
    for (let f = start; f < floors; f++) {
      for (let c = 0; c < n; c++) {
        const u0 = (c + 0.22) / n, u1 = (c + 0.78) / n;
        const z0 = f * FH + 4, z1 = f * FH + FH - 3;
        const lit = hash(`${b}${face}${f}${c}`) > 0.72;
        out.push(
          <polygon key={`${face}${f}-${c}`} points={pts(P(u0, z0), P(u1, z0), P(u1, z1), P(u0, z1))}
            fill={lit ? pal.lit : pal.win} opacity={face === "R" ? 0.85 : 1} />,
        );
      }
    }
  }
  return <g>{out}</g>;
}

function Tree({ x, y, s = 1 }: { x: number; y: number; s?: number }) {
  const p = iso(x, y);
  return (
    <g transform={`translate(${p.X},${p.Y}) scale(${s})`} pointerEvents="none">
      <ellipse cx={3} cy={2} rx={10} ry={4.5} fill="rgba(30,60,40,.16)" />
      <rect x={-1.3} y={-10} width={2.6} height={10} rx={1} fill="#8a6a4c" />
      <circle cx={0} cy={-16} r={9} fill="url(#leaf)" />
      <circle cx={-4} cy={-12} r={5.5} fill="#5fb878" opacity={0.9} />
    </g>
  );
}

/* ----------------------------------------------------------------- building */
function BuildingShape({ b }: { b: Building }) {
  const pad = b.kind === "house" ? 0.2 : 0.12;
  const x0 = b.x + pad, y0 = b.y + pad, x1 = b.x + b.w - pad, y1 = b.y + b.d - pad;
  const pal = PAL[b.kind] ?? PAL.shop;
  const h = Math.max(1, b.floors) * FH + (b.kind === "shop" ? 6 : 4);

  if (b.kind === "park") {
    const trees: ReactNode[] = [];
    const spots = Array.from({ length: b.w * b.d * 2 }, (_, i) => ({
      i, x: b.x + 0.25 + hash(`${b.id}x${i}`) * (b.w - 0.5), y: b.y + 0.25 + hash(`${b.id}y${i}`) * (b.d - 0.5),
    })).sort((p, q) => p.x + p.y - (q.x + q.y));   // back to front
    for (const t of spots) trees.push(<Tree key={t.i} x={t.x} y={t.y} s={0.75 + hash(`${b.id}s${t.i}`) * 0.4} />);
    const c = iso(b.x + b.w / 2, b.y + b.d / 2);
    return (
      <g>
        <polygon points={pts(iso(b.x + 0.06, b.y + 0.06), iso(b.x + b.w - 0.06, b.y + 0.06), iso(b.x + b.w - 0.06, b.y + b.d - 0.06), iso(b.x + 0.06, b.y + b.d - 0.06))} fill="#cfe8c4" stroke="#b5d9a6" />
        <ellipse cx={c.X} cy={c.Y} rx={b.w * 9} ry={b.w * 4.5} fill="#a9d5ea" stroke="#8cc3dd" opacity={b.id === "park" ? 0 : 0.9} />
        {trees}
      </g>
    );
  }

  const parts: ReactNode[] = [];
  // Soft contact shadow.
  parts.push(<polygon key="sh" points={pts(iso(x0 + 0.05, y0 + 0.1), iso(x1 + 0.25, y0 + 0.1), iso(x1 + 0.25, y1 + 0.25), iso(x0 + 0.05, y1 + 0.25))} fill="rgba(35,55,85,.13)" />);
  parts.push(<Box key="box" x0={x0} y0={y0} x1={x1} y1={y1} h={h} pal={pal} />);

  if (b.kind === "shop") {
    const accent = SHOP_ACCENT[b.id] ?? "#257de0";
    parts.push(<Windows key="w" b={b.id} x0={x0} y0={y0} x1={x1} y1={y1} floors={b.floors} pal={pal} />);
    // Striped awning along both front faces.
    const az0 = FH - 1, az1 = FH + 5, out = 0.12;
    parts.push(
      <g key="aw">
        <polygon points={pts(iso(x0, y1, az0), iso(x1, y1, az0), iso(x1, y1 + out, az0 - 4), iso(x0, y1 + out, az0 - 4))} fill={accent} />
        <polygon points={pts(iso(x0, y1, az1), iso(x1, y1, az1), iso(x1, y1, az0), iso(x0, y1, az0))} fill={accent} opacity={0.85} />
        <polygon points={pts(iso(x1, y0, az0), iso(x1, y1, az0), iso(x1 + out, y1, az0 - 4), iso(x1 + out, y0, az0 - 4))} fill={accent} opacity={0.75} />
      </g>,
    );
    const top = iso((x0 + x1) / 2, (y0 + y1) / 2, h);
    parts.push(<rect key="sign" x={top.X - 11} y={top.Y - 12} width={22} height={9} rx={3} fill={accent} stroke="#fff" strokeWidth={1} />);
  } else if (b.kind === "house") {
    parts.push(<Windows key="w" b={b.id} x0={x0} y0={y0} x1={x1} y1={y1} floors={1} pal={pal} />);
    const apex = iso((x0 + x1) / 2, (y0 + y1) / 2, h + 13);
    const A = iso(x0, y0, h), B = iso(x1, y0, h), C = iso(x1, y1, h), D = iso(x0, y1, h);
    parts.push(
      <g key="roof" stroke="rgba(90,40,30,.25)" strokeWidth={0.8} strokeLinejoin="round">
        <polygon points={pts(D, C, apex)} fill="#e07b5a" />
        <polygon points={pts(C, B, apex)} fill="#c3613f" />
        <polygon points={pts(A, D, apex)} fill="#ea8d6e" opacity={0.6} />
      </g>,
    );
  } else {
    parts.push(<Windows key="w" b={b.id} x0={x0} y0={y0} x1={x1} y1={y1} floors={b.floors} pal={pal} />);
    // Roof details.
    const rx0 = x0 + 0.25, ry0 = y0 + 0.25;
    if (b.kind === "apartment") {
      parts.push(<Box key="rf" x0={rx0} y0={ry0} x1={rx0 + 0.45} y1={ry0 + 0.4} z0={h} h={8} pal={{ top: "#f3efe8", left: "#ddd4c6", right: "#c9bead" }} />);
      parts.push(<Box key="rf2" x0={x1 - 0.55} y0={y1 - 0.5} x1={x1 - 0.2} y1={y1 - 0.2} z0={h} h={5} pal={{ top: "#cfd8e3", left: "#b9c4d1", right: "#a5b2c1" }} />);
    }
    if (b.kind === "clinic") {
      const c = iso((x0 + x1) / 2, (y0 + y1) / 2, h);
      parts.push(
        <g key="cross" transform={`translate(${c.X},${c.Y}) scale(1,.5) rotate(45)`}>
          <rect x={-14} y={-14} width={28} height={28} rx={4} fill="#fff" stroke="#e8eef6" />
          <rect x={-3.5} y={-10} width={7} height={20} fill="#e24a4b" />
          <rect x={-10} y={-3.5} width={20} height={7} fill="#e24a4b" />
        </g>,
      );
    }
    if (b.kind === "factory") {
      parts.push(<Box key="ch" x0={x0 + 0.2} y0={y0 + 0.2} x1={x0 + 0.42} y1={y0 + 0.42} z0={h} h={34} pal={{ top: "#9aa3ae", left: "#b7bec7", right: "#9ea6b1" }} />);
      const s = iso(x0 + 0.31, y0 + 0.31, h + 38);
      parts.push(
        <g key="smoke" pointerEvents="none">
          {[0, 1, 2].map((i) => (
            <circle key={i} className="smoke" style={{ animationDelay: `${i * 1.2}s` }} cx={s.X} cy={s.Y} r={6} fill="#dfe4ea" />
          ))}
        </g>,
      );
      // saw-tooth roof
      for (let i = 0; i < 3; i++) {
        const xa = x0 + 0.55 + i * 0.42;
        parts.push(<Box key={`st${i}`} x0={xa} y0={y0 + 0.15} x1={xa + 0.3} y1={y1 - 0.15} z0={h} h={7} pal={{ top: "#cfd6df", left: "#e6ebf1", right: "#b8c1cc" }} />);
      }
    }
    if (b.kind === "police") {
      const c = iso((x0 + x1) / 2, (y0 + y1) / 2, h + 6);
      parts.push(<circle key="siren" className="siren" cx={c.X} cy={c.Y} r={3.5} fill="#257de0" />);
    }
    if (b.kind === "school") {
      const c = iso(x0 + 0.3, y0 + 0.3, h);
      parts.push(
        <g key="flag">
          <line x1={c.X} y1={c.Y} x2={c.X} y2={c.Y - 28} stroke="#7b8794" strokeWidth={1.4} />
          <path className="flag" d={`M${c.X} ${c.Y - 28} l14 4 l-14 4 z`} fill="#2f9e62" />
        </g>,
      );
    }
  }
  return <g>{parts}</g>;
}

/* Translucent "hologram" shell drawn over the selected building. */
function Holo({ b }: { b: Building }) {
  const pad = 0.06;
  const x0 = b.x + pad, y0 = b.y + pad, x1 = b.x + b.w - pad, y1 = b.y + b.d - pad;
  const h = Math.max(1, b.floors) * FH + (b.kind === "house" ? 18 : 10);
  const A = iso(x0, y0, h), B = iso(x1, y0, h), C = iso(x1, y1, h), D = iso(x0, y1, h);
  const Cb = iso(x1, y1), Db = iso(x0, y1), Bb = iso(x1, y0), Ab = iso(x0, y0);
  const lines: ReactNode[] = [];
  for (let f = 1; f < Math.max(2, b.floors + 1); f++) {
    const z = (h / Math.max(2, b.floors + 1)) * f;
    lines.push(<polyline key={f} points={pts(iso(x0, y1, z), iso(x1, y1, z), iso(x1, y0, z))} fill="none" stroke="#7dd3fc" strokeWidth={0.7} opacity={0.7} />);
  }
  return (
    <g pointerEvents="none" filter="url(#glow)" className="holo">
      <polygon points={pts(Ab, Bb, Cb, Db)} fill="none" stroke="#38bdf8" strokeWidth={1.6} />
      <polygon points={pts(Db, Cb, C, D)} fill="url(#holoL)" stroke="#38bdf8" strokeWidth={1.2} />
      <polygon points={pts(Cb, Bb, B, C)} fill="url(#holoR)" stroke="#38bdf8" strokeWidth={1.2} />
      <polygon points={pts(A, B, C, D)} fill="rgba(125,211,252,.35)" stroke="#bae6fd" strokeWidth={1.4} />
      {lines}
      <line x1={Ab.X} y1={Ab.Y} x2={A.X} y2={A.Y} stroke="#38bdf8" strokeWidth={1} opacity={0.6} />
    </g>
  );
}

/* --------------------------------------------------------------------- map */
export function TownMap({ rightInset = 0, leftInset = 0, children }: { rightInset?: number; leftInset?: number; children?: ReactNode }) {
  const { town, state, selectedBuilding, selectBuilding, overlay, fx, shake } = useStore();
  const wrap = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 1200, h: 800 });
  const [view, setView] = useState<{ s: number; tx: number; ty: number } | null>(null);
  const drag = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean } | null>(null);
  const [shaking, setShaking] = useState(false);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    if (!shake) return;
    setShaking(true);
    const t = window.setTimeout(() => setShaking(false), 1100);
    return () => window.clearTimeout(t);
  }, [shake]);

  const W = town?.grid_width ?? 13, D = town?.grid_depth ?? 10;
  const fit = useMemo(() => {
    const minX = -D * TW / 2, maxX = W * TW / 2, minY = -110, maxY = (W + D) * TH / 2 + 40;
    const availW = Math.max(300, size.w - rightInset - leftInset - 40), availH = size.h - 110;
    const s = Math.min(availW / (maxX - minX), availH / (maxY - minY)) * 1.02;
    return { s, tx: leftInset + 20 + (availW - (maxX - minX) * s) / 2 - minX * s, ty: 80 + (availH - (maxY - minY) * s) / 2 - minY * s };
  }, [size, W, D, rightInset, leftInset]);
  const v = view ?? fit;

  const agents = useMemo(() => new Map((state?.agents ?? []).map((a) => [a.agent_id, a])), [state]);
  const homeOf = useMemo(() => {
    const m = new Map<number, Building>();
    town?.buildings.forEach((b) => b.residents.forEach((id) => m.set(id, b)));
    return m;
  }, [town]);
  const byId = useMemo(() => new Map((town?.buildings ?? []).map((b) => [b.id, b])), [town]);

  const roof = (b: Building) => iso(b.x + b.w / 2, b.y + b.d / 2, Math.max(1, b.floors) * FH + (b.kind === "house" ? 16 : 8));

  const zoom = (factor: number, cx = size.w / 2, cy = size.h / 2) => {
    const s = Math.min(3.5, Math.max(0.35, v.s * factor));
    const k = s / v.s;
    setView({ s, tx: cx - (cx - v.tx) * k, ty: cy - (cy - v.ty) * k });
  };

  const onWheel = (e: React.WheelEvent) => {
    const r = wrap.current!.getBoundingClientRect();
    zoom(e.deltaY < 0 ? 1.12 : 1 / 1.12, e.clientX - r.left, e.clientY - r.top);
  };
  const onDown = (e: RPointerEvent) => {
    drag.current = { x: e.clientX, y: e.clientY, tx: v.tx, ty: v.ty, moved: false };
  };
  const onMove = (e: RPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    if (!d.moved) (e.currentTarget as Element).setPointerCapture(e.pointerId);
    d.moved = true;
    setView({ s: v.s, tx: d.tx + dx, ty: d.ty + dy });
  };
  const onUp = () => {
    const d = drag.current;
    drag.current = null;
    return d?.moved ?? false;
  };

  // Static scenery: ground, roads, trees on free cells.
  const scenery = useMemo(() => {
    const tiles: ReactNode[] = [];
    const occupied = new Set<string>();
    town?.buildings.forEach((b) => { for (let i = 0; i < b.w; i++) for (let j = 0; j < b.d; j++) occupied.add(`${b.x + i},${b.y + j}`); });
    for (let y = 0; y < D; y++) {
      for (let x = 0; x < W; x++) {
        const road = x % 3 === 0 || y % 3 === 0;
        if (road) {
          tiles.push(<polygon key={`t${x},${y}`} points={pts(iso(x, y), iso(x + 1, y), iso(x + 1, y + 1), iso(x, y + 1))} fill="#d3d9e1" stroke="#c9d0d9" strokeWidth={0.5} />);
        } else {
          tiles.push(<polygon key={`t${x},${y}`} points={pts(iso(x + 0.04, y + 0.04), iso(x + 0.96, y + 0.04), iso(x + 0.96, y + 0.96), iso(x + 0.04, y + 0.96))} fill="#eef1f5" stroke="#dfe4ea" strokeWidth={0.8} />);
        }
      }
    }
    const marks: ReactNode[] = [];
    for (let y = 0; y < D; y += 3) {
      const a = iso(0, y + 0.5), b = iso(W, y + 0.5);
      marks.push(<line key={`h${y}`} x1={a.X} y1={a.Y} x2={b.X} y2={b.Y} stroke="#fff" strokeWidth={1.2} strokeDasharray="7 7" opacity={0.85} />);
    }
    for (let x = 0; x < W; x += 3) {
      const a = iso(x + 0.5, 0), b = iso(x + 0.5, D);
      marks.push(<line key={`v${x}`} x1={a.X} y1={a.Y} x2={b.X} y2={b.Y} stroke="#fff" strokeWidth={1.2} strokeDasharray="7 7" opacity={0.85} />);
    }
    const trees: ReactNode[] = [];
    for (let y = 0; y < D; y++) for (let x = 0; x < W; x++) {
      if (x % 3 === 0 || y % 3 === 0 || occupied.has(`${x},${y}`)) continue;
      trees.push(<Tree key={`ft${x},${y}`} x={x + 0.5} y={y + 0.5} s={0.9} />);
    }
    // Street trees along the outer road edge.
    for (let x = 1; x < W; x += 2) trees.push(<Tree key={`st${x}`} x={x + 0.5} y={D - 0.05} s={0.65} />);
    // Slab sides give the town a "model on a table" look.
    const t = 16;
    const L0 = iso(0, D), R0 = iso(W, D), R1 = iso(W, 0);
    const slab = (
      <g key="slab">
        <polygon points={pts(L0, R0, { X: R0.X, Y: R0.Y + t }, { X: L0.X, Y: L0.Y + t })} fill="#c6ced8" />
        <polygon points={pts(R0, R1, { X: R1.X, Y: R1.Y + t }, { X: R0.X, Y: R0.Y + t })} fill="#b3bdc9" />
        <polygon points={pts(iso(0, 0), R1, R0, L0)} fill="#e3e8ee" />
      </g>
    );
    return { slab, tiles, marks, trees };
  }, [town, W, D]);

  // Cars driving around the ring and cross roads.
  const cars = useMemo(() => {
    const routes = [
      [iso(0.5, 0.5), iso(W - 0.5, 0.5), iso(W - 0.5, D - 0.5), iso(0.5, D - 0.5), iso(0.5, 0.5)],
      [iso(6.5, 0.5), iso(6.5, D - 0.5), iso(6.5, 0.5)],
      [iso(0.5, 3.5), iso(W - 0.5, 3.5), iso(0.5, 3.5)],
      [iso(9.5, D - 0.5), iso(9.5, 0.5), iso(9.5, D - 0.5)],
      [iso(W - 0.5, 6.5), iso(0.5, 6.5), iso(W - 0.5, 6.5)],
    ];
    const colors = ["#257de0", "#f47230", "#ffffff", "#6a4ce2", "#00b894", "#ec4647"];
    return routes.map((r, i) => (
      <g key={i} pointerEvents="none">
        <rect x={-5} y={-3} width={10} height={6} rx={2} fill={colors[i % colors.length]} stroke="rgba(0,0,0,.25)" strokeWidth={0.6}>
          <animateMotion dur={`${18 + i * 5}s`} repeatCount="indefinite" rotate="auto"
            path={`M${r.map((p) => `${p.X},${p.Y}`).join(" L")}`} />
        </rect>
      </g>
    ));
  }, [W, D]);

  const sorted = useMemo(() => [...(town?.buildings ?? [])].sort((a, b) => (a.x + a.w + a.y + a.d) - (b.x + b.w + b.y + b.d) || a.x - b.x), [town]);

  const overlayFor = (b: Building): Status | null => {
    if (overlay === "none") return null;
    const ids = b.residents.length ? b.residents : b.kind === "shop" && b.owner_id ? [b.owner_id] : [];
    const people = ids.map((id) => agents.get(id)).filter((a): a is AgentSnapshot => !!a && a.status === "alive");
    if (!people.length) return null;
    const avg = people.reduce((s, a) => s + metricOf(a, overlay), 0) / people.length;
    return statusOf(avg);
  };

  const sel = selectedBuilding ? byId.get(selectedBuilding) : undefined;

  return (
    <div ref={wrap} className={`map-wrap${shaking ? " shake" : ""}`} onWheel={onWheel}>
      <svg width={size.w} height={size.h} onPointerDown={onDown} onPointerMove={onMove}
        onPointerUp={(e) => { if (!onUp() && e.target === e.currentTarget) selectBuilding(null); }}
        role="img" aria-label="Isometric map of Mohalla">
        <defs>
          <radialGradient id="leaf" cx="35%" cy="30%"><stop offset="0" stopColor="#9be0a6" /><stop offset="1" stopColor="#3f9d5c" /></radialGradient>
          <linearGradient id="holoL" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#38bdf8" stopOpacity=".55" /><stop offset="1" stopColor="#bae6fd" stopOpacity=".15" /></linearGradient>
          <linearGradient id="holoR" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#0ea5e9" stopOpacity=".6" /><stop offset="1" stopColor="#7dd3fc" stopOpacity=".18" /></linearGradient>
          <filter id="glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        <g transform={`translate(${v.tx},${v.ty}) scale(${v.s})`}>
          {scenery.slab}
          {scenery.tiles}
          {scenery.marks}
          {cars}
          {scenery.trees}
          {sorted.map((b) => {
            const st = overlayFor(b);
            const top = roof(b);
            return (
              <g key={b.id} className={`bldg${selectedBuilding === b.id ? " sel" : ""}`}
                onPointerUp={(e) => { if (!drag.current?.moved) { e.stopPropagation(); selectBuilding(selectedBuilding === b.id ? null : b.id); } }}>
                <BuildingShape b={b} />
                {st && b.kind !== "park" && (
                  <g pointerEvents="none">
                    <ellipse cx={top.X} cy={top.Y + 2} rx={b.w * 16} ry={b.w * 8} fill={STATUS_COLOR[st]} opacity={0.28} />
                    <circle cx={top.X} cy={top.Y - 10} r={6} fill={STATUS_COLOR[st]} stroke="#fff" strokeWidth={2} />
                  </g>
                )}
              </g>
            );
          })}
          {sel && <Holo b={sel} />}
          {/* resident badges */}
          {sorted.filter((b) => b.residents.length > 0).map((b) => {
            const people = b.residents.map((id) => agents.get(id)).filter(Boolean) as AgentSnapshot[];
            const alive = people.filter((a) => a.status === "alive");
            const worst = alive.length ? Math.min(...alive.map((a) => Math.min(a.wellness, a.patience))) : 0;
            const ill = alive.some((a) => a.is_ill);
            const gone = people.length - alive.length;
            const p = roof(b);
            const y = p.Y - (overlay !== "none" ? 30 : 18);
            const wpx = 30 + (gone ? 14 : 0);
            return (
              <g key={`bd${b.id}`} transform={`translate(${p.X},${y})`} pointerEvents="none" className="badge">
                <rect x={-wpx / 2} y={-9} width={wpx} height={18} rx={9} fill="rgba(255,255,255,.95)" stroke="rgba(30,50,80,.12)" />
                <circle cx={-wpx / 2 + 9} cy={0} r={4} fill={STATUS_COLOR[statusOf(worst)]} />
                <text x={-wpx / 2 + 17} y={4} fontSize={10.5} fontWeight={650} fill="#1d2433">{alive.length}</text>
                {gone > 0 && <text x={wpx / 2 - 12} y={4} fontSize={10} fill="#dc3c3d" fontWeight={700}>−{gone}</text>}
                {ill && <circle cx={wpx / 2 - 2} cy={-8} r={4} fill="#f18a59" stroke="#fff" strokeWidth={1.5} />}
              </g>
            );
          })}
          {/* live effects */}
          {fx.map((f) => {
            if (f.type === "pulse") {
              const b = homeOf.get(f.agent);
              if (!b) return null;
              const p = roof(b);
              return <circle key={f.id} className="pulse" cx={p.X} cy={p.Y} r={10} fill="none" stroke={f.tone === "bad" ? "#dc3c3d" : "#0aac23"} strokeWidth={3} />;
            }
            const from = f.type === "aid" ? homeOf.get(f.from) : homeOf.get(f.agent);
            const to = f.type === "aid" ? homeOf.get(f.to) : byId.get(ITEM_SHOP[f.item] ?? "");
            if (!from || !to) return null;
            const a = roof(from), b = roof(to);
            const lift = Math.max(40, Math.hypot(b.X - a.X, b.Y - a.Y) * 0.45);
            const mx = (a.X + b.X) / 2, my = Math.min(a.Y, b.Y) - lift;
            const d = from.id === to.id ? `M${a.X} ${a.Y} q 20 -50 0 -50 q -20 0 0 50` : `M${a.X} ${a.Y} Q ${mx} ${my} ${b.X} ${b.Y}`;
            const color = f.type === "aid" ? "#00b894" : "#257de0";
            return (
              <g key={f.id} className="arc" pointerEvents="none">
                <path d={d} fill="none" stroke={color} strokeWidth={f.type === "aid" ? 2.5 : 1.6} strokeLinecap="round" strokeDasharray="6 6" />
                <circle r={f.type === "aid" ? 6 : 3.5} fill={color} stroke="#fff" strokeWidth={1.5}>
                  <animateMotion dur="1.4s" fill="freeze" path={d} />
                </circle>
                {f.type === "aid" && <text x={mx} y={my + lift * 0.45} fontSize={11} fontWeight={700} fill="#007a62" textAnchor="middle">$</text>}
              </g>
            );
          })}
        </g>
      </svg>
      {children}
      <MapZoom onIn={() => zoom(1.2)} onOut={() => zoom(1 / 1.2)} onFit={() => setView(null)} />
      {sel && <AnchorCard b={sel} at={{ x: roof(sel).X * v.s + v.tx, y: roof(sel).Y * v.s + v.ty }} bounds={size} rightInset={rightInset} leftInset={leftInset} />}
    </div>
  );
}


function MapZoom({ onIn, onOut, onFit }: { onIn: () => void; onOut: () => void; onFit: () => void }) {
  return (
    <div className="zoom glass">
      <button onClick={onIn} aria-label="Zoom in"><Plus size={16} /></button>
      <button onClick={onOut} aria-label="Zoom out"><Minus size={16} /></button>
      <button onClick={onFit} aria-label="Fit town"><Locate size={15} /></button>
    </div>
  );
}

function AnchorCard({ b, at, bounds, rightInset, leftInset }: { b: Building; at: { x: number; y: number }; bounds: { w: number; h: number }; rightInset: number; leftInset: number }) {
  const cardW = 270;
  // Prefer the left of the building (like a callout), unless that would cover the left panels.
  const leftSide = at.x - cardW - 56 >= leftInset + 8 || at.x + 56 + cardW > bounds.w - rightInset - 10;
  const x = leftSide ? at.x - cardW - 56 : Math.min(at.x + 56, bounds.w - rightInset - cardW - 10);
  const y = Math.max(90, Math.min(at.y - 40, bounds.h - 330));
  return (
    <>
      <svg className="anchor-line" width={bounds.w} height={bounds.h}>
        <line x1={leftSide ? x + cardW : x} y1={y + 28} x2={at.x} y2={at.y} stroke="#38bdf8" strokeWidth={1.2} strokeDasharray="3 3" />
        <circle cx={at.x} cy={at.y} r={4} fill="#38bdf8" stroke="#fff" strokeWidth={2} />
      </svg>
      <div className="anchor-card" style={{ left: x, top: y, width: cardW }}>
        <BuildingCard b={b} />
      </div>
    </>
  );
}
