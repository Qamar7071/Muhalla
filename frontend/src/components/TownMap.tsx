import { Locate, Minus, Plus } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type PointerEvent as RPointerEvent, type ReactNode } from "react";
import type { AgentSnapshot, Building } from "../api/types";
import { statusOf, type Status } from "../lib/format";
import { useStore, type Overlay } from "../state/store";
import { BuildingCard } from "./Widgets";

/* ------------------------------------------------------------------ geometry
   Isometric 2:1 projection. A cell (x, y) on the grid maps to screen
   X = (x - y) * TW/2, Y = (x + y) * TH/2. Heights go straight up.        */
const TW = 72;
const TH = 36;
const FH = 16; // pixels per floor
type P = { X: number; Y: number };
const iso = (x: number, y: number, z = 0): P => ({ X: ((x - y) * TW) / 2, Y: ((x + y) * TH) / 2 - z });
const pts = (...p: P[]) => p.map((q) => `${q.X.toFixed(1)},${q.Y.toFixed(1)}`).join(" ");

export const STATUS_COLOR: Record<Status, string> = {
  good: "#0aac23", warning: "#fbb315", serious: "#f18a59", critical: "#dc3c3d",
};

/* An old village: nothing taller than three storeys. */
const visFloors = (b: Building) =>
  b.kind === "apartment" ? Math.min(3, Math.max(2, b.floors - 3)) : b.kind === "police" || b.kind === "factory" ? 1 : Math.max(1, Math.min(2, b.floors));
const bodyH = (b: Building) => visFloors(b) * FH + (b.kind === "shop" ? 2 : 4);

type Faces = { top: string; left: string; right: string };
const MUD: Faces = { top: "#e2c391", left: "#d4ac74", right: "#b98d58" };
const HAVELI: Faces = { top: "#e9b77f", left: "#d99a5c", right: "#bb7a42" };
const HAVELI2: Faces = { top: "#efc9a0", left: "#e1ac78", right: "#c48b55" };
const WHITEWASH: Faces = { top: "#fbf5e8", left: "#efe4cf", right: "#dccdb0" };
const BRICK: Faces = { top: "#d58a62", left: "#c3714c", right: "#a2573a" };
const YELLOWWASH: Faces = { top: "#f6dc98", left: "#ebc874", right: "#d3ab55" };
const WOOD: Faces = { top: "#c99a68", left: "#b4834f", right: "#94683b" };
const SHOP_CLOTH: Record<string, string> = {
  grocery: "#2f8f5b", bakery: "#d49b1f", tea_stall: "#c4512a", hardware: "#3d5a99", pharmacy: "#b23a48",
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
function Box({ x0, y0, x1, y1, z0 = 0, h, pal, stroke = "rgba(80,50,20,.22)" }: {
  x0: number; y0: number; x1: number; y1: number; z0?: number; h: number; pal: Faces; stroke?: string;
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

/** A point on one of the two visible walls: u along the wall (0..1), z height. */
const wallL = (x0: number, x1: number, y1: number) => (u: number, z: number) => iso(x0 + u * (x1 - x0), y1, z);
const wallR = (x1: number, y0: number, y1: number) => (u: number, z: number) => iso(x1, y0 + u * (y1 - y0), z);

/** Arched openings (windows or doors) on a wall. */
function Arch({ P, u0, u1, z0, z1, fill, frame = "#7a4d2b" }: { P: (u: number, z: number) => P; u0: number; u1: number; z0: number; z1: number; fill: string; frame?: string }) {
  const um = (u0 + u1) / 2;
  const rise = (z1 - z0) * 0.32;
  const a = P(u0, z0), b = P(u1, z0), c = P(u1, z1 - rise), d = P(um, z1), e = P(u0, z1 - rise);
  return <path d={`M${a.X},${a.Y} L${b.X},${b.Y} L${c.X},${c.Y} Q${d.X},${d.Y - 1} ${(c.X + e.X) / 2},${d.Y} Q${d.X},${d.Y - 1} ${e.X},${e.Y} Z`} fill={fill} stroke={frame} strokeWidth={0.9} />;
}

function Openings({ id, P, floors, n, door }: { id: string; P: (u: number, z: number) => P; floors: number; n: number; door?: number }) {
  const out: ReactNode[] = [];
  for (let f = 0; f < floors; f++) {
    for (let c = 0; c < n; c++) {
      const u0 = (c + 0.3) / n, u1 = (c + 0.7) / n;
      if (f === 0 && door === c) {
        out.push(<Arch key={`d${c}`} P={P} u0={(c + 0.22) / n} u1={(c + 0.78) / n} z0={0} z1={FH - 1} fill="#6b4226" frame="#4a2c17" />);
        continue;
      }
      const lit = hash(`${id}${f}${c}`) > 0.66;
      out.push(<Arch key={`${f}-${c}`} P={P} u0={u0} u1={u1} z0={f * FH + 4} z1={f * FH + FH - 2} fill={lit ? "#ffcf6b" : "#5a3b24"} />);
    }
    if (f > 0) { // carved band between storeys
      const a = P(0, f * FH), b = P(1, f * FH);
      out.push(<line key={`band${f}`} x1={a.X} y1={a.Y} x2={b.X} y2={b.Y} stroke="rgba(110,60,25,.35)" strokeWidth={1.4} />);
    }
  }
  return <g>{out}</g>;
}

function Tree({ x, y, s = 1, kind = "neem" }: { x: number; y: number; s?: number; kind?: "neem" | "palm" | "banyan" }) {
  const p = iso(x, y);
  if (kind === "palm") {
    return (
      <g transform={`translate(${p.X},${p.Y}) scale(${s})`} pointerEvents="none">
        <ellipse cx={4} cy={2} rx={9} ry={4} fill="rgba(70,45,15,.18)" />
        <path d="M0 0 C 1 -10, -2 -20, 1 -30" stroke="#8b6a43" strokeWidth={2.4} fill="none" />
        {[-60, -20, 20, 60, 100, 150].map((a) => (
          <path key={a} d={`M1 -30 q ${Math.cos((a * Math.PI) / 180) * 9} -6 ${Math.cos((a * Math.PI) / 180) * 15} ${Math.sin((a * Math.PI) / 180) * 7 + 2}`} stroke="#5d7f2e" strokeWidth={3} fill="none" strokeLinecap="round" />
        ))}
      </g>
    );
  }
  const big = kind === "banyan";
  return (
    <g transform={`translate(${p.X},${p.Y}) scale(${s})`} pointerEvents="none">
      <ellipse cx={4} cy={2} rx={big ? 30 : 11} ry={big ? 13 : 5} fill="rgba(70,45,15,.18)" />
      <rect x={big ? -3.5 : -1.5} y={big ? -22 : -10} width={big ? 7 : 3} height={big ? 22 : 10} rx={1.5} fill="#7a5530" />
      {big && <path d="M-14 -18 v14 M14 -16 v12 M-6 -20 v18" stroke="#8a6440" strokeWidth={1} />}
      <circle cx={0} cy={big ? -34 : -16} r={big ? 22 : 9} fill="url(#leaf)" />
      <circle cx={big ? -15 : -4} cy={big ? -28 : -12} r={big ? 13 : 5.5} fill="#6f9a3e" />
      {big && <circle cx={15} cy={-28} r={13} fill="#5f8a35" />}
    </g>
  );
}

function Haystack({ x, y }: { x: number; y: number }) {
  const p = iso(x, y);
  return (
    <g transform={`translate(${p.X},${p.Y})`} pointerEvents="none">
      <ellipse cx={2} cy={2} rx={10} ry={4.5} fill="rgba(70,45,15,.18)" />
      <path d="M-9 0 Q -8 -14 0 -18 Q 8 -14 9 0 Z" fill="#e2b85a" stroke="#b88a2e" strokeWidth={0.8} />
      <path d="M-6 -4 q 6 -3 12 0 M-4 -10 q 4 -2 8 0" stroke="#b88a2e" strokeWidth={0.8} fill="none" />
    </g>
  );
}

function Charpai({ x, y, z = 0 }: { x: number; y: number; z?: number }) {
  const a = iso(x, y, z + 3), b = iso(x + 0.34, y, z + 3), c = iso(x + 0.34, y + 0.2, z + 3), d = iso(x, y + 0.2, z + 3);
  return (
    <g pointerEvents="none">
      {[iso(x, y + 0.2, z), iso(x + 0.34, y + 0.2, z), iso(x + 0.34, y, z)].map((q, i) => <line key={i} x1={q.X} y1={q.Y} x2={q.X} y2={q.Y - 3} stroke="#6b4226" strokeWidth={1.2} />)}
      <polygon points={pts(a, b, c, d)} fill="#e8d3a0" stroke="#7a4d2b" strokeWidth={1.2} />
      <line x1={(a.X + b.X) / 2} y1={(a.Y + b.Y) / 2} x2={(d.X + c.X) / 2} y2={(d.Y + c.Y) / 2} stroke="#b9945c" strokeWidth={0.6} />
    </g>
  );
}

/* ----------------------------------------------------------------- building */
function BuildingShape({ b }: { b: Building }) {
  const pad = b.kind === "house" ? 0.2 : b.kind === "shop" ? 0.16 : 0.12;
  const x0 = b.x + pad, y0 = b.y + pad, x1 = b.x + b.w - pad, y1 = b.y + b.d - pad;
  const floors = visFloors(b);
  const h = bodyH(b);
  const L = wallL(x0, x1, y1), R = wallR(x1, y0, y1);
  const nL = Math.max(1, Math.round((x1 - x0) * 2.4)), nR = Math.max(1, Math.round((y1 - y0) * 2.4));
  const parts: ReactNode[] = [];

  if (b.kind === "park") {
    if (b.id === "park") {
      // Chaupal: packed-earth square under a banyan, charpais for the elders.
      const c = iso(b.x + b.w / 2, b.y + b.d / 2);
      return (
        <g>
          <ellipse cx={c.X} cy={c.Y} rx={b.w * 30} ry={b.w * 14} fill="#e9d4a4" stroke="#cdb07a" strokeWidth={1.2} />
          <Charpai x={b.x + 0.25} y={b.y + 0.55} />
          <Charpai x={b.x + 1.35} y={b.y + 0.35} />
          <Tree x={b.x + b.w / 2 + 0.1} y={b.y + 0.45} kind="banyan" s={0.75} />
        </g>
      );
    }
    // Fields with crop rows and a well.
    const rows: ReactNode[] = [];
    const n = 9;
    for (let i = 0; i < n; i++) {
      const ya = b.y + 0.08 + (i / n) * (b.d - 0.16), yb = b.y + 0.08 + ((i + 1) / n) * (b.d - 0.16);
      rows.push(<polygon key={i} points={pts(iso(b.x + 0.08, ya), iso(b.x + b.w * 0.62, ya), iso(b.x + b.w * 0.62, yb), iso(b.x + 0.08, yb))}
        fill={i % 2 ? "#a7c25e" : "#8fb04d"} />);
      rows.push(<polygon key={`w${i}`} points={pts(iso(b.x + b.w * 0.64, ya), iso(b.x + b.w - 0.08, ya), iso(b.x + b.w - 0.08, yb), iso(b.x + b.w * 0.64, yb))}
        fill={i % 2 ? "#e6c55d" : "#d8b44c"} />);
    }
    const w = iso(b.x + b.w * 0.63, b.y + b.d * 0.82);
    return (
      <g>
        {rows}
        <g transform={`translate(${w.X},${w.Y})`}>
          <ellipse cx={0} cy={0} rx={11} ry={5.5} fill="#9c8f7c" stroke="#6f6353" />
          <ellipse cx={0} cy={-4} rx={11} ry={5.5} fill="#b7a993" stroke="#6f6353" />
          <ellipse cx={0} cy={-4} rx={7} ry={3.3} fill="#4f7f91" />
          <path d="M-9 -4 v-13 M9 -4 v-13 M-10 -17 h20" stroke="#6b4226" strokeWidth={1.6} fill="none" />
          <line x1={0} y1={-17} x2={0} y2={-9} stroke="#5a3b24" strokeWidth={0.8} />
          <rect x={-2.5} y={-10} width={5} height={4} fill="#8a5a32" />
        </g>
      </g>
    );
  }

  parts.push(<polygon key="sh" points={pts(iso(x0 + 0.05, y0 + 0.1), iso(x1 + 0.28, y0 + 0.1), iso(x1 + 0.28, y1 + 0.28), iso(x0 + 0.05, y1 + 0.28))} fill="rgba(80,50,20,.16)" />);

  if (b.kind === "house") {
    // Kacha ghar: mud walls, thatched roof, a courtyard wall.
    const yard = 0.1;
    parts.push(<Box key="wall" x0={b.x + 0.06} y0={b.y + 0.06} x1={b.x + b.w - 0.06} y1={b.y + yard + 0.12} h={5} pal={MUD} />);
    parts.push(<Box key="box" x0={x0} y0={y0} x1={x1} y1={y1} h={h} pal={MUD} />);
    parts.push(<Openings key="op" id={b.id} P={L} floors={1} n={2} door={0} />);
    parts.push(<Openings key="opr" id={`${b.id}r`} P={R} floors={1} n={1} />);
    const apex = iso((x0 + x1) / 2, (y0 + y1) / 2, h + 15);
    const o = 0.07;
    const A = iso(x0 - o, y0 - o, h - 2), B = iso(x1 + o, y0 - o, h - 2), C = iso(x1 + o, y1 + o, h - 2), D = iso(x0 - o, y1 + o, h - 2);
    parts.push(
      <g key="roof" stroke="#9a7330" strokeWidth={0.8} strokeLinejoin="round">
        <polygon points={pts(D, C, apex)} fill="#e0b85c" />
        <polygon points={pts(C, B, apex)} fill="#c39a40" />
        <polygon points={pts(A, D, apex)} fill="#ebc86e" opacity={0.7} />
        {[0.25, 0.5, 0.75].map((t) => (
          <line key={t} x1={D.X + (C.X - D.X) * t} y1={D.Y + (C.Y - D.Y) * t} x2={apex.X} y2={apex.Y} stroke="#b08a3a" strokeWidth={0.6} />
        ))}
      </g>,
    );
    // chulha smoke from the yard
    const s = iso(x0 + 0.1, y0 + 0.05, 8);
    if (hash(b.id) > 0.4) parts.push(<g key="smk" pointerEvents="none">{[0, 1].map((i) => <circle key={i} className="smoke" style={{ animationDelay: `${i * 1.7 + hash(b.id) * 2}s` }} cx={s.X} cy={s.Y} r={3.5} fill="#e8e1d4" />)}</g>);
    return <g>{parts}</g>;
  }

  if (b.kind === "shop") {
    // Khokha: a wooden stall, cloth awning, baskets of goods in front.
    const cloth = SHOP_CLOTH[b.id] ?? "#c4512a";
    parts.push(<Box key="box" x0={x0} y0={y0} x1={x1} y1={y1} h={h} pal={WOOD} />);
    // open counter on the front walls
    parts.push(<polygon key="ctr" points={pts(L(0.12, 5), L(0.88, 5), L(0.88, h - 4), L(0.12, h - 4))} fill="#4a2f1a" />);
    parts.push(<polygon key="ctr2" points={pts(R(0.15, 5), R(0.85, 5), R(0.85, h - 4), R(0.15, h - 4))} fill="#3e2716" />);
    for (let i = 0; i < 4; i++) {
      const g = L(0.2 + i * 0.2, 6);
      parts.push(<circle key={`g${i}`} cx={g.X} cy={g.Y - 2} r={2.2} fill={["#e8913a", "#c94a32", "#e9c14b", "#7aa23f"][i]} />);
    }
    // scalloped awning sticking out over the front
    const out = 0.22, za = h + 2, zb = h - 5;
    const a = iso(x0 - 0.03, y1, za), bb = iso(x1 + 0.03, y1, za), c = iso(x1 + 0.03, y1 + out, zb), d = iso(x0 - 0.03, y1 + out, zb);
    const scal = Array.from({ length: 5 }, (_, i) => {
      const p0 = { X: d.X + ((c.X - d.X) * i) / 5, Y: d.Y + ((c.Y - d.Y) * i) / 5 };
      const p1 = { X: d.X + ((c.X - d.X) * (i + 1)) / 5, Y: d.Y + ((c.Y - d.Y) * (i + 1)) / 5 };
      return `Q ${(p0.X + p1.X) / 2} ${(p0.Y + p1.Y) / 2 + 5} ${p1.X} ${p1.Y}`;
    }).join(" ");
    parts.push(<path key="aw" d={`M${a.X},${a.Y} L${bb.X},${bb.Y} L${c.X},${c.Y} L${d.X},${d.Y} ${scal.replace(/^/, "")}`} fill={cloth} stroke="rgba(0,0,0,.2)" strokeWidth={0.6} />);
    parts.push(<path key="aw2" d={`M${d.X},${d.Y} ${scal} L${c.X},${c.Y}`} fill="none" stroke="#fff3d6" strokeWidth={1.1} opacity={0.8} />);
    // poles
    [d, c].forEach((q, i) => parts.push(<line key={`p${i}`} x1={q.X} y1={q.Y} x2={q.X} y2={q.Y + zb} stroke="#6b4226" strokeWidth={1.3} />));
    const top = iso((x0 + x1) / 2, (y0 + y1) / 2, h);
    parts.push(<rect key="sign" x={top.X - 12} y={top.Y - 14} width={24} height={10} rx={2} fill="#f6e7c1" stroke={cloth} strokeWidth={1.6} />);
    return <g>{parts}</g>;
  }

  const pal = b.kind === "apartment" ? (b.id === "block_a" || b.id === "block_d" ? HAVELI : HAVELI2)
    : b.kind === "clinic" ? WHITEWASH : b.kind === "police" ? BRICK : b.kind === "school" ? YELLOWWASH : BRICK;

  if (b.kind === "factory") {
    // Bhatta (brick kiln): a low brick mound, stacks of fresh bricks, one tall chimney.
    parts.push(<Box key="box" x0={x0} y0={y0 + 0.25} x1={x1 - 0.3} y1={y1} h={12} pal={BRICK} />);
    parts.push(<polygon key="fire" points={pts(L(0.2, 2), L(0.32, 2), L(0.32, 8), L(0.2, 8))} fill="#ff9a3c" className="ember" />);
    for (let i = 0; i < 3; i++) for (let j = 0; j < 2; j++) {
      parts.push(<Box key={`st${i}${j}`} x0={x1 - 0.25} y0={y0 + 0.1 + i * 0.5} x1={x1 - 0.02} y1={y0 + 0.4 + i * 0.5} z0={j * 5} h={5} pal={{ top: "#e0956b", left: "#c97a52", right: "#ad613f" }} />);
    }
    const cx = x0 + 0.35, cy = y0 + 0.55;
    parts.push(<Box key="ch" x0={cx} y0={cy} x1={cx + 0.26} y1={cy + 0.26} z0={12} h={58} pal={{ top: "#7d4a33", left: "#b8664a", right: "#96503a" }} />);
    parts.push(<Box key="chb" x0={cx - 0.04} y0={cy - 0.04} x1={cx + 0.3} y1={cy + 0.3} z0={66} h={4} pal={{ top: "#5c3424", left: "#9c563d", right: "#7e4430" }} />);
    const s = iso(cx + 0.13, cy + 0.13, 74);
    parts.push(<g key="smoke" pointerEvents="none">{[0, 1, 2, 3].map((i) => <circle key={i} className="smoke dark" style={{ animationDelay: `${i * 0.9}s` }} cx={s.X} cy={s.Y} r={6} fill="#8a7f76" />)}</g>);
    return <g>{parts}</g>;
  }

  parts.push(<Box key="box" x0={x0} y0={y0} x1={x1} y1={y1} h={h} pal={pal} />);
  parts.push(<Openings key="ol" id={b.id} P={L} floors={floors} n={nL} door={Math.floor(nL / 2)} />);
  parts.push(<Openings key="or" id={`${b.id}r`} P={R} floors={floors} n={nR} />);
  // Parapet: the roof sits inside a low wall.
  const ins = 0.07;
  parts.push(<polygon key="roofin" points={pts(iso(x0 + ins, y0 + ins, h), iso(x1 - ins, y0 + ins, h), iso(x1 - ins, y1 - ins, h), iso(x0 + ins, y1 - ins, h))}
    fill="rgba(120,70,30,.16)" stroke="rgba(120,70,30,.25)" strokeWidth={0.6} />);

  if (b.kind === "apartment") {
    // Jharokha balcony on the front wall, charpai and water tank on the roof.
    const j0 = L(0.38, FH * (floors - 1) + 2), j1 = L(0.62, FH * (floors - 1) + 2);
    parts.push(<polygon key="jh" points={pts(j0, j1, { X: j1.X, Y: j1.Y + 4 }, { X: j0.X, Y: j0.Y + 4 })} fill="#7a4d2b" />);
    parts.push(<Charpai key="cp" x={x0 + 0.25} y={y0 + 0.5} z={h} />);
    parts.push(<Box key="tank" x0={x1 - 0.42} y0={y0 + 0.18} x1={x1 - 0.18} y1={y0 + 0.42} z0={h} h={9} pal={{ top: "#5a5550", left: "#46423e", right: "#36322f" }} />);
    // laundry line
    const l0 = iso(x0 + 0.2, y1 - 0.2, h + 7), l1 = iso(x1 - 0.5, y1 - 0.2, h + 7);
    parts.push(<g key="line" pointerEvents="none"><line x1={l0.X} y1={l0.Y} x2={l1.X} y2={l1.Y} stroke="#6b4226" strokeWidth={0.6} />
      {[0.2, 0.45, 0.7].map((t, i) => <rect key={t} x={l0.X + (l1.X - l0.X) * t - 2} y={l0.Y + (l1.Y - l0.Y) * t} width={4} height={6} fill={["#c4512a", "#3d5a99", "#e9c14b"][i]} />)}</g>);
  }
  if (b.kind === "clinic") {
    const c = iso((x0 + x1) / 2, (y0 + y1) / 2, h);
    parts.push(
      <g key="cross" transform={`translate(${c.X},${c.Y}) scale(1,.5) rotate(45)`}>
        <rect x={-13} y={-13} width={26} height={26} rx={3} fill="#fffaf0" stroke="#d8c9a8" />
        <rect x={-3.5} y={-9} width={7} height={18} fill="#c23b3b" />
        <rect x={-9} y={-3.5} width={18} height={7} fill="#c23b3b" />
      </g>,
    );
  }
  if (b.kind === "police" || b.kind === "school") {
    const c = iso(x0 + 0.25, y0 + 0.25, h);
    parts.push(
      <g key="flag">
        <line x1={c.X} y1={c.Y} x2={c.X} y2={c.Y - 30} stroke="#6b4226" strokeWidth={1.4} />
        <path className="flag" d={`M${c.X} ${c.Y - 30} l15 4 l-15 5 z`} fill={b.kind === "police" ? "#a83232" : "#2f8f5b"} />
      </g>,
    );
  }
  if (b.kind === "police") {
    const c = iso((x0 + x1) / 2 + 0.15, (y0 + y1) / 2 + 0.15, h + 5);
    parts.push(<circle key="lamp" className="lantern" cx={c.X} cy={c.Y} r={3.2} fill="#ffcf6b" />);
  }
  if (b.kind === "school") {
    const c = iso(x1 - 0.3, y0 + 0.3, h);
    parts.push(<g key="bell"><path d={`M${c.X - 6} ${c.Y} v-14 h12 v14`} stroke="#6b4226" strokeWidth={1.3} fill="none" /><path d={`M${c.X - 3} ${c.Y - 6} q3 -8 6 0 z`} fill="#c99a2e" /></g>);
  }
  return <g>{parts}</g>;
}

/* Warm lantern glow drawn over the selected building. */
function Glow({ b }: { b: Building }) {
  const pad = 0.05;
  const x0 = b.x + pad, y0 = b.y + pad, x1 = b.x + b.w - pad, y1 = b.y + b.d - pad;
  const h = b.kind === "park" ? 4 : b.kind === "factory" ? 20 : bodyH(b) + (b.kind === "house" ? 16 : 6);
  const A = iso(x0, y0, h), B = iso(x1, y0, h), C = iso(x1, y1, h), D = iso(x0, y1, h);
  const Cb = iso(x1, y1), Db = iso(x0, y1), Bb = iso(x1, y0), Ab = iso(x0, y0);
  return (
    <g pointerEvents="none" filter="url(#glow)" className="holo">
      <polygon points={pts(Ab, Bb, Cb, Db)} fill="rgba(255,190,80,.22)" stroke="#e8962a" strokeWidth={1.8} strokeDasharray="5 3" />
      <polygon points={pts(Db, Cb, C, D)} fill="url(#holoL)" stroke="#f0a43a" strokeWidth={1.2} />
      <polygon points={pts(Cb, Bb, B, C)} fill="url(#holoR)" stroke="#f0a43a" strokeWidth={1.2} />
      <polygon points={pts(A, B, C, D)} fill="rgba(255,214,130,.3)" stroke="#ffd27a" strokeWidth={1.4} />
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
    const minX = -D * TW / 2, maxX = W * TW / 2, minY = -90, maxY = (W + D) * TH / 2 + 40;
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

  const roof = (b: Building) => iso(b.x + b.w / 2, b.y + b.d / 2,
    b.kind === "park" ? 6 : b.kind === "factory" ? 16 : bodyH(b) + (b.kind === "house" ? 16 : 8));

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

  // Static scenery: earth, dirt lanes with cart tracks, trees, haystacks.
  const scenery = useMemo(() => {
    const tiles: ReactNode[] = [];
    const tufts: ReactNode[] = [];
    const occupied = new Set<string>();
    town?.buildings.forEach((b) => { for (let i = 0; i < b.w; i++) for (let j = 0; j < b.d; j++) occupied.add(`${b.x + i},${b.y + j}`); });
    for (let y = 0; y < D; y++) {
      for (let x = 0; x < W; x++) {
        const road = x % 3 === 0 || y % 3 === 0;
        if (road) {
          tiles.push(<polygon key={`t${x},${y}`} points={pts(iso(x, y), iso(x + 1, y), iso(x + 1, y + 1), iso(x, y + 1))} fill="#ead6aa" stroke="#e2cb99" strokeWidth={0.5} />);
        } else {
          tiles.push(<polygon key={`t${x},${y}`} points={pts(iso(x + 0.03, y + 0.03), iso(x + 0.97, y + 0.03), iso(x + 0.97, y + 0.97), iso(x + 0.03, y + 0.97))}
            fill={hash(`g${x}${y}`) > 0.5 ? "#cdbf86" : "#c8bb80"} stroke="#b9a970" strokeWidth={0.6} />);
          for (let k = 0; k < 3; k++) {
            const q = iso(x + 0.15 + hash(`tx${x}${y}${k}`) * 0.7, y + 0.15 + hash(`ty${x}${y}${k}`) * 0.7);
            tufts.push(<path key={`tf${x},${y},${k}`} d={`M${q.X - 2} ${q.Y} l2 -4 l2 4 M${q.X + 1} ${q.Y} l2 -3`} stroke="#8aa04a" strokeWidth={0.9} fill="none" />);
          }
        }
      }
    }
    const marks: ReactNode[] = [];
    const track = (a: P, b: P, key: string) => (
      <line key={key} x1={a.X} y1={a.Y} x2={b.X} y2={b.Y} stroke="#cdb183" strokeWidth={1.3} strokeDasharray="10 4 3 4" opacity={0.9} />
    );
    for (let y = 0; y < D; y += 3) {
      marks.push(track(iso(0, y + 0.35), iso(W, y + 0.35), `h${y}a`), track(iso(0, y + 0.65), iso(W, y + 0.65), `h${y}b`));
    }
    for (let x = 0; x < W; x += 3) {
      marks.push(track(iso(x + 0.35, 0), iso(x + 0.35, D), `v${x}a`), track(iso(x + 0.65, 0), iso(x + 0.65, D), `v${x}b`));
    }
    const props: ReactNode[] = [];
    for (let y = 0; y < D; y++) for (let x = 0; x < W; x++) {
      if (x % 3 === 0 || y % 3 === 0 || occupied.has(`${x},${y}`)) continue;
      const r = hash(`free${x}${y}`);
      if (r < 0.45) props.push(<Tree key={`ft${x},${y}`} x={x + 0.5} y={y + 0.5} s={0.95} />);
      else if (r < 0.7) props.push(<Tree key={`fp${x},${y}`} x={x + 0.5} y={y + 0.5} kind="palm" />);
      else props.push(<Haystack key={`fh${x},${y}`} x={x + 0.5} y={y + 0.5} />);
    }
    for (let x = 1; x < W; x += 2) props.push(<Tree key={`st${x}`} x={x + 0.5} y={D - 0.05} s={0.7} kind={x % 4 === 1 ? "palm" : "neem"} />);
    // Hand pump at the main crossing.
    const hp = iso(6.2, 3.2);
    props.push(
      <g key="pump" transform={`translate(${hp.X},${hp.Y})`} pointerEvents="none">
        <ellipse cx={0} cy={1} rx={7} ry={3} fill="#a9b7b3" />
        <rect x={-1.6} y={-14} width={3.2} height={14} fill="#37474f" />
        <path d="M0 -12 l9 -4" stroke="#37474f" strokeWidth={1.8} />
      </g>,
    );
    const t = 18;
    const L0 = iso(0, D), R0 = iso(W, D), R1 = iso(W, 0);
    const slab = (
      <g key="slab">
        <polygon points={pts(L0, R0, { X: R0.X, Y: R0.Y + t }, { X: L0.X, Y: L0.Y + t })} fill="#b38c5c" />
        <polygon points={pts(R0, R1, { X: R1.X, Y: R1.Y + t }, { X: R0.X, Y: R0.Y + t })} fill="#977245" />
        <polygon points={pts(L0, R0, { X: R0.X, Y: R0.Y + 5 }, { X: L0.X, Y: L0.Y + 5 })} fill="#7f9a43" />
        <polygon points={pts(R0, R1, { X: R1.X, Y: R1.Y + 5 }, { X: R0.X, Y: R0.Y + 5 })} fill="#6c8538" />
        <polygon points={pts(iso(0, 0), R1, R0, L0)} fill="#d8c48f" />
      </g>
    );
    return { slab, tiles, tufts, marks, props };
  }, [town, W, D]);

  // Bullock carts and bicycles on the lanes.
  const traffic = useMemo(() => {
    const routes = [
      [iso(0.5, 0.5), iso(W - 0.5, 0.5), iso(W - 0.5, D - 0.5), iso(0.5, D - 0.5), iso(0.5, 0.5)],
      [iso(6.5, 0.5), iso(6.5, D - 0.5), iso(6.5, 0.5)],
      [iso(0.5, 3.5), iso(W - 0.5, 3.5), iso(0.5, 3.5)],
      [iso(9.5, D - 0.5), iso(9.5, 0.5), iso(9.5, D - 0.5)],
      [iso(W - 0.5, 6.5), iso(0.5, 6.5), iso(W - 0.5, 6.5)],
    ];
    return routes.map((r, i) => {
      const path = `M${r.map((p) => `${p.X},${p.Y}`).join(" L")}`;
      const cart = i % 2 === 0;
      return (
        <g key={i} pointerEvents="none">
          {cart ? (
            <g>
              <rect x={-9} y={-3.5} width={10} height={7} rx={1} fill="#9b6b3c" stroke="#5a3b24" strokeWidth={0.7} />
              <rect x={3} y={-2.5} width={7} height={5} rx={2} fill="#efe6d6" stroke="#8d8070" strokeWidth={0.6} />
              <circle cx={-4} cy={4} r={2.4} fill="none" stroke="#5a3b24" strokeWidth={1} />
              <animateMotion dur={`${48 + i * 9}s`} repeatCount="indefinite" rotate="auto" path={path} />
            </g>
          ) : (
            <g>
              <line x1={-4} y1={0} x2={4} y2={0} stroke="#3a3a3a" strokeWidth={1.2} />
              <circle cx={-4} cy={0} r={2} fill="none" stroke="#3a3a3a" strokeWidth={0.8} />
              <circle cx={4} cy={0} r={2} fill="none" stroke="#3a3a3a" strokeWidth={0.8} />
              <circle cx={0} cy={-3} r={1.8} fill={["#c4512a", "#3d5a99", "#2f8f5b"][i % 3]} />
              <animateMotion dur={`${26 + i * 6}s`} repeatCount="indefinite" rotate="auto" path={path} />
            </g>
          )}
        </g>
      );
    });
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
        role="img" aria-label="Isometric map of the Mohalla village">
        <defs>
          <radialGradient id="leaf" cx="35%" cy="30%"><stop offset="0" stopColor="#9cbf5c" /><stop offset="1" stopColor="#4f7a2c" /></radialGradient>
          <linearGradient id="holoL" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#ffb547" stopOpacity=".45" /><stop offset="1" stopColor="#ffe2a8" stopOpacity=".08" /></linearGradient>
          <linearGradient id="holoR" x1="0" y1="1" x2="0" y2="0"><stop offset="0" stopColor="#f29b2c" stopOpacity=".5" /><stop offset="1" stopColor="#ffd890" stopOpacity=".1" /></linearGradient>
          <filter id="glow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="3.5" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
        </defs>
        <g transform={`translate(${v.tx},${v.ty}) scale(${v.s})`}>
          {scenery.slab}
          {scenery.tiles}
          {scenery.tufts}
          {scenery.marks}
          {traffic}
          {scenery.props}
          {sorted.map((b, i) => {
            const st = overlayFor(b);
            const top = roof(b);
            return (
              <g key={b.id} className={`bldg${selectedBuilding === b.id ? " sel" : ""}`}
                onPointerUp={(e) => { if (!drag.current?.moved) { e.stopPropagation(); selectBuilding(selectedBuilding === b.id ? null : b.id); } }}>
                <g className="rise" style={{ animationDelay: `${120 + i * 45}ms` }}><BuildingShape b={b} /></g>
                {st && b.kind !== "park" && (
                  <g pointerEvents="none">
                    <ellipse cx={top.X} cy={top.Y + 2} rx={b.w * 16} ry={b.w * 8} fill={STATUS_COLOR[st]} opacity={0.28} />
                    <circle cx={top.X} cy={top.Y - 10} r={6} fill={STATUS_COLOR[st]} stroke="#fff8e8" strokeWidth={2} />
                  </g>
                )}
              </g>
            );
          })}
          {sel && <Glow b={sel} />}
          <Kites W={W} D={D} />
          {/* resident badges */}
          {sorted.filter((b) => b.residents.length > 0).map((b) => {
            const people = b.residents.map((id) => agents.get(id)).filter(Boolean) as AgentSnapshot[];
            const alive = people.filter((a) => a.status === "alive");
            const worst = alive.length ? Math.min(...alive.map((a) => Math.min(a.wellness, a.patience))) : 0;
            const ill = alive.some((a) => a.is_ill);
            const gone = people.length - alive.length;
            const p = roof(b);
            const y = p.Y - (overlay !== "none" ? 30 : 16);
            const wpx = 30 + (gone ? 14 : 0);
            return (
              <g key={`bd${b.id}`} transform={`translate(${p.X},${y})`} pointerEvents="none" className="badge">
                <rect x={-wpx / 2} y={-9} width={wpx} height={18} rx={4} fill="#fff6e2" stroke="#b08a55" strokeWidth={1} />
                <circle cx={-wpx / 2 + 9} cy={0} r={4} fill={STATUS_COLOR[statusOf(worst)]} />
                <text x={-wpx / 2 + 17} y={4} fontSize={10.5} fontWeight={700} fill="#3b2614">{alive.length}</text>
                {gone > 0 && <text x={wpx / 2 - 12} y={4} fontSize={10} fill="#b42324" fontWeight={700}>−{gone}</text>}
                {ill && <circle cx={wpx / 2 - 2} cy={-8} r={4} fill="#f18a59" stroke="#fff6e2" strokeWidth={1.5} />}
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
            const color = f.type === "aid" ? "#1f9a87" : "#2368a8";
            return (
              <g key={f.id} className="arc" pointerEvents="none">
                <path d={d} fill="none" stroke={color} strokeWidth={f.type === "aid" ? 2.5 : 1.6} strokeLinecap="round" strokeDasharray="6 6" />
                <circle r={f.type === "aid" ? 6 : 3.5} fill={color} stroke="#fff6e2" strokeWidth={1.5}>
                  <animateMotion dur="1.4s" fill="freeze" path={d} />
                </circle>
                {f.type === "aid" && <text x={mx} y={my + lift * 0.45} fontSize={11} fontWeight={700} fill="#13695c" textAnchor="middle">$</text>}
              </g>
            );
          })}
        </g>
      </svg>
      <div className="daynight" key={`dn${state?.day ?? 0}`} aria-hidden><span className="dn-moon" /></div>
      {children}
      <MapZoom onIn={() => zoom(1.2)} onOut={() => zoom(1 / 1.2)} onFit={() => setView(null)} />
      {sel && <AnchorCard b={sel} at={{ x: roof(sel).X * v.s + v.tx, y: roof(sel).Y * v.s + v.ty }} bounds={size} rightInset={rightInset} leftInset={leftInset} />}
    </div>
  );
}

/* Patang: kites flying over the rooftops, strings back to the havelis. */
function Kites({ W, D }: { W: number; D: number }) {
  const kites = [
    { at: iso(2.5, 2.2, 150), tail: iso(2, 2, 60), color: "#c4512a", d: 0 },
    { at: iso(W - 3, 1.5, 175), tail: iso(W - 4, 2.5, 40), color: "#2368a8", d: 1.3 },
    { at: iso(6, D - 2, 135), tail: iso(5, D - 3, 30), color: "#d49b1f", d: 2.1 },
  ];
  return (
    <g pointerEvents="none">
      {kites.map((k, i) => (
        <g key={i}>
          <path d={`M${k.tail.X},${k.tail.Y} Q ${(k.tail.X + k.at.X) / 2 + 30},${(k.tail.Y + k.at.Y) / 2 + 20} ${k.at.X},${k.at.Y + 10}`} stroke="rgba(90,60,30,.45)" strokeWidth={0.7} fill="none" className="kite-string" style={{ animationDelay: `${k.d}s` }} />
          <g transform={`translate(${k.at.X},${k.at.Y})`}>
            <g className="kite" style={{ animationDelay: `${k.d}s` }}>
              <path d="M0 -12 L9 0 L0 12 L-9 0 Z" fill={k.color} stroke="#fff3d6" strokeWidth={0.8} />
              <path d="M0 -12 V12 M-9 0 H9" stroke="rgba(0,0,0,.25)" strokeWidth={0.6} />
              <path d="M0 12 q 4 6 -2 11 q -5 5 1 10" stroke={k.color} strokeWidth={1.2} fill="none" />
            </g>
          </g>
        </g>
      ))}
    </g>
  );
}

function MapZoom({ onIn, onOut, onFit }: { onIn: () => void; onOut: () => void; onFit: () => void }) {
  return (
    <div className="zoom glass">
      <button onClick={onIn} aria-label="Zoom in"><Plus size={16} /></button>
      <button onClick={onOut} aria-label="Zoom out"><Minus size={16} /></button>
      <button onClick={onFit} aria-label="Fit village"><Locate size={15} /></button>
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
        <line x1={leftSide ? x + cardW : x} y1={y + 28} x2={at.x} y2={at.y} stroke="#b06a2a" strokeWidth={1.2} strokeDasharray="3 3" />
        <circle cx={at.x} cy={at.y} r={4} fill="#e8962a" stroke="#fff6e2" strokeWidth={2} />
      </svg>
      <div className="anchor-card" style={{ left: x, top: y, width: cardW }}>
        <BuildingCard b={b} />
      </div>
    </>
  );
}
