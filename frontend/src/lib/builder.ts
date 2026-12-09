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
