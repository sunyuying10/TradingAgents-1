import type { AppConfig, HistoryItem, Resolution, RunState, TickerResult } from "./types";

export async function getConfig(): Promise<AppConfig> {
  const r = await fetch("/api/config");
  if (!r.ok) throw new Error("config failed");
  return r.json();
}

export async function validateTickers(tickers: string[]): Promise<Resolution[]> {
  const r = await fetch("/api/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ tickers }),
  });
  const j = await r.json();
  return j.resolutions;
}

export async function fetchPrice(ticker: string): Promise<number | null> {
  const r = await fetch(`/api/price?ticker=${encodeURIComponent(ticker)}`);
  const j = await r.json();
  return j.price;
}

/** Start a background analysis job; returns its run id. */
export async function startAnalyze(body: unknown): Promise<string> {
  const r = await fetch("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  return j.run_id;
}

/** Start a consensus run: N independent draws for the first ticker in `body`. */
export async function startConsensus(body: unknown, n: number): Promise<string> {
  const r = await fetch(`/api/consensus?n=${n}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  return j.run_id;
}

/** Poll a run's current progress + results-so-far. */
export async function getRun(rid: string): Promise<RunState> {
  const r = await fetch(`/api/runs/${rid}`);
  if (!r.ok) throw new Error("run not found");
  return r.json();
}

/** Ask the backend to cancel a run (stops at the next stage boundary). */
export async function cancelRun(rid: string): Promise<void> {
  await fetch(`/api/runs/${rid}/cancel`, { method: "POST" });
}

/** Load the latest saved reports for the given holdings/date (no re-run). */
export async function loadLatestResults(body: unknown): Promise<TickerResult[]> {
  const r = await fetch("/api/results/latest", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  return j.results;
}

/** Most recent saved analyses (any ticker), with dates. */
export async function getHistory(limit = 3): Promise<HistoryItem[]> {
  const r = await fetch(`/api/history?limit=${limit}`);
  const j = await r.json();
  return j.history;
}

/** Load one SPECIFIC saved run by its directory name (distinguishes same-day runs). */
export async function loadRunResult(body: unknown): Promise<TickerResult> {
  const r = await fetch("/api/results/by-run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const j = await r.json();
  return j.result;
}
