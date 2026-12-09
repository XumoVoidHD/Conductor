import type { Strategy, StrategyValidationResponse } from "@/lib/api";

export function normalizeDraftSlug(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/\.py$/i, "")
    .replace(/[^a-z0-9_]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

export interface StrategyScaffold {
  name: string;
  slug: string;
  configClassName: string;
  strategyClassName: string;
  sourceCode: string;
}

export function buildStrategyScaffold(rawName: string): StrategyScaffold | null {
  const name = rawName.trim();
  const slug = normalizeDraftSlug(name);
  if (!name || !slug) return null;

  const words = slug
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1));

  let prefix = words.join("");
  if (prefix.length > "Strategy".length && prefix.endsWith("Strategy")) {
    prefix = prefix.slice(0, -"Strategy".length);
  } else if (prefix.length > "Config".length && prefix.endsWith("Config")) {
    prefix = prefix.slice(0, -"Config".length);
  }
  if (!prefix) prefix = "Custom";
  if (/^[0-9]/.test(prefix)) prefix = `S${prefix}`;

  const configClassName = `${prefix}Config`;
  const strategyClassName = `${prefix}Strategy`;
  const escapedName = JSON.stringify(name);

  const sourceCode = `from __future__ import annotations

from nautilus_trader.config import StrategyConfig
from nautilus_trader.trading.strategy import Strategy


class ${configClassName}(StrategyConfig, frozen=True):
    name: str = ${escapedName}


class ${strategyClassName}(Strategy):
    def __init__(self, config: ${configClassName}) -> None:
        super().__init__(config)

    def on_start(self) -> None:
        pass
`;

  return {
    name,
    slug,
    configClassName,
    strategyClassName,
    sourceCode,
  };
}

export function defaultBacktestRange(now = new Date()): {
  start: string;
  end: string;
} {
  const end = now.toISOString().slice(0, 10);
  const startDate = new Date(now.getTime() - 30 * 24 * 60 * 60 * 1000);
  return {
    start: startDate.toISOString().slice(0, 10),
    end,
  };
}

export function buildPreviewStrategy(
  slug: string,
  validation: StrategyValidationResponse | null | undefined,
): Strategy | null {
  if (!validation?.valid || !validation.config_schema) return null;
  const cleanSlug = normalizeDraftSlug(slug) || "draft_preview";
  return {
    id: cleanSlug,
    slug: cleanSlug,
    name: validation.name || validation.class_name || cleanSlug,
    description: validation.description || "",
    module: `strategies.${cleanSlug}`,
    default_config: validation.default_config ?? {},
    requires_market_data: validation.requires_market_data,
    config_schema: validation.config_schema,
  };
}

const TIMEFRAME_BAR_SPECS: Record<string, string> = {
  "1m": "1-MINUTE",
  "5m": "5-MINUTE",
  "15m": "15-MINUTE",
  "30m": "30-MINUTE",
  "1h": "1-HOUR",
  "4h": "4-HOUR",
  "1d": "1-DAY",
};

export function normalizeBacktestInstrumentId(symbol: string): string {
  const cleaned = symbol.trim().toUpperCase();
  if (!cleaned) return "BTCUSDT-LINEAR.BYBIT";
  if (cleaned.includes(".")) return cleaned;
  if (cleaned.endsWith("-LINEAR")) return `${cleaned}.BYBIT`;
  return `${cleaned}-LINEAR.BYBIT`;
}

export function buildBacktestBarType(
  symbol: string,
  timeframe: string,
): string {
  const instrumentId = normalizeBacktestInstrumentId(symbol);
  const spec = TIMEFRAME_BAR_SPECS[timeframe.trim().toLowerCase()] ?? "1-HOUR";
  return `${instrumentId}-${spec}-LAST-EXTERNAL`;
}

export function withBacktestMarketDefaults(
  strategy: Strategy,
  config: Record<string, unknown>,
  symbol: string,
  timeframe: string,
): Record<string, unknown> {
  const properties = strategy.config_schema?.properties;
  if (!properties) return config;

  const baseDefaults = strategy.default_config ?? {};
  const next: Record<string, unknown> = { ...config };
  let changed = false;

  for (const [key, field] of Object.entries(properties)) {
    const existing = next[key] ?? baseDefaults[key] ?? field.default;
    const isEmpty =
      existing === undefined ||
      existing === null ||
      (typeof existing === "string" && existing.trim() === "");
    if (!isEmpty) continue;

    if (field.format === "instrument-id" || key === "instrument_id") {
      next[key] = normalizeBacktestInstrumentId(symbol);
      changed = true;
    } else if (field.format === "bar-type" || key === "bar_type") {
      next[key] = buildBacktestBarType(symbol, timeframe);
      changed = true;
    }
  }

  return changed ? next : config;
}
