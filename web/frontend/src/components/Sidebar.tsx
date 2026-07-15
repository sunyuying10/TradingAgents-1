import type { Dict, Lang } from "../lib/i18n";

export interface Settings {
  date: string;
  provider: string;
  deepModel: string;
  quickModel: string;
  backendUrl: string;
  fast: boolean;
  debateRounds: number;
  riskRounds: number;
  validateBefore: boolean;
}

interface Props {
  t: Dict;
  lang: Lang;
  setLang: (l: Lang) => void;
  s: Settings;
  set: (patch: Partial<Settings>) => void;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block mb-3">
      <span className="block text-xs font-medium text-slate-500 dark:text-slate-400 mb-1">{label}</span>
      {children}
    </label>
  );
}

const inputCls =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm " +
  "focus:border-brand focus:ring-1 focus:ring-brand outline-none " +
  "dark:border-slate-700 dark:bg-slate-800";

export default function Sidebar({ t, lang, setLang, s, set }: Props) {
  return (
    <aside className="w-72 shrink-0 border-r border-slate-200 dark:border-slate-800 p-5 h-screen sticky top-0 overflow-y-auto">
      <div className="flex items-center gap-2 mb-5">
        <span className="text-xl">🔷</span>
        <span className="font-bold">{t.title}</span>
      </div>

      <div className="mb-5">
        <span className="block text-xs font-medium text-slate-500 mb-2">Language / 语言</span>
        <div className="flex gap-2">
          {(["en", "zh"] as Lang[]).map((l) => (
            <button
              key={l}
              onClick={() => setLang(l)}
              className={
                "flex-1 rounded-lg px-3 py-1.5 text-sm border transition " +
                (lang === l
                  ? "border-brand text-brand font-semibold bg-brand-50 dark:bg-slate-800"
                  : "border-slate-300 text-slate-500 dark:border-slate-700")
              }
            >
              {l === "en" ? "English" : "中文"}
            </button>
          ))}
        </div>
      </div>

      <h3 className="text-sm font-bold mb-3">{t.runSettings}</h3>
      <Field label={t.analysisDate}>
        <input type="date" className={inputCls} value={s.date} onChange={(e) => set({ date: e.target.value })} />
      </Field>

      <div className="border-t border-slate-200 dark:border-slate-800 my-4" />
      <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500 mb-3">{t.modelHeader}</h4>
      <Field label={t.provider}>
        <input className={inputCls} value={s.provider} onChange={(e) => set({ provider: e.target.value })} />
      </Field>
      <Field label={t.deepModel}>
        <input className={inputCls} value={s.deepModel} onChange={(e) => set({ deepModel: e.target.value })} />
      </Field>
      <Field label={t.quickModel}>
        <input className={inputCls} value={s.quickModel} onChange={(e) => set({ quickModel: e.target.value })} />
      </Field>
      <Field label={t.backendUrl}>
        <input className={inputCls} value={s.backendUrl} onChange={(e) => set({ backendUrl: e.target.value })} />
      </Field>

      <div className="border-t border-slate-200 dark:border-slate-800 my-4" />
      <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500 mb-3">{t.depth}</h4>
      <label className="flex items-center gap-2 mb-3 cursor-pointer">
        <input type="checkbox" className="accent-brand" checked={s.fast} onChange={(e) => set({ fast: e.target.checked })} />
        <span className="text-sm">⚡ {t.fastMode}</span>
      </label>
      <Field label={`${t.debateRounds}: ${s.fast ? 1 : s.debateRounds}`}>
        <input type="range" min={1} max={5} value={s.fast ? 1 : s.debateRounds} disabled={s.fast}
          className="w-full accent-brand disabled:opacity-40"
          onChange={(e) => set({ debateRounds: +e.target.value })} />
      </Field>
      <Field label={`${t.riskRounds}: ${s.fast ? 1 : s.riskRounds}`}>
        <input type="range" min={1} max={5} value={s.fast ? 1 : s.riskRounds} disabled={s.fast}
          className="w-full accent-brand disabled:opacity-40"
          onChange={(e) => set({ riskRounds: +e.target.value })} />
      </Field>

      <label className="flex items-center gap-2 mt-2 cursor-pointer">
        <input type="checkbox" className="accent-brand" checked={s.validateBefore} onChange={(e) => set({ validateBefore: e.target.checked })} />
        <span className="text-sm">{t.validateBefore}</span>
      </label>
    </aside>
  );
}
