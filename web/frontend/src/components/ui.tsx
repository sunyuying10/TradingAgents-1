import type { ReactNode } from "react";

// Card container matching the mockup (rounded, subtle border/shadow, dark-aware).
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div
      className={
        "rounded-2xl border border-slate-200 bg-white shadow-sm " +
        "dark:border-slate-800 dark:bg-slate-900 " +
        className
      }
    >
      {children}
    </div>
  );
}

export interface SignalStyle {
  emoji: string;
  dot: string; // tailwind bg for the status dot
  text: string; // tailwind text color
  chip: string; // pill bg/text
}

export function signalStyle(signal: string): SignalStyle {
  const s = (signal || "").trim().toUpperCase();
  if (s === "BUY" || s === "OVERWEIGHT")
    return { emoji: "🟢", dot: "bg-emerald-500", text: "text-emerald-600 dark:text-emerald-400", chip: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300" };
  if (s === "SELL" || s === "UNDERWEIGHT")
    return { emoji: "🔴", dot: "bg-rose-500", text: "text-rose-600 dark:text-rose-400", chip: "bg-rose-50 text-rose-700 dark:bg-rose-950 dark:text-rose-300" };
  if (s === "HOLD")
    return { emoji: "🟡", dot: "bg-amber-400", text: "text-amber-600 dark:text-amber-400", chip: "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300" };
  return { emoji: "⚪", dot: "bg-slate-400", text: "text-slate-500", chip: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300" };
}

export const fmtUsd = (n: number) =>
  "$" + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
