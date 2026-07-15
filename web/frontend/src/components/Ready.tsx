import type { Dict } from "../lib/i18n";
import { Card } from "./ui";

export default function Ready({ t }: { t: Dict }) {
  return (
    <Card className="p-6">
      <div className="flex items-center justify-between gap-6 flex-wrap">
        <div className="flex items-center gap-4">
          <div className="flex h-13 w-13 items-center justify-center rounded-full bg-brand-50 text-2xl dark:bg-slate-800">
            🎯
          </div>
          <div>
            <div className="text-lg font-bold">{t.readyTitle}</div>
            <div className="text-sm text-slate-500 dark:text-slate-400">{t.readyHint}</div>
          </div>
        </div>
        <div className="flex gap-3 flex-wrap">
          {t.chips.map((c) => (
            <div
              key={c.h}
              className="min-w-[150px] rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 dark:border-slate-800 dark:bg-slate-900"
            >
              <div className="text-sm font-semibold">
                {c.icon} {c.h}
              </div>
              <div className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">{c.s}</div>
            </div>
          ))}
        </div>
      </div>
    </Card>
  );
}
