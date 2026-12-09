import type { Strategy, StrategyValidationResponse } from "@/lib/api";

export function normalizeDraftSlug(raw: string): string {
  return raw
    .trim()
    .toLowerCase()
    .replace(/\.py$/i, "")
    .replace(/[^a-z0-9_]+/g, "_")
    .replace(/^_+|_+$/g, "");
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
