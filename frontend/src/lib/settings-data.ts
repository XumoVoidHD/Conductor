import {
  api,
  type Strategy,
  type BrokerProfile,
  type BrokerProfileListResponse,
  type StrategyPreset,
} from "./api";
const LIST_PAGE_SIZE = 200;
const MAX_LIST_PAGES = 50;
export async function fetchAllStrategies(): Promise<{
  strategies: Strategy[];
}> {
  const all: Strategy[] = [];
  let offset = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<{ strategies: Strategy[]; has_more?: boolean }>(
      `/api/v1/strategies?limit=${LIST_PAGE_SIZE}&offset=${offset}`,
    );
    const items = page.strategies ?? [];
    all.push(...items);
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return { strategies: all };
}

export async function fetchAllBrokers(): Promise<{
  profiles: BrokerProfile[];
  total: number;
}> {
  const all: BrokerProfile[] = [];
  let offset = 0;
  let total = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<BrokerProfileListResponse>(
      `/api/v1/brokers?limit=${LIST_PAGE_SIZE}&offset=${offset}`,
    );
    const items = page.profiles ?? [];
    all.push(...items);
    total = page.total ?? all.length;
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return { profiles: all, total };
}

export async function fetchAllPresets(): Promise<StrategyPreset[]> {
  const items: StrategyPreset[] = [];
  for (let offset = 0; ; offset += 200) {
    const page = await api<{ items: StrategyPreset[]; has_more: boolean }>(
      `/api/v1/strategy-presets?limit=200&offset=${offset}`,
    );
    items.push(...page.items);
    if (!page.has_more) return items;
  }
}
