import type { Dict } from "../lib/i18n";
import { STAGES } from "../lib/i18n";
import { Card } from "./ui";

export interface RunProgress {
  n: number;
  tickers: Record<string, { stages: string[]; status: string }>;
}

export default function Progress({ t, p }: { t: Dict; p: RunProgress }) {
  const entries = Object.entries(p.tickers);
  const done = entries.filter(([, v]) => v.status === "done" || v.status === "error").length;
  return (
    <Card className="p-6">
      <div className="flex items-center gap-3 mb-4">
        <span className="inline-block h-4 w-4 rounded-full border-2 border-brand border-t-transparent animate-spin" />
        <span className="font-semibold">{t.analyzingN(done, p.n)}</span>
      </div>
      <div className="space-y-2">
        {entries.map(([tk, v]) => (
          <div key={tk} className="flex items-center gap-3 text-sm">
            <span className="w-24 font-medium truncate">{tk}</span>
            <div className="flex gap-1">
              {STAGES.map((s) => {
                const complete = v.stages.includes(s);
                return (
                  <span
                    key={s}
                    title={t.tabs[s]}
                    className={
                      "h-2.5 w-2.5 rounded-full " +
                      (complete
                        ? "bg-emerald-500"
                        : v.status === "error"
                          ? "bg-rose-300"
                          : "bg-slate-200 dark:bg-slate-700")
                    }
                  />
                );
              })}
            </div>
            <span className="text-xs text-slate-400 w-10">
              {v.status === "done" ? "✅" : v.status === "error" ? "❌" : `${v.stages.length}/${STAGES.length}`}
            </span>
          </div>
        ))}
      </div>
    </Card>
  );
}
