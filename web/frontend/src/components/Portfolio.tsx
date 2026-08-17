import type { Dict } from "../lib/i18n";
import type { PortfolioRow } from "../lib/types";
import { MARKET_META, detectMarket } from "../lib/markets";
import { Card } from "./ui";

interface Props {
  t: Dict;
  usStocks: string[];
  aStocks: { code: string; name: string }[];
  rows: PortfolioRow[];
  setRows: (r: PortfolioRow[]) => void;
  nextId: React.MutableRefObject<number>;
}

const numCls =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm " +
  "focus:border-brand focus:ring-1 focus:ring-brand outline-none " +
  "dark:border-slate-700 dark:bg-slate-800";

export default function Portfolio({ t, usStocks, aStocks, rows, setRows, nextId }: Props) {
  const patch = (id: number, p: Partial<PortfolioRow>) =>
    setRows(rows.map((r) => (r.id === id ? { ...r, ...p } : r)));
  const del = (id: number) => setRows(rows.filter((r) => r.id !== id));
  const add = () =>
    setRows([...rows, { id: nextId.current++, ticker: "", cost: null, shares: null, budget: null, price: null, enabled: true }]);
  // Checked = included in run/consensus; undefined counts as checked (old rows).
  const isOn = (r: PortfolioRow) => r.enabled !== false;
  const allOn = rows.length > 0 && rows.every(isOn);
  const setAll = (on: boolean) => setRows(rows.map((r) => ({ ...r, enabled: on })));

  return (
    <Card className="p-6">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-brand text-white text-sm font-bold">
              1
            </span>
            <h2 className="text-lg font-bold">{t.portfolio}</h2>
          </div>
          <p className="mt-1.5 text-sm text-slate-500 dark:text-slate-400 leading-relaxed">
            {t.portfolioHelp1}
            <br />
            {t.portfolioHelp2}
          </p>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-[0.82rem] text-emerald-700 max-w-xs dark:border-emerald-900 dark:bg-emerald-950 dark:text-emerald-300">
          💡 {t.tip}
        </div>
      </div>

      <div className="mt-4 flex justify-end">
        <button
          onClick={add}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
        >
          ＋ {t.addRow}
        </button>
      </div>

      {/* Autocomplete: US names from the backend + a curated A-share list (code + name). */}
      <datalist id="pf-tickers">
        {usStocks.map((s) => (
          <option key={s} value={s} />
        ))}
        {aStocks.map((s) => (
          <option key={s.code} value={s.code} label={s.name} />
        ))}
      </datalist>

      <div className="mt-3 overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <th className="py-2 pr-2 w-8 font-semibold">
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-brand cursor-pointer"
                  checked={allOn}
                  onChange={(e) => setAll(e.target.checked)}
                  title={t.colRun}
                />
              </th>
              <th className="py-2 pr-3 font-semibold">{t.colTicker}</th>
              <th className="py-2 px-3 font-semibold">{t.colCost}</th>
              <th className="py-2 px-3 font-semibold">{t.colShares}</th>
              <th className="py-2 px-3 font-semibold">{t.colPrice}</th>
              <th className="py-2 px-3 font-semibold">{t.colBudget}</th>
              <th className="py-2 pl-3 w-10" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const mkt = detectMarket(r.ticker);
              const meta = MARKET_META[mkt];
              const isA = mkt === "A";
              const lotText =
                isA && r.shares != null && r.shares > 0
                  ? r.shares % 100 === 0
                    ? `= ${r.shares / 100} ${t.lotUnit}`
                    : `${t.oddLot}`
                  : "";
              return (
                <tr
                  key={r.id}
                  className={
                    "border-t border-slate-100 dark:border-slate-800 align-top " +
                    (isOn(r) ? "" : "opacity-40")
                  }
                >
                  <td className="py-2 pr-2 w-8">
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-brand cursor-pointer mt-2.5"
                      checked={isOn(r)}
                      onChange={(e) => patch(r.id, { enabled: e.target.checked })}
                      title={t.colRun}
                    />
                  </td>
                  <td className="py-2 pr-3 w-44">
                    <input
                      list="pf-tickers"
                      className={numCls + " uppercase"}
                      placeholder={t.phTicker}
                      value={r.ticker}
                      onChange={(e) => patch(r.id, { ticker: e.target.value.toUpperCase() })}
                    />
                    {r.ticker.trim() && (
                      <span
                        className={
                          "inline-block mt-1 text-[0.7rem] px-1.5 py-0.5 rounded-full " +
                          (isA
                            ? "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                            : "bg-sky-50 text-sky-700 dark:bg-sky-950 dark:text-sky-300")
                        }
                      >
                        {meta.badge}
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-3">
                    <div className="relative">
                      <span className="absolute left-3 top-[0.6rem] text-slate-400 text-sm">{meta.ccy}</span>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        placeholder={t.phCost}
                        className={numCls + " pl-6"}
                        value={r.cost ?? ""}
                        onChange={(e) => patch(r.id, { cost: e.target.value === "" ? null : +e.target.value })}
                      />
                    </div>
                  </td>
                  <td className="py-2 px-3">
                    <input
                      type="number"
                      step={meta.lot}
                      min="0"
                      placeholder={t.phShares}
                      className={numCls}
                      value={r.shares ?? ""}
                      onChange={(e) => patch(r.id, { shares: e.target.value === "" ? null : +e.target.value })}
                    />
                    {lotText && (
                      <span
                        className={
                          "block mt-1 text-[0.7rem] " +
                          (r.shares != null && r.shares % 100 !== 0 ? "text-rose-500" : "text-slate-400")
                        }
                      >
                        {lotText}
                      </span>
                    )}
                  </td>
                  <td className="py-2 px-3">
                    <div className="relative">
                      <span className="absolute left-3 top-[0.6rem] text-slate-400 text-sm">{meta.ccy}</span>
                      <input
                        type="number"
                        step="0.01"
                        min="0"
                        placeholder={t.phPrice}
                        className={numCls + " pl-6"}
                        value={r.price ?? ""}
                        onChange={(e) => patch(r.id, { price: e.target.value === "" ? null : +e.target.value })}
                      />
                    </div>
                    <span className="block mt-1 text-[0.7rem] text-slate-400">{t.priceHint}</span>
                  </td>
                  <td className="py-2 px-3">
                    <div className="relative">
                      <span className="absolute left-3 top-[0.6rem] text-slate-400 text-sm">{meta.ccy}</span>
                      <input
                        type="number"
                        step="100"
                        min="0"
                        placeholder={t.phBudget}
                        className={numCls + " pl-6"}
                        value={r.budget ?? ""}
                        onChange={(e) => patch(r.id, { budget: e.target.value === "" ? null : +e.target.value })}
                      />
                    </div>
                    <span className="block mt-1 text-[0.7rem] text-slate-400">{t.budgetHint}</span>
                  </td>
                  <td className="py-2 pl-3">
                    <button
                      onClick={() => del(r.id)}
                      className="text-rose-500 hover:text-rose-700 text-lg leading-none"
                      title="delete row"
                    >
                      🗑
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
