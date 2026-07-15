import type { Dict } from "../lib/i18n";
import type { ConsensusResult } from "../lib/types";

// Colour a rating bucket: bullish green, bearish red, neutral amber.
function toneOf(sig: string): string {
  const s = sig.toLowerCase();
  if (s.includes("buy") || s.includes("overweight")) return "bg-emerald-500";
  if (s.includes("sell") || s.includes("underweight")) return "bg-rose-500";
  return "bg-amber-400";
}

export default function Consensus({ t, c }: { t: Dict; c: ConsensusResult }) {
  if (!c.n) return <div className="text-sm text-slate-500">{t.consNoResult}</div>;
  const votes = Object.entries(c.votes).sort((a, b) => b[1] - a[1]);
  const pct = (v: number) => (v / c.n) * 100;
  const lowAgreement = c.agreement < 0.6;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-baseline gap-3 mb-1">
        <h3 className="text-lg font-bold">🎯 {c.ticker}</h3>
        <span className="text-sm text-slate-500">{t.consTitle(c.n)}</span>
        {c.price != null && <span className="text-sm text-slate-500">· {t.live} ${c.price}</span>}
      </div>

      {/* Vote distribution bar */}
      <div className="mt-3 mb-2 flex h-3 w-full overflow-hidden rounded-full">
        {votes.map(([sig, v]) => (
          <div key={sig} className={toneOf(sig)} style={{ width: `${pct(v)}%` }} title={`${sig} ${v}/${c.n}`} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {votes.map(([sig, v]) => (
          <span key={sig} className="text-slate-600 dark:text-slate-300">
            <span className={`inline-block h-2 w-2 rounded-full align-middle ${toneOf(sig)}`} /> {sig}{" "}
            <span className="tabular-nums font-medium">{v}/{c.n}</span>
          </span>
        ))}
      </div>

      <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-800/50">
          <div className="text-xs text-slate-500">{t.consModal}</div>
          <div className="text-lg font-bold">{c.modal_signal}</div>
          <div className="text-xs text-slate-500">{Math.round(c.agreement * 100)}% {t.consAgree}</div>
        </div>
        <div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-800/50">
          <div className="text-xs text-slate-500">{t.consTarget}</div>
          <div className="text-lg font-bold">{c.target ? `$${c.target.median}` : "—"}</div>
          {c.target && <div className="text-xs text-slate-500">{t.consRange} ${c.target.lo}–${c.target.hi}</div>}
        </div>
        <div className="rounded-xl bg-slate-50 p-3 dark:bg-slate-800/50">
          <div className="text-xs text-slate-500">{t.consStop}</div>
          <div className="text-lg font-bold">{c.stop ? `$${c.stop.median}` : "—"}</div>
          {c.stop && <div className="text-xs text-slate-500">{t.consRange} ${c.stop.lo}–${c.stop.hi}</div>}
        </div>
      </div>

      <div
        className={`mt-4 text-sm px-3 py-2 rounded-lg ${
          lowAgreement
            ? "border border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-300"
            : "text-slate-500"
        }`}
      >
        {lowAgreement ? `⚠️ ${t.consDivergent}` : t.consStable}
      </div>
      <div className="mt-2 text-xs text-slate-400">{t.disclaimer}</div>
    </div>
  );
}
