// Market detection + per-market conventions, mirroring the backend's _lot_size.
// A-shares (.SS Shanghai / .SZ Shenzhen, or a bare 6-digit code) trade in
// 100-share lots and are priced in CNY; US and others trade single shares in USD.

export type Market = "A" | "US";

export function detectMarket(ticker: string): Market {
  const s = (ticker || "").trim().toUpperCase();
  if (s.endsWith(".SS") || s.endsWith(".SZ")) return "A";
  if (/^\d{6}$/.test(s)) return "A"; // bare A-share code, suffixed on run
  return "US";
}

export const MARKET_META: Record<Market, { label: string; ccy: string; lot: number; badge: string }> = {
  A: { label: "A股", ccy: "¥", lot: 100, badge: "🇨🇳 A股" },
  US: { label: "US", ccy: "$", lot: 1, badge: "🇺🇸 US" },
};
