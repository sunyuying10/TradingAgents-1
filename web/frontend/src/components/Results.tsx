import { Fragment, useState } from "react";
import type { Dict } from "../lib/i18n";
import { STAGES, STAGE_EMOJI } from "../lib/i18n";
import type { Order, Plan, Reports, TickerResult } from "../lib/types";
import { md } from "../lib/md";
import { Card, signalStyle } from "./ui";

function Metric({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 px-4 py-3 dark:border-slate-800">
      <div className="text-xs text-slate-500">{label}</div>
      <div className={"text-lg font-bold tabular-nums " + (tone ?? "")}>{value}</div>
      {sub && <div className={"text-xs " + (tone ?? "text-slate-500")}>{sub}</div>}
    </div>
  );
}

function orderPrice(t: Dict, o: Order): string {
  const px = `$${o.price}`;
  if (o.type === "buy_breakout") return `${t.weeklyClose} ${px}`;
  if (o.type === "sell_break") return `${t.ifBreaks} ${px}`;
  return px;
}

function ActionPlan({ t, plan, topBorder = true }: { t: Dict; plan: Plan; topBorder?: boolean }) {
  return (
    <div className={topBorder ? "mt-5 border-t border-slate-200 dark:border-slate-800 pt-4" : "mt-3"}>
      <div className="flex items-center gap-2 mb-3">
        <h3 className="font-bold">📌 {t.planHeader}</h3>
        {plan.market === "A" && (
          <span className="text-xs px-2 py-0.5 rounded-full bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300">
            A股 · 1手={plan.lot_size}股
          </span>
        )}
      </div>
      {plan.live_price != null && plan.price != null &&
        Math.abs((plan.live_price - plan.price) / plan.price) >= 0.015 && (
        <div className="mb-3 text-sm px-3 py-2 rounded-lg border border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-300">
          ⚠️ {t.staleWarn(plan.price, plan.live_price)}
        </div>
      )}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mb-4">
        <Metric label={t.live} value={plan.price != null ? `$${plan.price}` : "—"} />
        <Metric label={t.yourCost} value={plan.cost != null ? `$${plan.cost.toFixed(2)}` : "—"} />
        <Metric
          label={t.pnl}
          value={plan.pnl ? `$${plan.pnl.abs.toLocaleString()}` : "—"}
          sub={plan.pnl ? `${plan.pnl.pct > 0 ? "+" : ""}${plan.pnl.pct}%` : undefined}
          tone={plan.pnl ? (plan.pnl.pct >= 0 ? "text-emerald-600" : "text-rose-600") : undefined}
        />
        <Metric label={t.target} value={plan.target != null ? `$${plan.target}` : "—"} />
      </div>

      {plan.orders.length > 0 && (
        <div className="overflow-x-auto mb-3">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs uppercase tracking-wide text-slate-500">
                <th className="py-2 pr-3">{t.cAction}</th>
                <th className="py-2 px-3">{t.cPrice}</th>
                <th className="py-2 px-3">{t.cShares}</th>
                <th className="py-2 pl-3">{t.cNote}</th>
              </tr>
            </thead>
            <tbody>
              {plan.orders.map((o, i) => (
                <tr key={i} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-2 pr-3 font-medium">{t.order[o.type]}</td>
                  <td className="py-2 px-3 tabular-nums">{orderPrice(t, o)}</td>
                  <td className="py-2 px-3 tabular-nums">{o.shares != null ? o.shares : t.perBudget}</td>
                  <td className="py-2 pl-3 text-slate-500">{t.orderNote[o.note] ?? o.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ul className="space-y-1 text-sm">
        {plan.notes.map((n, i) => {
          let text = "";
          if (n.type === "blended") text = t.blended(n.blended!, n.upside);
          else if (n.type === "entry") text = t.entry(n.shares!, n.invested!, n.avg!, n.upside);
          else if (n.type === "realized") text = t.realized(n.value!);
          else if (n.type === "keep") text = t.keep(n.shares!, n.pct!);
          else text = t.note[n.type] ?? n.type;
          return (
            <li key={i} className="text-slate-600 dark:text-slate-300">
              • {text}
            </li>
          );
        })}
      </ul>

      {plan.stop != null && (
        <div className="mt-2 text-sm">
          🛑 <span className="font-semibold">{t.stopReview}</span>: ${plan.stop} — {t.stopNote}
        </div>
      )}
      <div className="mt-3 text-xs text-slate-400">{t.disclaimer}</div>
    </div>
  );
}

function Report({ text, empty }: { text: string; empty: string }) {
  if (!text || !text.trim()) return <div className="text-slate-400 text-sm">{empty}</div>;
  return <div className="report text-sm" dangerouslySetInnerHTML={{ __html: md(text) }} />;
}

function TickerHeader({ r }: { r: TickerResult }) {
  const sig = signalStyle(r.signal);
  return (
    <div className="flex items-center gap-2 font-semibold text-lg">
      <span className={"h-2.5 w-2.5 rounded-full " + sig.dot} />
      {r.ticker}
      <span className={"text-sm px-2 py-0.5 rounded-full " + sig.chip}>{r.signal}</span>
    </div>
  );
}

// Collapsible tabbed full-report viewer — reused by the ticker card, the modal,
// and the consensus card (which shows one representative draw's reports).
export function ReportViewer({ t, reports }: { t: Dict; reports: Reports }) {
  const [showReport, setShowReport] = useState(false);
  const [tab, setTab] = useState<string>("final_trade_decision");
  return (
    <>
      <button
        onClick={() => setShowReport((v) => !v)}
        className="mt-4 text-sm text-slate-500 hover:text-brand flex items-center gap-1"
      >
        {showReport ? "▲" : "▼"} 📄 {t.fullReport}
      </button>
      {showReport && (
        <div className="mt-3">
          <div className="flex flex-wrap gap-1.5 mb-3">
            {STAGES.map((s) => (
              <button
                key={s}
                onClick={() => setTab(s)}
                className={
                  "text-xs rounded-lg px-2.5 py-1.5 border transition " +
                  (tab === s
                    ? "border-brand text-brand bg-brand-50 dark:bg-slate-800 font-medium"
                    : "border-slate-200 text-slate-500 dark:border-slate-800")
                }
              >
                {STAGE_EMOJI[s]} {t.tabs[s]}
              </button>
            ))}
          </div>
          <Report text={(reports as unknown as Record<string, string>)[tab]} empty={t.empty} />
        </div>
      )}
    </>
  );
}

// Action plan + collapsible full report — shared by the card view and the modal.
function TickerDetail({ t, r }: { t: Dict; r: TickerResult }) {
  return (
    <>
      <ActionPlan t={t} plan={r.plan} topBorder={false} />
      <ReportViewer t={t} reports={r.reports} />
    </>
  );
}

function TickerCard({ t, r }: { t: Dict; r: TickerResult }) {
  if (r.error) {
    return (
      <Card className="p-5">
        <div className="font-semibold text-rose-600">❌ {r.ticker}</div>
        <div className="text-sm text-slate-500 mt-1">{r.error}</div>
      </Card>
    );
  }
  return (
    <Card className="p-5">
      <TickerHeader r={r} />
      <TickerDetail t={t} r={r} />
    </Card>
  );
}

// One-line action digest for the table (e.g. "$201×36  $194×24  >$210×18").
function planSummary(t: Dict, plan?: Plan): string {
  if (!plan || plan.orders.length === 0) return t.summHold;
  return plan.orders
    .slice(0, 3)
    .map((o) => {
      const mark = o.type === "buy_breakout" || o.type === "sell_break" ? ">" : "";
      const sh = o.shares != null ? `×${o.shares}` : "";
      return `${mark}$${o.price}${sh}`;
    })
    .join("　");
}

function TableView({ t, results }: { t: Dict; results: TickerResult[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const num = "py-2.5 px-3 text-right tabular-nums";

  // Group by recommendation: Add (bullish) / Trim (bearish) / Hold (neutral).
  const GROUPS = [
    { key: "bullish", label: t.groupBuy, dot: "bg-emerald-500" },
    { key: "bearish", label: t.groupSell, dot: "bg-rose-500" },
    { key: "neutral", label: t.groupHold, dot: "bg-amber-400" },
  ];
  const groups = GROUPS.map((g) => ({
    ...g,
    rows: results.filter((r) => !r.error && r.plan?.action === g.key),
  })).filter((g) => g.rows.length > 0);
  const errored = results.filter((r) => r.error);

  const renderRow = (r: TickerResult) => {
    const sig = signalStyle(r.signal);
    const isOpen = open === r.ticker;
    const p = r.plan;
    return (
      <Fragment key={r.ticker}>
        <tr
          onClick={() => setOpen(isOpen ? null : r.ticker)}
          className={
            "border-t border-slate-100 dark:border-slate-800 hover:bg-slate-50 dark:hover:bg-slate-800/40 cursor-pointer " +
            (isOpen ? "bg-brand-50 dark:bg-slate-800/50" : "")
          }
        >
          <td className="py-2.5 pr-3 font-semibold">{r.ticker}</td>
          <td className="py-2.5 px-3">
            <span className={"px-2 py-0.5 rounded-full text-xs " + sig.chip}>{r.signal}</span>
          </td>
          <td className={num}>{p?.price != null ? `$${p.price}` : "—"}</td>
          <td className={num + (p?.pnl ? (p.pnl.pct >= 0 ? " text-emerald-600" : " text-rose-600") : "")}>
            {p?.pnl ? `${p.pnl.pct > 0 ? "+" : ""}${p.pnl.pct}%` : "—"}
          </td>
          <td className={num}>{p?.target != null ? `$${p.target}` : "—"}</td>
          <td className={num}>{p?.stop != null ? `$${p.stop}` : "—"}</td>
          <td className="py-2.5 px-3 text-slate-600 dark:text-slate-300 whitespace-nowrap tabular-nums">
            {planSummary(t, p)}
          </td>
          <td className="py-2.5 pl-3 text-slate-400">{isOpen ? "▲" : "▼"}</td>
        </tr>
        {isOpen && (
          <tr className="bg-slate-50/60 dark:bg-slate-800/20">
            <td colSpan={8} className="px-4 pb-4">
              <TickerDetail t={t} r={r} />
            </td>
          </tr>
        )}
      </Fragment>
    );
  };

  const groupHeader = (label: string, dot: string, count: number) => (
    <tr className="bg-slate-50 dark:bg-slate-800/40">
      <td colSpan={8} className="py-2 px-3">
        <span className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wide text-slate-600 dark:text-slate-300">
          <span className={"h-2 w-2 rounded-full " + dot} /> {label} · {count}
        </span>
      </td>
    </tr>
  );

  return (
    <Card className="p-4 overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-xs uppercase tracking-wide text-slate-500 border-b border-slate-200 dark:border-slate-700">
            <th className="py-2 pr-3">{t.sTicker}</th>
            <th className="py-2 px-3">{t.sSignal}</th>
            <th className="py-2 px-3 text-right">{t.sPrice}</th>
            <th className="py-2 px-3 text-right">{t.sPnl}</th>
            <th className="py-2 px-3 text-right">{t.sTarget}</th>
            <th className="py-2 px-3 text-right">{t.sStop}</th>
            <th className="py-2 px-3">{t.colAction}</th>
            <th className="py-2 pl-3 w-6" />
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => (
            <Fragment key={g.key}>
              {groupHeader(g.label, g.dot, g.rows.length)}
              {g.rows.map(renderRow)}
            </Fragment>
          ))}
          {errored.length > 0 && (
            <Fragment>
              {groupHeader("❌ " + t.groupFail, "bg-slate-400", errored.length)}
              {errored.map((r) => (
                <tr key={r.ticker} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-2.5 pr-3 font-medium">{r.ticker}</td>
                  <td className="py-2.5 px-3 text-rose-600" colSpan={7}>{r.error}</td>
                </tr>
              ))}
            </Fragment>
          )}
        </tbody>
      </table>
    </Card>
  );
}

export default function Results({ t, results }: { t: Dict; results: TickerResult[] }) {
  const [view, setView] = useState<"table" | "cards">("table");
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="font-bold">📋 {t.summary} · {results.length}</h2>
        <div className="inline-flex rounded-lg border border-slate-300 dark:border-slate-700 overflow-hidden text-sm">
          {(["table", "cards"] as const).map((v) => (
            <button
              key={v}
              onClick={() => setView(v)}
              className={"px-3 py-1.5 " + (view === v ? "bg-brand text-white" : "text-slate-600 dark:text-slate-300")}
            >
              {v === "table" ? `▤ ${t.viewTable}` : `▦ ${t.viewCards}`}
            </button>
          ))}
        </div>
      </div>

      {view === "table" ? (
        <TableView t={t} results={results} />
      ) : (
        <div
          className={
            results.length === 1
              ? ""
              : "grid grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3 gap-4 items-start"
          }
        >
          {results.map((r) => (
            <TickerCard key={r.ticker} t={t} r={r} />
          ))}
        </div>
      )}
    </div>
  );
}
