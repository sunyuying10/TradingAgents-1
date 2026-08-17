// Shared types mirroring the FastAPI backend payloads.

export interface AppConfig {
  provider: string;
  deep_model: string;
  quick_model: string;
  backend_url: string;
  max_debate_rounds: number;
  max_risk_discuss_rounds: number;
  us_stocks: string[];
  a_stocks: { code: string; name: string }[];
}

export interface PortfolioRow {
  id: number;
  ticker: string;
  cost: number | null;
  shares: number | null;
  budget: number | null;
  price: number | null;
  enabled?: boolean;   // checked = included in run/consensus; undefined treated as checked
}

export interface Order {
  type: "buy_limit" | "buy_breakout" | "buy_market" | "sell_now" | "sell_break" | "sell_all";
  price: number;
  shares: number | null;
  note: string;
}

export interface PlanNote {
  type: string;
  blended?: number;
  upside?: number;
  value?: number;
  shares?: number;
  pct?: number;
  invested?: number;
  avg?: number;
}

export interface Plan {
  ticker: string;
  signal: string;
  action: "bullish" | "bearish" | "neutral";
  price: number | null;
  live_price?: number | null;   // current price on a history load, for staleness check
  cost: number | null;
  shares: number | null;
  pnl: { abs: number; pct: number } | null;
  target: number | null;
  stop: number | null;
  market: "A" | "US";
  lot_size: number;
  orders: Order[];
  notes: PlanNote[];
}

export interface Reports {
  market_report: string;
  sentiment_report: string;
  news_report: string;
  fundamentals_report: string;
  investment_plan: string;
  trader_investment_plan: string;
  final_trade_decision: string;
  company_of_interest: string;
  bull_history: string;
  bear_history: string;
  risk_risky: string;
  risk_safe: string;
  risk_neutral: string;
}

export interface TickerResult {
  ticker: string;
  signal: string;
  reports: Reports;
  plan: Plan;
  cost: number | null;
  shares: number | null;
  error?: string;
}

// Consensus mode: N independent draws folded into a distribution.
export interface ConsensusBand {
  median: number;
  lo: number;
  hi: number;
  n: number;
}
export interface ConsensusResult {
  ticker: string;
  n: number;
  price: number | null;
  votes: Record<string, number>;
  modal_signal: string;
  agreement: number;
  target: ConsensusBand | null;
  stop: ConsensusBand | null;
  signals: string[];
  plan?: Plan | null;   // position-aware order ladder from modal signal + median levels
  reports?: Reports | null;   // one representative draw's full report chain (modal-matching)
}

// Snapshot returned by GET /api/runs/{id} (polling). `kind`/`consensus` are set
// only for consensus runs; `progress.tickers` carries per-ticker stages (normal
// run) or per-ticker {done,n} draw counts (consensus run).
export interface RunState {
  status: string;
  kind?: string;
  progress: {
    n: number;
    tickers?: Record<string, { stages?: string[]; status?: string; done?: number; n?: number }>;
    done?: number;
    ticker?: string;
  };
  results: TickerResult[];
  consensus?: ConsensusResult[] | null;
  autofix: { from: string; to: string }[] | null;
  invalid: Resolution[] | null;
  error: string | null;
  done: boolean;
}

// SSE event shapes (legacy; kept for reference).
export type SseEvent =
  | { event: "ticker_start"; ticker: string; i: number; n: number }
  | { event: "stage"; ticker: string; stage: string }
  | { event: "ticker_done"; ticker: string; signal: string; reports: Reports; plan: Plan; cost: number | null; shares: number | null }
  | { event: "ticker_error"; ticker: string; error: string }
  | { event: "invalid"; resolutions: Resolution[] }
  | { event: "autofix"; fixes: { from: string; to: string }[] }
  | { event: "fatal"; error: string }
  | { event: "done" };

export interface Resolution {
  input: string;
  ok: boolean;
  resolved: string | null;
  name: string;
  note: string;
}

export interface HistoryItem {
  ticker: string;
  date: string;
  time: string;
  signal: string;
  run: string;
}
