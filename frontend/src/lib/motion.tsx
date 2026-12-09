/* Small motion kit (no dependencies): count-up numbers, rolling digits,
   a segmented control with a sliding spring thumb, hold-to-confirm buttons.
   Everything respects prefers-reduced-motion through CSS + the check below. */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

export const reducedMotion = () =>
  typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

const easeOutExpo = (t: number) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t));

/** Animate from the previous value to the new one. */
export function useCountUp(value: number, ms = 900) {
  const [shown, setShown] = useState(value);
  const from = useRef(value);
  useEffect(() => {
    if (reducedMotion()) { setShown(value); from.current = value; return; }
    const start = performance.now(), a = from.current, b = value;
    let raf = 0;
    const tick = (now: number) => {
      const t = Math.min(1, (now - start) / ms);
      setShown(a + (b - a) * easeOutExpo(t));
      if (t < 1) raf = requestAnimationFrame(tick);
      else from.current = b;
    };
    raf = requestAnimationFrame(tick);
    return () => { cancelAnimationFrame(raf); from.current = b; };
  }, [value, ms]);
  return shown;
}

export function CountUp({ value, format = (v) => Math.round(v).toString(), ms }: { value: number; format?: (v: number) => string; ms?: number }) {
  const v = useCountUp(value, ms);
  return <span className="tabnum">{format(v)}</span>;
}

/** Odometer: each digit rolls into place. */
export function RollingNumber({ value, digits = 2 }: { value: number; digits?: number }) {
  const s = String(Math.max(0, value)).padStart(digits, "0");
  return (
    <span className="roll" aria-label={String(value)}>
      {s.split("").map((d, i) => (
        <span key={i} className="roll-col" aria-hidden>
          <span className="roll-strip" style={{ transform: `translateY(-${Number(d) * 10}%)` }}>
            {"0123456789".split("").map((n) => <span key={n}>{n}</span>)}
          </span>
        </span>
      ))}
    </span>
  );
}

/** Segmented control whose thumb slides (spring easing) to the chosen option. */
export function SlideSeg<T extends string>({ options, value, onChange, className = "" }: {
  options: { k: T; n: ReactNode }[]; value: T; onChange: (v: T) => void; className?: string;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const [thumb, setThumb] = useState<{ x: number; w: number } | null>(null);
  useLayoutEffect(() => {
    const el = wrap.current?.querySelector<HTMLButtonElement>(`[data-k="${CSS.escape(value)}"]`);
    if (el) setThumb({ x: el.offsetLeft, w: el.offsetWidth });
  }, [value, options.length]);
  useEffect(() => {
    const ro = new ResizeObserver(() => {
      const el = wrap.current?.querySelector<HTMLButtonElement>(`[data-k="${CSS.escape(value)}"]`);
      if (el) setThumb({ x: el.offsetLeft, w: el.offsetWidth });
    });
    if (wrap.current) ro.observe(wrap.current);
    return () => ro.disconnect();
  }, [value]);
  return (
    <div className={`seg slide ${className}`} ref={wrap} role="tablist">
      {thumb && <span className="seg-thumb" style={{ transform: `translateX(${thumb.x}px)`, width: thumb.w }} />}
      {options.map((o) => (
        <button key={o.k} data-k={o.k} role="tab" aria-selected={value === o.k} className={value === o.k ? "on" : ""} onClick={() => onChange(o.k)}>{o.n}</button>
      ))}
    </div>
  );
}

/** Hold to confirm: a ring fills while pressed; fires when full. */
export function HoldButton({ onConfirm, disabled, children, ms = 650, className = "" }: {
  onConfirm: () => void; disabled?: boolean; children: ReactNode; ms?: number; className?: string;
}) {
  const [p, setP] = useState(0);
  const [done, setDone] = useState(false);
  const raf = useRef(0);
  const start = () => {
    if (disabled) return;
    const t0 = performance.now();
    const tick = (now: number) => {
      const t = Math.min(1, (now - t0) / ms);
      setP(t);
      if (t < 1) raf.current = requestAnimationFrame(tick);
      else { setDone(true); onConfirm(); window.setTimeout(() => { setDone(false); setP(0); }, 700); }
    };
    raf.current = requestAnimationFrame(tick);
  };
  const stop = () => { cancelAnimationFrame(raf.current); if (!done) setP(0); };
  const r = 9, c = 2 * Math.PI * r;
  return (
    <button className={`hold ${done ? "done" : ""} ${className}`} disabled={disabled}
      onPointerDown={start} onPointerUp={stop} onPointerLeave={stop}
      onKeyDown={(e) => { if ((e.key === "Enter" || e.key === " ") && !disabled) { e.preventDefault(); onConfirm(); } }}
      title="Press and hold">
      <span className="hold-fill" style={{ transform: `scaleX(${p})` }} />
      <svg width="22" height="22" className="hold-ring" aria-hidden>
        <circle cx="11" cy="11" r={r} fill="none" stroke="currentColor" strokeOpacity=".2" strokeWidth="2.4" />
        <circle cx="11" cy="11" r={r} fill="none" stroke="currentColor" strokeWidth="2.4" strokeDasharray={c} strokeDashoffset={c * (1 - p)} transform="rotate(-90 11 11)" strokeLinecap="round" />
      </svg>
      <span className="hold-label">{children}</span>
    </button>
  );
}

/** Mouse-follow tilt + shine for cards. */
export function useTilt<T extends HTMLElement>(max = 6) {
  const ref = useRef<T>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || reducedMotion()) return;
    const move = (e: PointerEvent) => {
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
      el.style.setProperty("--rx", `${(-y * max).toFixed(2)}deg`);
      el.style.setProperty("--ry", `${(x * max).toFixed(2)}deg`);
      el.style.setProperty("--mx", `${((x + 0.5) * 100).toFixed(1)}%`);
      el.style.setProperty("--my", `${((y + 0.5) * 100).toFixed(1)}%`);
    };
    const leave = () => { el.style.setProperty("--rx", "0deg"); el.style.setProperty("--ry", "0deg"); };
    el.addEventListener("pointermove", move);
    el.addEventListener("pointerleave", leave);
    return () => { el.removeEventListener("pointermove", move); el.removeEventListener("pointerleave", leave); };
  }, [max]);
  return ref;
}
