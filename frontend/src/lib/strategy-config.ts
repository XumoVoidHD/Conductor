import type { Strategy } from "./api";

export function requiresTradeSize(strategy: Strategy): boolean {
  if (
    strategy.id === "ping_bars" &&
    strategy.module === "strategies.ping_bars"
  ) {
    return false;
  }
  // Preserve the existing fallback for custom trading configs: discovery omits
  // required fields with no defaults, including trade_size.
  return (
    !!strategy.requires_market_data ||
    ["hello_bars", "ema_cross", "rsi_cross"].includes(strategy.id) ||
    Object.hasOwn(strategy.default_config ?? {}, "trade_size")
  );
}
