import { useId, useMemo, useRef, useState, type ReactNode } from "react";

/* Chart colours: validated categorical order (blue, orange, aqua) + recessive chrome.
   Text always uses the text inks; colour only marks identity. */
// Village dyes: indigo (neel), terracotta, peacock. Validated as a set (CVD + contrast) on the parchment surface.
export const SERIES = ["#2368a8", "#d0602a", "#1f9a87"];
const GRID = "#eadbc0";
const INK2 = "#7a6449";

export type Series = { name: string; color: string; values: (number | null)[] };

function niceMax(v: number) {
  if (v <= 0) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

function Tooltip({ x, y, w, children }: { x: number; y: number; w: number; children: ReactNode }) {
  const left = x + 14 + 170 > w ? x - 14 - 170 : x + 14;
  return <div className="tip" style={{ left, top: Math.max(0, y - 10) }}>{children}</div>;
}

/** Line chart with crosshair + one tooltip listing every series (single y axis). */
export function LineChart({ x, series, height = 180, yMax, format = (v) => String(v), yTicks, area = false }: {
  x: number[]; series: Series[]; height?: number; yMax?: number; format?: (v: number) => string; yTicks?: number; area?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const [w, setW] = useState(420);
  const gid = useId().replace(/:/g, "");
  const pad = { l: 40, r: 12, t: 10, b: 22 };
  const max = yMax ?? niceMax(Math.max(1, ...series.flatMap((s) => s.values.filter((v): v is number => v != null))));
  const lead = max / Math.pow(10, Math.floor(Math.log10(max)));
  yTicks = yTicks ?? (yMax != null ? 4 : lead === 2 ? 4 : 5);
  const n = x.length;
  const px = (i: number) => pad.l + (n <= 1 ? 0 : (i / (n - 1)) * (w - pad.l - pad.r));
  const py = (v: number) => pad.t + (1 - v / max) * (height - pad.t - pad.b);

  const measure = (el: HTMLDivElement | null) => {
    (ref as React.MutableRefObject<HTMLDivElement | null>).current = el;
    if (el && Math.abs(el.clientWidth - w) > 2) setW(el.clientWidth);
  };

  const onMove = (e: React.PointerEvent) => {
    const r = ref.current!.getBoundingClientRect();
    const rel = (e.clientX - r.left - pad.l) / (w - pad.l - pad.r);
    setHover(Math.max(0, Math.min(n - 1, Math.round(rel * (n - 1)))));
  };
  const step = Math.max(1, Math.ceil(n / 8));

  return (
    <div className="chart" ref={measure} onPointerMove={onMove} onPointerLeave={() => setHover(null)}>
      {series.length > 1 && (
        <div className="legend">
          {series.map((s) => <span key={s.name}><i style={{ background: s.color, height: 2 }} />{s.name}</span>)}
        </div>
      )}
      <svg width={w} height={height}>
        <defs>
          {series.map((s, k) => (
            <linearGradient key={k} id={`${gid}a${k}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor={s.color} stopOpacity=".22" /><stop offset="1" stopColor={s.color} stopOpacity="0" />
            </linearGradient>
          ))}
        </defs>
        {Array.from({ length: yTicks + 1 }, (_, i) => {
          const v = (max / yTicks) * i;
          return (
            <g key={i}>
              <line x1={pad.l} x2={w - pad.r} y1={py(v)} y2={py(v)} stroke={GRID} />
              <text x={pad.l - 6} y={py(v) + 3.5} fontSize={10} fill={INK2} textAnchor="end">{format(v)}</text>
            </g>
          );
        })}
        {x.map((d, i) => (i % step === 0 || i === n - 1) && (
          <text key={i} x={px(i)} y={height - 6} fontSize={10} fill={INK2} textAnchor="middle">{d}</text>
        ))}
        {series.map((s, k) => {
          const segs = s.values.map((v, i) => (v == null ? null : `${px(i)},${py(v)}`)).filter(Boolean);
          if (!segs.length) return null;
          const d = `M${segs.join(" L")}`;
          return (
            <g key={s.name}>
              {area && <path d={`${d} L${px(s.values.length - 1)},${py(0)} L${px(0)},${py(0)} Z`} fill={`url(#${gid}a${k})`} />}
              <path d={d} fill="none" stroke={s.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          );
        })}
        {hover != null && (
          <g>
            <line x1={px(hover)} x2={px(hover)} y1={pad.t} y2={height - pad.b} stroke="#a58b66" strokeDasharray="3 3" />
            {series.map((s) => s.values[hover] != null && (
              <circle key={s.name} cx={px(hover)} cy={py(s.values[hover]!)} r={4.5} fill={s.color} stroke="#fff" strokeWidth={2} />
            ))}
          </g>
        )}
      </svg>
      {hover != null && (
        <Tooltip x={px(hover)} y={20} w={w}>
          <b>Day {x[hover]}</b>
          {series.map((s) => (
            <div key={s.name} className="tip-row"><i style={{ background: s.color }} />{s.name}<span>{s.values[hover] == null ? "—" : format(s.values[hover]!)}</span></div>
          ))}
        </Tooltip>
      )}
    </div>
  );
}

/** Vertical bars, one series. Each bar is its own hover target. */
export function BarChart({ labels, values, color = SERIES[2], height = 150, format = (v) => String(v), title, minMax = 1 }: {
  labels: (string | number)[]; values: number[]; color?: string; height?: number; format?: (v: number) => string; title?: string; minMax?: number;
}) {
  const [w, setW] = useState(320);
  const [hover, setHover] = useState<number | null>(null);
  const pad = { l: 38, r: 6, t: 8, b: 20 };
  const max = niceMax(Math.max(minMax, ...values));
  const n = Math.max(1, values.length);
  const slot = (w - pad.l - pad.r) / n;
  const bw = Math.max(2, Math.min(18, slot - 2));
  const py = (v: number) => pad.t + (1 - v / max) * (height - pad.t - pad.b);
  const step = Math.max(1, Math.ceil(n / 8));
  return (
    <div className="chart" ref={(el) => { if (el && Math.abs(el.clientWidth - w) > 2) setW(el.clientWidth); }} aria-label={title}>
      <svg width={w} height={height}>
        {[0, 0.5, 1].map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={w - pad.r} y1={py(max * t)} y2={py(max * t)} stroke={GRID} />
            <text x={pad.l - 6} y={py(max * t) + 3.5} fontSize={10} fill={INK2} textAnchor="end">{format(max * t)}</text>
          </g>
        ))}
        {values.map((v, i) => {
          const x = pad.l + i * slot + (slot - bw) / 2;
          const h = Math.max(v > 0 ? 2 : 0, py(0) - py(v));
          const r = Math.min(4, bw / 2, h);
          const y = py(0) - h;
          return (
            <g key={i} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
              <rect x={pad.l + i * slot} y={pad.t} width={slot} height={height - pad.t - pad.b} fill="transparent" />
              {h > 0 && (
                <path d={`M${x},${py(0)} V${y + r} Q${x},${y} ${x + r},${y} H${x + bw - r} Q${x + bw},${y} ${x + bw},${y + r} V${py(0)} Z`}
                  fill={color} opacity={hover == null || hover === i ? 1 : 0.55} />
              )}
              {(i % step === 0 || i === n - 1) && <text x={x + bw / 2} y={height - 5} fontSize={10} fill={INK2} textAnchor="middle">{labels[i]}</text>}
            </g>
          );
        })}
      </svg>
      {hover != null && (
        <Tooltip x={pad.l + hover * slot + slot / 2} y={10} w={w}>
          <b>Day {labels[hover]}</b>
          <div className="tip-row"><i style={{ background: color }} />{title ?? "Value"}<span>{format(values[hover])}</span></div>
        </Tooltip>
      )}
    </div>
  );
}

/** Donut for parts of a whole (≤ 4 parts), legend with values beside it. */
export function Donut({ parts, size = 132, center, format = (v) => String(v) }: {
  parts: { name: string; value: number; color: string }[]; size?: number; center?: ReactNode; format?: (v: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const total = parts.reduce((s, p) => s + p.value, 0) || 1;
  const r = size / 2 - 10, c = size / 2, sw = 16;
  const arcs = useMemo(() => {
    let a = -Math.PI / 2;
    return parts.map((p) => {
      const span = (p.value / total) * Math.PI * 2;
      const gap = parts.length > 1 ? 0.03 : 0;
      const a0 = a + gap, a1 = a + span - gap;
      a += span;
      const large = a1 - a0 > Math.PI ? 1 : 0;
      return `M${c + r * Math.cos(a0)},${c + r * Math.sin(a0)} A${r},${r} 0 ${large} 1 ${c + r * Math.cos(a1)},${c + r * Math.sin(a1)}`;
    });
  }, [parts, total, r, c]);
  return (
    <div className="donut">
      <svg width={size} height={size}>
        <circle cx={c} cy={c} r={r} fill="none" stroke="#f0e2c6" strokeWidth={sw} />
        {arcs.map((d, i) => parts[i].value > 0 && (
          <path key={i} d={d} fill="none" stroke={parts[i].color} strokeWidth={hover === i ? sw + 4 : sw}
            onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} />
        ))}
        <foreignObject x={c - 40} y={c - 22} width={80} height={44}>
          <div className="donut-center">{hover != null ? <><b>{Math.round((parts[hover].value / total) * 100)}%</b><span>{parts[hover].name}</span></> : center}</div>
        </foreignObject>
      </svg>
      <ul>
        {parts.map((p, i) => (
          <li key={p.name} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)} className={hover === i ? "on" : ""}>
            <i style={{ background: p.color }} />{p.name}
            <span>{Math.round((p.value / total) * 100)}%</span>
            <small>{format(p.value)}</small>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Tiny line, no axes: for cards. */
export function Sparkline({ values, color = SERIES[0], width = 90, height = 26, max }: {
  values: number[]; color?: string; width?: number; height?: number; max?: number;
}) {
  if (values.length < 2) return <svg width={width} height={height} />;
  const m = max ?? Math.max(1, ...values);
  const p = values.map((v, i) => `${(i / (values.length - 1)) * (width - 4) + 2},${height - 3 - (v / m) * (height - 6)}`);
  const last = p[p.length - 1].split(",");
  return (
    <svg width={width} height={height} className="spark">
      <path d={`M${p.join(" L")}`} fill="none" stroke={color} strokeWidth={1.6} strokeLinejoin="round" />
      <circle cx={last[0]} cy={last[1]} r={2.5} fill={color} />
    </svg>
  );
}
