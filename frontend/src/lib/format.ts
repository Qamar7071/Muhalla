export const money = (cents: number, digits = 2) =>
  `$${(cents / 100).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
export const moneyShort = (cents: number) => {
  const d = cents / 100;
  if (Math.abs(d) >= 1000) return `$${(d / 1000).toFixed(1)}k`;
  return `$${d.toFixed(d < 100 ? 2 : 0)}`;
};
export const pct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`;
export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const weekday = (day: number) => (day <= 0 ? "Founding" : WEEKDAYS[(day - 1) % 7]);
export const initials = (name: string) =>
  name.replace(/\(.*\)/, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join("");
export const ITEM_LABEL: Record<string, string> = {
  food_grocery: "Grocery pack", food_bread: "Bread", food_cooked: "Cooked meal", cake: "Cake",
  repair: "Repair", medicine: "Medicine",
};
export const label = (s: string) => s.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Status for a 0..100 stat (or food days scaled). Status colours always ship with a label. */
export type Status = "good" | "warning" | "serious" | "critical";
export const statusOf = (v: number, max = 100): Status => {
  const r = v / max;
  if (r >= 0.6) return "good";
  if (r >= 0.35) return "warning";
  if (r >= 0.15) return "serious";
  return "critical";
};
export const STATUS_LABEL: Record<Status, string> = { good: "Stable", warning: "Strained", serious: "At risk", critical: "Critical" };
