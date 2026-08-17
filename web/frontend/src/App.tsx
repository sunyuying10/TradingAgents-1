import { useEffect, useRef, useState } from "react";
import { T, type Lang } from "./lib/i18n";
import type { AppConfig, ConsensusResult, HistoryItem, PortfolioRow, TickerResult } from "./lib/types";
import { cancelRun, getConfig, getHistory, getRun, loadLatestResults, loadRunResult, startAnalyze, startConsensus } from "./lib/api";
import { signalStyle } from "./components/ui";
import Sidebar, { type Settings } from "./components/Sidebar";
import Portfolio from "./components/Portfolio";
import Ready from "./components/Ready";
import Progress, { type RunProgress } from "./components/Progress";
import Results from "./components/Results";
import Consensus from "./components/Consensus";

const today = () => new Date().toISOString().slice(0, 10);

export default function App() {
  const [lang, setLang] = useState<Lang>("zh");
  const [dark, setDark] = useState(false);
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [settings, setSettings] = useState<Settings>({
    date: today(), provider: "", deepModel: "", quickModel: "", backendUrl: "",
    fast: true, debateRounds: 1, riskRounds: 1, validateBefore: true,
  });
  // Portfolio rows persist in localStorage so edits survive a refresh. First-time
  // users get a single NVDA example row (blank), not fabricated holdings.
  const [rows, setRows] = useState<PortfolioRow[]>(() => {
    try {
      const saved = localStorage.getItem("ta_portfolio");
      if (saved) {
        const parsed = JSON.parse(saved);
        if (Array.isArray(parsed) && parsed.length) return parsed;
      }
    } catch {
      /* ignore malformed storage */
    }
    return [{ id: 0, ticker: "NVDA", cost: null, shares: null, budget: null, price: null, enabled: true }];
  });
  const nextId = useRef(rows.reduce((m, r) => Math.max(m, r.id), 0) + 1);
  const [running, setRunning] = useState(false);
  const [progress, setProgress] = useState<RunProgress | null>(null);
  const [results, setResults] = useState<TickerResult[]>([]);
  const [banner, setBanner] = useState<{ kind: "info" | "error"; text: string } | null>(null);
  const [history, setHistory] = useState<HistoryItem[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [busyLatest, setBusyLatest] = useState(false);
  const [consensus, setConsensus] = useState<ConsensusResult[] | null>(null);
  const [consProg, setConsProg] = useState<{ done: number; n: number } | null>(null);
  const [consN, setConsN] = useState(5);

  const t = T[lang];

  const refreshHistory = () => getHistory(6).then(setHistory).catch(() => {});
  useEffect(() => {
    refreshHistory();
  }, []);
  useEffect(() => {
    try {
      localStorage.setItem("ta_portfolio", JSON.stringify(rows));
    } catch {
      /* ignore quota/storage errors */
    }
  }, [rows]);

  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);

  useEffect(() => {
    getConfig()
      .then((c) => {
        setConfig(c);
        setSettings((s) => ({
          ...s, provider: c.provider, deepModel: c.deep_model,
          quickModel: c.quick_model, backendUrl: c.backend_url,
        }));
      })
      .catch(() => setBanner({ kind: "error", text: "Backend not reachable — start FastAPI on :8000." }));
  }, []);

  const set = (p: Partial<Settings>) => setSettings((s) => ({ ...s, ...p }));

  async function loadLatest() {
    const positions = rows
      .filter((r) => r.ticker.trim() && r.enabled !== false)
      .map((r) => ({ ticker: r.ticker.trim().toUpperCase(), cost: r.cost, shares: r.shares, budget: r.budget, price: r.price }));
    if (positions.length === 0) {
      setBanner({ kind: "error", text: t.needTicker });
      return;
    }
    setBanner(null);
    setBusyLatest(true);
    try {
      const res = await loadLatestResults({ positions, date: settings.date });
      if (res.every((r) => r.error)) setBanner({ kind: "error", text: t.noSaved });
      setResults(res);
    } catch (e) {
      setBanner({ kind: "error", text: String(e) });
    } finally {
      setBusyLatest(false);
    }
  }

  // Load one SPECIFIC past analysis (by its run id). Pass no holdings so the
  // backend restores the snapshot saved with that run — history stays faithful
  // to the holdings you analyzed at the time, not the current table.
  async function viewHistory(item: HistoryItem) {
    setBanner(null);
    try {
      const res = await loadRunResult({ run: item.run });
      setResults([res]);
    } catch (e) {
      setBanner({ kind: "error", text: String(e) });
    }
  }

  const runIdRef = useRef<string | null>(null);
  const stoppedRef = useRef(false);
  const stop = () => {
    stoppedRef.current = true;
    if (runIdRef.current) cancelRun(runIdRef.current);
    setBanner({ kind: "info", text: t.canceled });
    setRunning(false);
    setProgress(null);
  };

  async function run() {
    const positions = rows
      .filter((r) => r.ticker.trim() && r.enabled !== false)
      .map((r) => ({ ticker: r.ticker.trim().toUpperCase(), cost: r.cost, shares: r.shares, budget: r.budget, price: r.price }));
    if (positions.length === 0) {
      setBanner({ kind: "error", text: t.needTicker });
      return;
    }
    setBanner(null);
    setResults([]);
    setConsensus(null);
    setRunning(true);
    setProgress({ n: positions.length, tickers: {} });
    stoppedRef.current = false;

    const body = {
      positions,
      date: settings.date,
      provider: settings.provider,
      deep_model: settings.deepModel,
      quick_model: settings.quickModel,
      backend_url: settings.backendUrl,
      fast: settings.fast,
      debate_rounds: settings.debateRounds,
      risk_rounds: settings.riskRounds,
      language: lang === "zh" ? "简体中文" : "English",
      validate_tickers: settings.validateBefore,
    };

    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    try {
      const rid = await startAnalyze(body);
      runIdRef.current = rid;
      // Poll the job every 2s — short requests, immune to proxy buffering.
      for (;;) {
        if (stoppedRef.current) break;
        const st = await getRun(rid);
        // Normal runs always emit stages/status; the wider RunState type also
        // admits consensus's {done,n} rows, so narrow it back for <Progress>.
        if (st.progress)
          setProgress({ n: st.progress.n, tickers: (st.progress.tickers ?? {}) as RunProgress["tickers"] });
        setResults(st.results);
        if (st.autofix) setBanner({ kind: "info", text: t.autofix(st.autofix) });
        if (st.invalid) {
          setBanner({ kind: "error", text: t.invalidStop });
          break;
        }
        if (st.error) setBanner({ kind: "error", text: st.error });
        if (st.done) break;
        await sleep(2000);
      }
    } catch (e) {
      setBanner({ kind: "error", text: String(e) });
    } finally {
      runIdRef.current = null;
      setRunning(false);
      setProgress(null);
      refreshHistory();
    }
  }

  // Consensus: N independent draws for EVERY ticker in the list, each aggregated
  // into a vote split + median band. Tames the run-to-run signal flip-flop.
  async function runConsensus() {
    const positions = rows
      .filter((r) => r.ticker.trim() && r.enabled !== false)
      .map((r) => ({ ticker: r.ticker.trim().toUpperCase(), cost: r.cost, shares: r.shares, budget: r.budget, price: r.price }));
    if (positions.length === 0) {
      setBanner({ kind: "error", text: t.needTicker });
      return;
    }
    setBanner(null);
    setResults([]);
    setConsensus(null);
    setRunning(true);
    setConsProg({ done: 0, n: consN * positions.length });
    stoppedRef.current = false;

    const body = {
      positions,
      date: settings.date,
      provider: settings.provider,
      deep_model: settings.deepModel,
      quick_model: settings.quickModel,
      backend_url: settings.backendUrl,
      fast: settings.fast,
      debate_rounds: settings.debateRounds,
      risk_rounds: settings.riskRounds,
      language: lang === "zh" ? "简体中文" : "English",
      validate_tickers: settings.validateBefore,
    };

    const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
    try {
      const rid = await startConsensus(body, consN);
      runIdRef.current = rid;
      for (;;) {
        if (stoppedRef.current) break;
        const st = await getRun(rid);
        // Aggregate per-ticker draw counts into a single done/total for the bar.
        const tks = st.progress?.tickers ?? {};
        const done = Object.values(tks).reduce((a, v) => a + (v.done ?? 0), 0);
        const total = Object.values(tks).reduce((a, v) => a + (v.n ?? st.progress?.n ?? 0), 0);
        setConsProg({ done, n: total || consN * positions.length });
        // Show each ticker's consensus as soon as the backend publishes it.
        if (st.consensus && st.consensus.length) setConsensus(st.consensus);
        if (st.error) setBanner({ kind: "error", text: st.error });
        if (st.done) break;
        await sleep(2000);
      }
    } catch (e) {
      setBanner({ kind: "error", text: String(e) });
    } finally {
      runIdRef.current = null;
      setRunning(false);
      setConsProg(null);
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 text-slate-800 dark:bg-slate-950 dark:text-slate-100 flex">
      <Sidebar t={t} lang={lang} setLang={setLang} s={settings} set={set} />

      <main className="flex-1 min-w-0">
        {/* top bar */}
        <div className="flex items-center justify-end gap-3 px-8 py-4 border-b border-slate-200 dark:border-slate-800">
          <a
            href="#"
            target="_blank"
            className="text-sm rounded-lg border border-slate-300 px-3 py-1.5 dark:border-slate-700"
          >
            {t.docs}
          </a>
          <button
            onClick={() => setDark((v) => !v)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 dark:border-slate-700"
            title="toggle theme"
          >
            {dark ? "☀️" : "🌙"}
          </button>
        </div>

        <div className="max-w-[1500px] mx-auto px-8 py-6 space-y-5">
          <div>
            <h1 className="text-3xl font-bold flex items-center gap-2">🔷 {t.title}</h1>
            <p className="text-slate-500 dark:text-slate-400 mt-1">{t.caption}</p>
          </div>

          {config && (
            <Portfolio
              t={t}
              usStocks={config.us_stocks}
              aStocks={config.a_stocks}
              rows={rows}
              setRows={setRows}
              nextId={nextId}
            />
          )}

          <div className="flex gap-3">
            <button
              onClick={run}
              disabled={running}
              className="rounded-xl bg-brand hover:bg-brand-600 disabled:opacity-60 text-white font-semibold px-8 py-3 flex items-center gap-2"
            >
              {running ? (
                <span className="h-4 w-4 rounded-full border-2 border-white border-t-transparent animate-spin" />
              ) : (
                "▶"
              )}
              {running ? t.running : t.run}
            </button>
            {!running && (
              <div className="flex items-center gap-1">
                <button
                  onClick={runConsensus}
                  title={t.consN}
                  className="rounded-xl border border-brand/40 text-brand hover:bg-brand/5 font-semibold px-5 py-3 flex items-center gap-2 dark:hover:bg-brand/10"
                >
                  {t.consBtn(consN)}
                </button>
                <select
                  value={consN}
                  onChange={(e) => setConsN(Number(e.target.value))}
                  className="rounded-lg border border-slate-300 bg-white px-2 py-3 text-sm dark:border-slate-700 dark:bg-slate-900"
                  title={t.consN}
                >
                  {[3, 5, 7, 9].map((k) => (
                    <option key={k} value={k}>×{k}</option>
                  ))}
                </select>
              </div>
            )}
            {running && (
              <button
                onClick={stop}
                className="rounded-xl border border-rose-300 text-rose-600 hover:bg-rose-50 font-medium px-6 py-3 flex items-center gap-2 dark:border-rose-800 dark:text-rose-400 dark:hover:bg-rose-950"
              >
                ⏹ {t.stop}
              </button>
            )}
            {!running &&
              (results.length > 0 ? (
                <button
                  onClick={() => setResults([])}
                  className="rounded-xl border border-slate-300 text-slate-600 hover:bg-slate-50 px-5 py-3 flex items-center gap-2 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  🙈 {t.hideResults}
                </button>
              ) : (
                <button
                  onClick={loadLatest}
                  disabled={busyLatest}
                  className="rounded-xl border border-slate-300 text-slate-600 hover:bg-slate-50 px-5 py-3 flex items-center gap-2 disabled:opacity-60 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  {busyLatest ? (
                    <span className="h-4 w-4 rounded-full border-2 border-slate-400 border-t-transparent animate-spin" />
                  ) : (
                    "📂"
                  )}
                  {t.loadLatest}
                </button>
              ))}

            {/* Recent analyses — tucked into a dropdown so they don't clutter the page. */}
            {!running && history.length > 0 && (
              <div className="relative">
                <button
                  onClick={() => setHistoryOpen((v) => !v)}
                  className="rounded-xl border border-slate-300 text-slate-600 hover:bg-slate-50 px-5 py-3 flex items-center gap-2 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
                >
                  🕘 {t.recentTitle}
                  <span className="text-xs text-slate-400">({history.length})</span>
                  <span className="text-xs">{historyOpen ? "▲" : "▼"}</span>
                </button>
                {historyOpen && (
                  <>
                    <div className="fixed inset-0 z-10" onClick={() => setHistoryOpen(false)} />
                    <div className="absolute z-20 mt-1 left-0 min-w-[320px] rounded-xl border border-slate-200 bg-white shadow-lg p-1 max-h-80 overflow-y-auto dark:border-slate-700 dark:bg-slate-900">
                      {history.map((h, i) => {
                        const s = signalStyle(h.signal);
                        return (
                          <button
                            key={i}
                            onClick={() => {
                              viewHistory(h);
                              setHistoryOpen(false);
                            }}
                            className="w-full text-left px-3 py-2 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800 flex items-center gap-2 text-sm"
                          >
                            <span className="text-slate-400 text-xs tabular-nums">
                              {h.date} {h.time}
                            </span>
                            <span className="font-medium">{h.ticker}</span>
                            <span className={"text-xs px-1.5 rounded-full " + s.chip}>{h.signal}</span>
                          </button>
                        );
                      })}
                    </div>
                  </>
                )}
              </div>
            )}
          </div>

          {banner && (
            <div
              className={
                "rounded-xl px-4 py-3 text-sm " +
                (banner.kind === "error"
                  ? "bg-rose-50 text-rose-700 border border-rose-200 dark:bg-rose-950 dark:text-rose-300 dark:border-rose-900"
                  : "bg-blue-50 text-blue-700 border border-blue-200 dark:bg-blue-950 dark:text-blue-300 dark:border-blue-900")
              }
            >
              {banner.text}
            </div>
          )}

          {consProg && (
            <div className="flex items-center gap-3 text-sm font-medium">
              <span className="h-4 w-4 rounded-full border-2 border-brand border-t-transparent animate-spin" />
              🎯 {t.consRunning(consProg.done, consProg.n)}
            </div>
          )}
          {progress && !consProg && <Progress t={t} p={progress} />}

          {consensus && (
            <div className="space-y-4">
              {consensus.map((c) => (
                <Consensus key={c.ticker} t={t} c={c} />
              ))}
            </div>
          )}

          {results.length > 0 ? (
            <Results t={t} results={results} />
          ) : (
            !running && !(consensus && consensus.length) && <Ready t={t} />
          )}
        </div>
      </main>
    </div>
  );
}
