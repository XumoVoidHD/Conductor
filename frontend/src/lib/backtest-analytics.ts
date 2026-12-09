/**
 * Pure backtest analytics & formatting utilities.
 *
 * Uses type-only imports (`import type`) so it can be transpiled standalone in
 * `node --test` without path-alias loaders or DOM dependencies.
 */

import type {
  BacktestEquityPoint,
  BacktestFill,
  BacktestTrade,
} from "@/lib/api";
import type {
  ParsedQuantStatsSheet,
  QuantStatsEoyRow,
  QuantStatsMetricRow,
} from "@/lib/quantstats-parser";

export const MONTH_LABELS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

const SHORT_MONTHS = MONTH_LABELS;

export function finiteNum(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return Object.is(value, -0) || Math.abs(value) < 1e-12 ? 0 : value;
  }
  return null;
}

export function formatShortDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 10);
}

export function formatUtcTimestamp(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19);
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const mins = Math.floor(seconds / 60);
  if (mins < 60) return `${mins}m`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hours < 24) return remMins > 0 ? `${hours}h ${remMins}m` : `${hours}h`;
  const days = Math.floor(hours / 24);
  const remHours = hours % 24;
  return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
}

export function formatNumber(
  value: number | null | undefined,
  maxDecimals = 4,
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const clean = Math.abs(value) < 1e-12 ? 0 : value;
  return clean.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDecimals,
  });
}

export function formatSignedCurrency(
  value: number | null | undefined,
  currency: string,
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const clean = Math.abs(value) < 1e-9 ? 0 : value;
  const sign = clean > 0 ? "+" : clean < 0 ? "-" : "";
  const formatted = Math.abs(clean).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  return `${sign}${formatted} ${currency}`.trim();
}

export function formatSignedPercent(
  value: number | null | undefined,
  decimals = 2,
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const clean = Math.abs(value) < 1e-9 ? 0 : value;
  const sign = clean > 0 ? "+" : "";
  return `${sign}${clean.toFixed(decimals)}%`;
}

export function formatCompactNumber(
  value: number | null | undefined,
  decimals = 2,
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const clean = Math.abs(value) < 1e-12 ? 0 : value;
  const abs = Math.abs(clean);
  if (abs >= 1_000_000) return `${(clean / 1_000_000).toFixed(decimals)}M`;
  if (abs >= 10_000) return `${(clean / 1_000).toFixed(1)}K`;
  return clean.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: decimals,
  });
}

function formatAdaptiveUtcLabel(tsMs: number, spanMs: number): string {
  const d = new Date(tsMs);
  if (Number.isNaN(d.getTime())) return "—";
  const yyyy = d.getUTCFullYear();
  const mon = SHORT_MONTHS[d.getUTCMonth()];
  const day = d.getUTCDate();
  if (spanMs > 365 * 86_400_000) {
    return d.toISOString().slice(0, 10);
  }
  if (spanMs <= 14 * 86_400_000) {
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    return `${mon} ${day} ${hh}:${mm}`;
  }
  return `${mon} ${day}${spanMs > 180 * 86_400_000 ? ` '${String(yyyy).slice(-2)}` : ""}`;
}

export interface EquityChartPoint {
  index: number;
  sourceIndex: number;
  timestamp: string | null;
  tsMs: number;
  dateStr: string;
  label: string;
  fullTimestamp: string;
  equity: number;
  balance: number;
  unrealizedPnl: number;
  returnPct: number;
  drawdownPct: number;
  growthFactor: number;
}

export function canUseLogScale(points: EquityChartPoint[]): boolean {
  return (
    points.length >= 2 &&
    points.every(
      (p) =>
        Number.isFinite(p.equity) &&
        p.equity > 0 &&
        Number.isFinite(p.growthFactor) &&
        p.growthFactor > 0,
    )
  );
}

/**
 * Min-max envelope downsampling that preserves first, last, global peak equity,
 * global trough equity, deepest drawdown point, and per-bucket extrema.
 */
export function downsampleEquityCurve(
  points: BacktestEquityPoint[],
  maxPoints = 450,
): EquityChartPoint[] {
  const n = points.length;
  if (n === 0) return [];

  const cap = Math.max(8, Math.floor(maxPoints));
  const parsedTs = points.map((p) => {
    const ms = p.timestamp ? Date.parse(p.timestamp) : Number.NaN;
    return Number.isFinite(ms) ? ms : Number.NaN;
  });

  const validTs = parsedTs.filter((ms) => Number.isFinite(ms));
  const spanMs =
    validTs.length >= 2 ? validTs[validTs.length - 1] - validTs[0] : 0;

  let initialEquity = finiteNum(points[0]?.equity) ?? 0;
  if (initialEquity <= 0) {
    const firstPositive = points.find(
      (p) => typeof p.equity === "number" && p.equity > 0,
    );
    initialEquity = firstPositive?.equity ?? 0;
  }

  let selectedIndices: number[];
  if (n <= cap) {
    selectedIndices = Array.from({ length: n }, (_, i) => i);
  } else {
    let peakIdx = 0;
    let troughIdx = 0;
    let deepestDdIdx = 0;
    for (let i = 1; i < n; i++) {
      if (points[i].equity > points[peakIdx].equity) peakIdx = i;
      if (points[i].equity < points[troughIdx].equity) troughIdx = i;
      if (points[i].drawdown_pct < points[deepestDdIdx].drawdown_pct) {
        deepestDdIdx = i;
      }
    }

    const keep = new Set<number>([0, n - 1, peakIdx, troughIdx, deepestDdIdx]);
    const middleStart = 1;
    const middleEnd = n - 1;
    const availableSlots = Math.max(0, cap - keep.size);
    const bucketCount = Math.max(1, Math.floor(availableSlots / 2));
    const middleLen = Math.max(1, middleEnd - middleStart);

    for (let b = 0; b < bucketCount && keep.size < cap; b++) {
      const start = middleStart + Math.floor((b * middleLen) / bucketCount);
      const end = middleStart + Math.floor(((b + 1) * middleLen) / bucketCount);
      if (start >= end) continue;
      let minIdx = start;
      let maxIdx = start;
      for (let i = start + 1; i < end; i++) {
        if (points[i].equity < points[minIdx].equity) minIdx = i;
        if (points[i].equity > points[maxIdx].equity) maxIdx = i;
      }
      if (keep.size < cap) keep.add(minIdx);
      if (keep.size < cap) keep.add(maxIdx);
    }

    selectedIndices = Array.from(keep).sort((a, b) => a - b);
  }

  return selectedIndices.map((srcIdx, chartIdx) => {
    const raw = points[srcIdx];
    const tsMs = parsedTs[srcIdx];
    const equity = Number.isFinite(raw.equity) ? raw.equity : 0;
    const balance = Number.isFinite(raw.balance) ? raw.balance : equity;
    const unrealizedPnl = Number.isFinite(raw.unrealized_pnl)
      ? raw.unrealized_pnl
      : equity - balance;
    const returnPct = Number.isFinite(raw.return_pct)
      ? raw.return_pct
      : initialEquity > 0
        ? ((equity - initialEquity) / initialEquity) * 100
        : 0;
    const drawdownPct = Math.min(
      0,
      Number.isFinite(raw.drawdown_pct) ? raw.drawdown_pct : 0,
    );
    const growthFactor =
      initialEquity > 0 && equity > 0 ? equity / initialEquity : 1;

    return {
      index: chartIdx,
      sourceIndex: srcIdx,
      timestamp: raw.timestamp,
      tsMs: Number.isFinite(tsMs) ? tsMs : srcIdx,
      dateStr: formatShortDate(raw.timestamp),
      label: Number.isFinite(tsMs)
        ? formatAdaptiveUtcLabel(tsMs, spanMs)
        : `Bar ${srcIdx + 1}`,
      fullTimestamp: formatUtcTimestamp(raw.timestamp),
      equity,
      balance,
      unrealizedPnl,
      returnPct,
      drawdownPct,
      growthFactor,
    };
  });
}

export interface PeriodReturnPoint {
  index: number;
  label: string;
  fullDate: string;
  returnPct: number;
  endEquity: number;
}

export interface PeriodReturnsResult {
  points: PeriodReturnPoint[];
  granularity: "daily" | "period";
  mean: number | null;
  best: PeriodReturnPoint | null;
  worst: PeriodReturnPoint | null;
  positiveCount: number;
  negativeCount: number;
  zeroCount: number;
}

interface EquityDayEntry {
  day: string;
  equity: number;
  timestamp: string | null;
}

function extractDailyClosingEquities(
  points: BacktestEquityPoint[],
): EquityDayEntry[] {
  const byDay = new Map<string, EquityDayEntry>();
  for (const pt of points) {
    if (!pt.timestamp || !Number.isFinite(pt.equity)) continue;
    const d = new Date(pt.timestamp);
    if (Number.isNaN(d.getTime())) continue;
    const day = d.toISOString().slice(0, 10);
    byDay.set(day, { day, equity: pt.equity, timestamp: pt.timestamp });
  }
  return Array.from(byDay.values()).sort((a, b) => a.day.localeCompare(b.day));
}

export function computePeriodReturns(
  points: BacktestEquityPoint[],
): PeriodReturnsResult {
  if (points.length < 2) {
    return {
      points: [],
      granularity: "daily",
      mean: null,
      best: null,
      worst: null,
      positiveCount: 0,
      negativeCount: 0,
      zeroCount: 0,
    };
  }

  const dailyEntries = extractDailyClosingEquities(points);
  const items: PeriodReturnPoint[] = [];
  let granularity: "daily" | "period" = "daily";

  if (dailyEntries.length >= 4) {
    // >= 4 distinct days gives >= 3 daily return intervals.
    for (let i = 1; i < dailyEntries.length; i++) {
      const prev = dailyEntries[i - 1];
      const curr = dailyEntries[i];
      if (prev.equity <= 0) continue;
      const retPct = ((curr.equity - prev.equity) / prev.equity) * 100;
      const d = new Date(`${curr.day}T00:00:00Z`);
      const label = `${SHORT_MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`;
      items.push({
        index: items.length,
        label,
        fullDate: curr.day,
        returnPct: Math.abs(retPct) < 1e-9 ? 0 : retPct,
        endEquity: curr.equity,
      });
    }
  } else {
    granularity = "period";
    const maxBars = 120;
    const rawPeriods: Array<{
      label: string;
      fullDate: string;
      returnPct: number;
      endEquity: number;
    }> = [];

    const n = points.length;
    if (n - 1 <= maxBars) {
      for (let i = 1; i < n; i++) {
        const prev = points[i - 1];
        const curr = points[i];
        if (!Number.isFinite(prev.equity) || prev.equity <= 0) continue;
        if (!Number.isFinite(curr.equity)) continue;
        const retPct = ((curr.equity - prev.equity) / prev.equity) * 100;
        const tsMs = curr.timestamp ? Date.parse(curr.timestamp) : Number.NaN;
        const label = Number.isFinite(tsMs)
          ? formatAdaptiveUtcLabel(tsMs, 86_400_000)
          : `Bar ${i}`;
        rawPeriods.push({
          label,
          fullDate: formatUtcTimestamp(curr.timestamp),
          returnPct: Math.abs(retPct) < 1e-9 ? 0 : retPct,
          endEquity: curr.equity,
        });
      }
    } else {
      const step = (n - 1) / maxBars;
      let prevIdx = 0;
      for (let b = 1; b <= maxBars; b++) {
        const endIdx = Math.min(n - 1, Math.round(b * step));
        if (endIdx <= prevIdx) continue;
        const prev = points[prevIdx];
        const curr = points[endIdx];
        prevIdx = endIdx;
        if (!Number.isFinite(prev.equity) || prev.equity <= 0) continue;
        if (!Number.isFinite(curr.equity)) continue;
        const retPct = ((curr.equity - prev.equity) / prev.equity) * 100;
        const tsMs = curr.timestamp ? Date.parse(curr.timestamp) : Number.NaN;
        const label = Number.isFinite(tsMs)
          ? formatAdaptiveUtcLabel(tsMs, 86_400_000)
          : `Bar ${endIdx}`;
        rawPeriods.push({
          label,
          fullDate: formatUtcTimestamp(curr.timestamp),
          returnPct: Math.abs(retPct) < 1e-9 ? 0 : retPct,
          endEquity: curr.equity,
        });
      }
    }

    for (const p of rawPeriods) {
      items.push({ ...p, index: items.length });
    }
  }

  if (items.length === 0) {
    return {
      points: [],
      granularity,
      mean: null,
      best: null,
      worst: null,
      positiveCount: 0,
      negativeCount: 0,
      zeroCount: 0,
    };
  }

  let sum = 0;
  let best = items[0];
  let worst = items[0];
  let positiveCount = 0;
  let negativeCount = 0;
  let zeroCount = 0;

  for (const item of items) {
    sum += item.returnPct;
    if (item.returnPct > best.returnPct) best = item;
    if (item.returnPct < worst.returnPct) worst = item;
    if (item.returnPct > 1e-9) positiveCount += 1;
    else if (item.returnPct < -1e-9) negativeCount += 1;
    else zeroCount += 1;
  }

  return {
    points: items,
    granularity,
    mean: sum / items.length,
    best,
    worst,
    positiveCount,
    negativeCount,
    zeroCount,
  };
}

export interface ReturnHistogramBin {
  index: number;
  rangeLabel: string;
  binCenter: number;
  binStart: number;
  binEnd: number;
  count: number;
  frequencyPct: number;
  isPositive: boolean;
}

export interface ReturnDistributionResult {
  bins: ReturnHistogramBin[];
  mean: number | null;
  median: number | null;
  stdDev: number | null;
  var95: number | null;
  cvar95: number | null;
}

export function computeReturnDistribution(
  returns: PeriodReturnPoint[],
  binCount = 20,
): ReturnDistributionResult {
  const vals = returns
    .map((r) => r.returnPct)
    .filter((v) => Number.isFinite(v));

  if (vals.length === 0) {
    return {
      bins: [],
      mean: null,
      median: null,
      stdDev: null,
      var95: null,
      cvar95: null,
    };
  }

  const n = vals.length;
  const sorted = [...vals].sort((a, b) => a - b);
  const mean = vals.reduce((acc, v) => acc + v, 0) / n;
  const median =
    n % 2 === 1
      ? sorted[(n - 1) / 2]
      : (sorted[n / 2 - 1] + sorted[n / 2]) / 2;

  const variance =
    n > 1 ? vals.reduce((acc, v) => acc + (v - mean) ** 2, 0) / (n - 1) : 0;
  const stdDev = Math.sqrt(variance);

  const varIdx = Math.max(0, Math.min(n - 1, Math.floor(0.05 * (n - 1))));
  const var95 = sorted[varIdx];
  const tail = sorted.filter((v) => v <= var95);
  const cvar95 =
    tail.length > 0 ? tail.reduce((acc, v) => acc + v, 0) / tail.length : var95;

  const min = sorted[0];
  const max = sorted[n - 1];
  if (max - min < 1e-9) {
    return {
      bins: [],
      mean,
      median,
      stdDev: 0,
      var95,
      cvar95,
    };
  }

  const effectiveBins = Math.max(2, Math.floor(binCount));
  const width = (max - min) / effectiveBins;
  const counts = new Array<number>(effectiveBins).fill(0);

  for (const v of vals) {
    const rawBin = Math.floor((v - min) / width);
    const binIdx = Math.max(0, Math.min(effectiveBins - 1, rawBin));
    counts[binIdx] += 1;
  }

  const decimals = max - min < 1 ? 3 : max - min < 5 ? 2 : 1;
  const bins: ReturnHistogramBin[] = counts.map((count, idx) => {
    const binStart = min + idx * width;
    const binEnd = binStart + width;
    const binCenter = (binStart + binEnd) / 2;
    return {
      index: idx,
      rangeLabel: `${binCenter >= 0 ? "+" : ""}${binCenter.toFixed(decimals)}%`,
      binCenter,
      binStart,
      binEnd,
      count,
      frequencyPct: (count / n) * 100,
      isPositive: binCenter >= 0,
    };
  });

  return {
    bins,
    mean,
    median,
    stdDev,
    var95,
    cvar95,
  };
}

export interface RollingMetricPoint {
  index: number;
  label: string;
  fullDate: string;
  sharpe: number | null;
  sortino: number | null;
  volatilityPct: number | null;
}

export interface RollingMetricsResult {
  points: RollingMetricPoint[];
  window: number;
  availableWindows: number[];
  granularity: "daily" | "period";
  unitLabel: "days" | "bars";
  avgSharpe: number | null;
  avgSortino: number | null;
  avgVolatilityPct: number | null;
}

export function computeRollingMetrics(
  points: BacktestEquityPoint[],
  periodsPerYear?: number | null,
  preferredWindow?: number,
): RollingMetricsResult {
  const daily = extractDailyClosingEquities(points);
  const decimalReturns: Array<{
    ret: number;
    label: string;
    fullDate: string;
  }> = [];

  let granularity: "daily" | "period" = "daily";
  let unitLabel: "days" | "bars" = "days";
  let annualization = 365;

  if (daily.length >= 11) {
    for (let i = 1; i < daily.length; i++) {
      if (daily[i - 1].equity <= 0) continue;
      const d = new Date(`${daily[i].day}T00:00:00Z`);
      decimalReturns.push({
        ret: (daily[i].equity - daily[i - 1].equity) / daily[i - 1].equity,
        label: `${SHORT_MONTHS[d.getUTCMonth()]} ${d.getUTCDate()}`,
        fullDate: daily[i].day,
      });
    }
  } else {
    granularity = "period";
    unitLabel = "bars";
    annualization =
      periodsPerYear && Number.isFinite(periodsPerYear) && periodsPerYear > 0
        ? periodsPerYear
        : 8760;
    const validTs = points
      .map((p) => (p.timestamp ? Date.parse(p.timestamp) : Number.NaN))
      .filter((ms) => Number.isFinite(ms));
    const spanMs =
      validTs.length >= 2 ? validTs[validTs.length - 1] - validTs[0] : 86_400_000;

    for (let i = 1; i < points.length; i++) {
      const prev = points[i - 1];
      const curr = points[i];
      if (!Number.isFinite(prev.equity) || prev.equity <= 0) continue;
      if (!Number.isFinite(curr.equity)) continue;
      const tsMs = curr.timestamp ? Date.parse(curr.timestamp) : Number.NaN;
      decimalReturns.push({
        ret: (curr.equity - prev.equity) / prev.equity,
        label: Number.isFinite(tsMs)
          ? formatAdaptiveUtcLabel(tsMs, spanMs)
          : `Bar ${i}`,
        fullDate: formatUtcTimestamp(curr.timestamp),
      });
    }
  }

  const n = decimalReturns.length;
  if (n < 6) {
    return {
      points: [],
      window: 0,
      availableWindows: [],
      granularity,
      unitLabel,
      avgSharpe: null,
      avgSortino: null,
      avgVolatilityPct: null,
    };
  }

  const defaultWindow = Math.min(30, Math.max(5, Math.floor(n / 4)));
  const presetCandidates = [7, 14, 20, 30, 60, 90];
  const availableSet = new Set(
    presetCandidates.filter((w) => w >= 5 && w <= Math.floor(n / 2)),
  );
  if (availableSet.size === 0) {
    availableSet.add(defaultWindow);
  }
  const availableWindows = Array.from(availableSet).sort((a, b) => a - b);

  let window = defaultWindow;
  if (
    preferredWindow != null &&
    Number.isFinite(preferredWindow) &&
    preferredWindow >= 3 &&
    preferredWindow < n
  ) {
    window = availableSet.has(preferredWindow)
      ? preferredWindow
      : Math.min(Math.floor(preferredWindow), n - 1);
  } else if (!availableSet.has(window)) {
    window = availableWindows[availableWindows.length - 1];
  }

  const sqrtAnn = Math.sqrt(annualization);
  const rawRolling: RollingMetricPoint[] = [];

  for (let i = window - 1; i < n; i++) {
    let sum = 0;
    for (let j = i - window + 1; j <= i; j++) {
      sum += decimalReturns[j].ret;
    }
    const mean = sum / window;

    let sqDiff = 0;
    let downsideSq = 0;
    for (let j = i - window + 1; j <= i; j++) {
      const r = decimalReturns[j].ret;
      sqDiff += (r - mean) ** 2;
      if (r < 0) downsideSq += r * r;
    }

    const std = Math.sqrt(sqDiff / Math.max(1, window - 1));
    const downsideDev = Math.sqrt(downsideSq / window);

    const volatilityPct = std * sqrtAnn * 100;
    const sharpe = std > 1e-12 ? (mean / std) * sqrtAnn : null;
    const sortino =
      downsideDev > 1e-12 ? (mean / downsideDev) * sqrtAnn : null;

    rawRolling.push({
      index: rawRolling.length,
      label: decimalReturns[i].label,
      fullDate: decimalReturns[i].fullDate,
      sharpe: sharpe !== null && Number.isFinite(sharpe) ? sharpe : null,
      sortino: sortino !== null && Number.isFinite(sortino) ? sortino : null,
      volatilityPct: Number.isFinite(volatilityPct) ? volatilityPct : null,
    });
  }

  let finalPoints = rawRolling;
  if (rawRolling.length > 350) {
    const step = (rawRolling.length - 1) / 349;
    const sampled: RollingMetricPoint[] = [];
    for (let k = 0; k < 350; k++) {
      const idx = Math.min(rawRolling.length - 1, Math.round(k * step));
      sampled.push({ ...rawRolling[idx], index: sampled.length });
    }
    finalPoints = sampled;
  }

  const sharpeVals = rawRolling
    .map((p) => p.sharpe)
    .filter((v): v is number => v !== null);
  const sortinoVals = rawRolling
    .map((p) => p.sortino)
    .filter((v): v is number => v !== null);
  const volVals = rawRolling
    .map((p) => p.volatilityPct)
    .filter((v): v is number => v !== null);

  return {
    points: finalPoints,
    window,
    availableWindows,
    granularity,
    unitLabel,
    avgSharpe:
      sharpeVals.length > 0
        ? sharpeVals.reduce((a, b) => a + b, 0) / sharpeVals.length
        : null,
    avgSortino:
      sortinoVals.length > 0
        ? sortinoVals.reduce((a, b) => a + b, 0) / sortinoVals.length
        : null,
    avgVolatilityPct:
      volVals.length > 0
        ? volVals.reduce((a, b) => a + b, 0) / volVals.length
        : null,
  };
}

export interface MonthlyHeatmapYear {
  year: number;
  months: Array<number | null>;
  ytdPct: number | null;
}

export interface MonthlyHeatmapResult {
  years: MonthlyHeatmapYear[];
  maxAbsReturn: number;
}

export function computeMonthlyHeatmap(
  points: BacktestEquityPoint[],
): MonthlyHeatmapResult {
  if (points.length < 2) {
    return { years: [], maxAbsReturn: 0 };
  }

  const monthBounds = new Map<
    string,
    { year: number; month: number; startEquity: number; endEquity: number }
  >();

  for (let i = 1; i < points.length; i++) {
    const prev = points[i - 1];
    const curr = points[i];
    if (!curr.timestamp || !Number.isFinite(prev.equity) || prev.equity <= 0) {
      continue;
    }
    if (!Number.isFinite(curr.equity)) continue;
    const d = new Date(curr.timestamp);
    if (Number.isNaN(d.getTime())) continue;

    const year = d.getUTCFullYear();
    const month = d.getUTCMonth();
    const key = `${year}-${month}`;
    const existing = monthBounds.get(key);
    if (!existing) {
      monthBounds.set(key, {
        year,
        month,
        startEquity: prev.equity,
        endEquity: curr.equity,
      });
    } else {
      existing.endEquity = curr.equity;
    }
  }

  const byYear = new Map<number, Array<number | null>>();
  let maxAbsReturn = 0;

  for (const bound of monthBounds.values()) {
    const retPct =
      ((bound.endEquity - bound.startEquity) / bound.startEquity) * 100;
    const cleanRet = Math.abs(retPct) < 1e-9 ? 0 : retPct;
    let row = byYear.get(bound.year);
    if (!row) {
      row = new Array<number | null>(12).fill(null);
      byYear.set(bound.year, row);
    }
    row[bound.month] = cleanRet;
    if (Math.abs(cleanRet) > maxAbsReturn) {
      maxAbsReturn = Math.abs(cleanRet);
    }
  }

  const years: MonthlyHeatmapYear[] = Array.from(byYear.entries())
    .sort(([a], [b]) => a - b)
    .map(([year, months]) => {
      let compound = 1;
      let hasAny = false;
      for (const m of months) {
        if (m !== null) {
          compound *= 1 + m / 100;
          hasAny = true;
        }
      }
      const ytdPct = hasAny ? (compound - 1) * 100 : null;
      return {
        year,
        months,
        ytdPct: ytdPct !== null && Math.abs(ytdPct) < 1e-9 ? 0 : ytdPct,
      };
    });

  return { years, maxAbsReturn };
}

export function computeEoyReturns(
  parsedSheet: ParsedQuantStatsSheet | null,
  points: BacktestEquityPoint[],
): QuantStatsEoyRow[] {
  if (parsedSheet && parsedSheet.eoyReturns.length > 0) {
    return parsedSheet.eoyReturns;
  }

  const heatmap = computeMonthlyHeatmap(points);
  let cumulativeFactor = 1;
  return heatmap.years.map((y) => {
    if (y.ytdPct !== null) {
      cumulativeFactor *= 1 + y.ytdPct / 100;
    }
    const cumulativePct = (cumulativeFactor - 1) * 100;
    return {
      year: String(y.year),
      returnPct: y.ytdPct,
      cumulativePct: Math.abs(cumulativePct) < 1e-9 ? 0 : cumulativePct,
    };
  });
}

export interface DrawdownEpisode {
  started: string;
  recovered: string;
  drawdownPct: number;
  days: number;
  isOngoing: boolean;
}

export function computeWorstDrawdowns(
  parsedSheet: ParsedQuantStatsSheet | null,
  points: BacktestEquityPoint[],
): DrawdownEpisode[] {
  if (parsedSheet && parsedSheet.worstDrawdowns.length > 0) {
    return parsedSheet.worstDrawdowns
      .filter((row) => row.drawdownPct !== null)
      .map((row) => ({
        started: row.started,
        recovered: row.recovered || "Ongoing",
        drawdownPct: row.drawdownPct ?? 0,
        days: row.days ?? 1,
        isOngoing:
          !row.recovered || row.recovered.toLowerCase() === "ongoing",
      }));
  }

  if (points.length < 2) return [];

  const episodes: DrawdownEpisode[] = [];
  let peakEquity = points[0].equity;
  let peakDate = formatShortDate(points[0].timestamp);
  let peakMs = points[0].timestamp ? Date.parse(points[0].timestamp) : 0;
  let inDrawdown = false;
  let epStarted = peakDate;
  let epStartMs = peakMs;
  let epDeepestPct = 0;

  for (let i = 1; i < points.length; i++) {
    const pt = points[i];
    if (!Number.isFinite(pt.equity)) continue;
    const ptDate = formatShortDate(pt.timestamp);
    const ptMs = pt.timestamp ? Date.parse(pt.timestamp) : epStartMs;

    if (pt.equity >= peakEquity) {
      if (inDrawdown && epDeepestPct < -1e-6) {
        const days =
          Number.isFinite(ptMs) && Number.isFinite(epStartMs)
            ? Math.max(1, Math.round((ptMs - epStartMs) / 86_400_000))
            : 1;
        episodes.push({
          started: epStarted,
          recovered: ptDate,
          drawdownPct: epDeepestPct,
          days,
          isOngoing: false,
        });
      }
      peakEquity = pt.equity;
      peakDate = ptDate;
      peakMs = ptMs;
      inDrawdown = false;
      epDeepestPct = 0;
    } else if (peakEquity > 0) {
      const ddPct = ((pt.equity - peakEquity) / peakEquity) * 100;
      if (!inDrawdown) {
        inDrawdown = true;
        epStarted = peakDate;
        epStartMs = peakMs;
        epDeepestPct = ddPct;
      } else if (ddPct < epDeepestPct) {
        epDeepestPct = ddPct;
      }
    }
  }

  if (inDrawdown && epDeepestPct < -1e-6) {
    const last = points[points.length - 1];
    const lastMs = last.timestamp ? Date.parse(last.timestamp) : epStartMs;
    const days =
      Number.isFinite(lastMs) && Number.isFinite(epStartMs)
        ? Math.max(1, Math.round((lastMs - epStartMs) / 86_400_000))
        : 1;
    episodes.push({
      started: epStarted,
      recovered: "Ongoing",
      drawdownPct: epDeepestPct,
      days,
      isOngoing: true,
    });
  }

  return episodes
    .sort((a, b) => a.drawdownPct - b.drawdownPct)
    .slice(0, 10);
}

export interface SideBreakdown {
  count: number;
  closedCount: number;
  winners: number;
  losers: number;
  winRatePct: number | null;
  netPnl: number;
}

export interface TradeSeriesPoint {
  tradeNum: number;
  label: string;
  closedAt: string;
  side: string;
  pnl: number;
  returnPct: number | null;
  cumulativePnl: number;
}

export interface TradeAnalytics {
  totalTrades: number;
  closedTrades: number;
  openTrades: number;
  winners: number;
  losers: number;
  breakeven: number;
  winRatePct: number | null;
  netRealizedPnl: number;
  grossProfit: number;
  grossLoss: number;
  profitFactor: number | null;
  totalCommissions: number;
  avgWin: number | null;
  avgLoss: number | null;
  avgTradePnl: number | null;
  payoffRatio: number | null;
  expectancy: number | null;
  bestTradePnl: number | null;
  worstTradePnl: number | null;
  maxWinStreak: number;
  maxLossStreak: number;
  avgDurationSeconds: number | null;
  longStats: SideBreakdown;
  shortStats: SideBreakdown;
  tradeSeries: TradeSeriesPoint[];
}

function summarizeSide(sideTrades: BacktestTrade[]): SideBreakdown {
  const closed = sideTrades.filter(
    (t) => String(t.status || "").toUpperCase() === "CLOSED",
  );
  const winners = closed.filter((t) => (t.realized_pnl ?? 0) > 0).length;
  const losers = closed.filter((t) => (t.realized_pnl ?? 0) < 0).length;
  const netPnl = closed.reduce((acc, t) => acc + (t.realized_pnl ?? 0), 0);
  return {
    count: sideTrades.length,
    closedCount: closed.length,
    winners,
    losers,
    winRatePct: closed.length > 0 ? (winners / closed.length) * 100 : null,
    netPnl,
  };
}

export function computeTradeAnalytics(
  trades: BacktestTrade[],
  fills: BacktestFill[],
  reportMetrics: Record<string, unknown>,
): TradeAnalytics {
  const closed = trades
    .filter((t) => String(t.status || "").toUpperCase() === "CLOSED")
    .sort((a, b) =>
      String(a.closed_at || a.opened_at || "").localeCompare(
        String(b.closed_at || b.opened_at || ""),
      ),
    );
  const openTrades = trades.length - closed.length;

  let winners = 0;
  let losers = 0;
  let breakeven = 0;
  let grossProfit = 0;
  let grossLoss = 0;
  let netRealizedPnl = 0;
  let bestTradePnl: number | null = null;
  let worstTradePnl: number | null = null;

  let curWinStreak = 0;
  let curLossStreak = 0;
  let maxWinStreak = 0;
  let maxLossStreak = 0;

  let cumPnl = 0;
  const tradeSeries: TradeSeriesPoint[] = [];

  closed.forEach((t, idx) => {
    const pnl = finiteNum(t.realized_pnl) ?? 0;
    netRealizedPnl += pnl;
    cumPnl += pnl;

    if (pnl > 0) {
      winners += 1;
      grossProfit += pnl;
      curWinStreak += 1;
      curLossStreak = 0;
      if (curWinStreak > maxWinStreak) maxWinStreak = curWinStreak;
    } else if (pnl < 0) {
      losers += 1;
      grossLoss += Math.abs(pnl);
      curLossStreak += 1;
      curWinStreak = 0;
      if (curLossStreak > maxLossStreak) maxLossStreak = curLossStreak;
    } else {
      breakeven += 1;
      curWinStreak = 0;
      curLossStreak = 0;
    }

    if (bestTradePnl === null || pnl > bestTradePnl) bestTradePnl = pnl;
    if (worstTradePnl === null || pnl < worstTradePnl) worstTradePnl = pnl;

    const retPct =
      typeof t.realized_return === "number" && Number.isFinite(t.realized_return)
        ? t.realized_return * 100
        : null;

    tradeSeries.push({
      tradeNum: idx + 1,
      label: `#${idx + 1}`,
      closedAt: formatUtcTimestamp(t.closed_at ?? t.opened_at),
      side: t.side || "—",
      pnl,
      returnPct: retPct,
      cumulativePnl: cumPnl,
    });
  });

  const metricWinners = finiteNum(reportMetrics.winning_trades);
  const metricLosers = finiteNum(reportMetrics.losing_trades);
  const metricWinRate = finiteNum(reportMetrics.trade_win_rate);
  const effectiveWinners = closed.length > 0 ? winners : (metricWinners ?? 0);
  const effectiveLosers = closed.length > 0 ? losers : (metricLosers ?? 0);

  const winRatePct =
    closed.length > 0
      ? (winners / closed.length) * 100
      : metricWinRate !== null
        ? metricWinRate * 100
        : null;

  const profitFactor =
    grossLoss > 0
      ? grossProfit / grossLoss
      : finiteNum(reportMetrics.profit_factor);

  const totalCommissions =
    finiteNum(reportMetrics.total_commissions) ??
    (trades.length > 0
      ? trades.reduce((acc, t) => acc + (t.commissions || 0), 0)
      : fills.reduce((acc, f) => acc + (f.commissions || 0), 0));

  const avgWin = winners > 0 ? grossProfit / winners : null;
  const avgLoss = losers > 0 ? -(grossLoss / losers) : null;
  const avgTradePnl = closed.length > 0 ? netRealizedPnl / closed.length : null;
  const payoffRatio =
    avgWin !== null && avgLoss !== null && avgLoss < 0
      ? avgWin / Math.abs(avgLoss)
      : null;
  const expectancy = avgTradePnl;

  const durations = trades
    .map((t) => t.duration_seconds)
    .filter((d): d is number => typeof d === "number" && Number.isFinite(d));
  const avgDurationSeconds =
    durations.length > 0
      ? durations.reduce((acc, d) => acc + d, 0) / durations.length
      : null;

  const longTrades = trades.filter(
    (t) => String(t.side || "").toUpperCase() === "LONG",
  );
  const shortTrades = trades.filter(
    (t) => String(t.side || "").toUpperCase() === "SHORT",
  );

  return {
    totalTrades: trades.length,
    closedTrades: closed.length,
    openTrades,
    winners: effectiveWinners,
    losers: effectiveLosers,
    breakeven,
    winRatePct,
    netRealizedPnl,
    grossProfit,
    grossLoss,
    profitFactor,
    totalCommissions,
    avgWin,
    avgLoss,
    avgTradePnl,
    payoffRatio,
    expectancy,
    bestTradePnl,
    worstTradePnl,
    maxWinStreak,
    maxLossStreak,
    avgDurationSeconds,
    longStats: summarizeSide(longTrades),
    shortStats: summarizeSide(shortTrades),
    tradeSeries,
  };
}

export type MetricTone = "positive" | "negative" | "neutral";

export interface CategorizedMetricItem {
  key: string;
  label: string;
  value: string;
  tone: MetricTone;
  description?: string;
}

export interface MetricCategoryGroup {
  id: string;
  title: string;
  description: string;
  items: CategorizedMetricItem[];
}

const METRIC_DESCRIPTIONS: Record<string, string> = {
  cumulative_return: "Compounded total percentage return over the backtest window.",
  cagr: "Compound Annual Growth Rate annualized across the simulation span.",
  sharpe: "Annualized excess return divided by total return volatility.",
  prob_sharpe_ratio: "Probability that the estimated Sharpe exceeds zero.",
  smart_sharpe: "Sharpe adjusted for return autocorrelation.",
  sortino: "Annualized return divided by downside deviation.",
  smart_sortino: "Sortino adjusted for return autocorrelation.",
  calmar: "CAGR divided by absolute maximum drawdown.",
  omega: "Probability-weighted gains relative to losses.",
  max_drawdown: "Largest peak-to-trough decline over the simulation.",
  avg_drawdown: "Mean depth across all drawdown episodes.",
  volatility_ann: "Annualized standard deviation of period returns.",
  ulcer_index: "Depth and duration stress of drawdowns.",
  ulcer_performance_index: "Excess return relative to the Ulcer Index.",
  recovery_factor: "Net return divided by maximum drawdown depth.",
  kelly_criterion: "Theoretical optimal fraction of capital per period.",
  daily_value_at_risk: "Estimated 95% daily Value-at-Risk threshold.",
  expected_shortfall_cvar: "Mean loss beyond the Value-at-Risk cutoff.",
  profit_factor: "Gross profits divided by gross losses.",
  payoff_ratio: "Average winning return divided by average losing return.",
  tail_ratio: "Ratio of right-tail (95th) to left-tail (5th) returns.",
  common_sense_ratio: "Tail ratio multiplied by profit factor.",
  skew: "Asymmetry of return distribution (>0 favors right tail).",
  kurtosis: "Tail heaviness relative to a normal distribution.",
  time_in_market: "Share of simulation bars with non-zero returns.",
};

const CATEGORY_KEY_SETS: Array<{
  id: string;
  title: string;
  description: string;
  keys: string[];
}> = [
  {
    id: "returns_growth",
    title: "Returns & Growth",
    description: "Cumulative, annualized, and expected period growth rates.",
    keys: [
      "cumulative_return",
      "cagr",
      "mtd",
      "3m",
      "6m",
      "ytd",
      "1y",
      "3y_ann",
      "5y_ann",
      "10y_ann",
      "all_time_ann",
      "expected_daily",
      "expected_monthly",
      "expected_yearly",
      "risk_adjusted_return",
      "time_in_market",
      "risk_free_rate",
    ],
  },
  {
    id: "risk_ratios",
    title: "Risk-Adjusted Ratios",
    description: "Return efficiency per unit of volatility, downside, or stress.",
    keys: [
      "sharpe",
      "prob_sharpe_ratio",
      "smart_sharpe",
      "sortino",
      "smart_sortino",
      "sortino_sqrt2",
      "smart_sortino_sqrt2",
      "calmar",
      "omega",
      "gain_pain_ratio",
      "gain_pain_1m",
      "serenity_index",
      "ulcer_performance_index",
      "risk_return_ratio",
      "common_sense_ratio",
      "cpc_index",
      "tail_ratio",
    ],
  },
  {
    id: "drawdown_risk",
    title: "Drawdown & Tail Risk",
    description: "Peak-to-trough declines, volatility, VaR, and distribution shape.",
    keys: [
      "max_drawdown",
      "avg_drawdown",
      "max_dd_date",
      "max_dd_period_start",
      "max_dd_period_end",
      "longest_dd_days",
      "avg_drawdown_days",
      "volatility_ann",
      "ulcer_index",
      "recovery_factor",
      "daily_value_at_risk",
      "expected_shortfall_cvar",
      "risk_of_ruin",
      "skew",
      "kurtosis",
    ],
  },
  {
    id: "edge_expectancy",
    title: "Edge & Payoff Profile",
    description: "Asymmetry of winning vs losing bars and sizing efficiency.",
    keys: [
      "profit_factor",
      "payoff_ratio",
      "win_loss_ratio",
      "profit_ratio",
      "kelly_criterion",
      "avg_return",
      "avg_win",
      "avg_loss",
      "outlier_win_ratio",
      "outlier_loss_ratio",
    ],
  },
  {
    id: "win_rates_streaks",
    title: "Win Rates & Period Extremes",
    description: "Consistency across calendar windows and consecutive streaks.",
    keys: [
      "win_days",
      "win_month",
      "win_quarter",
      "win_year",
      "max_consecutive_wins",
      "max_consecutive_losses",
      "best_day",
      "worst_day",
      "best_month",
      "worst_month",
      "best_year",
      "worst_year",
      "avg_up_month",
      "avg_down_month",
    ],
  },
];

const SIGNED_TONE_KEYS = new Set([
  "cumulative_return",
  "cagr",
  "sharpe",
  "smart_sharpe",
  "sortino",
  "smart_sortino",
  "sortino_sqrt2",
  "smart_sortino_sqrt2",
  "calmar",
  "mtd",
  "3m",
  "6m",
  "ytd",
  "1y",
  "3y_ann",
  "5y_ann",
  "10y_ann",
  "all_time_ann",
  "expected_daily",
  "expected_monthly",
  "expected_yearly",
  "risk_adjusted_return",
  "avg_return",
  "avg_win",
  "avg_loss",
  "best_day",
  "worst_day",
  "best_month",
  "worst_month",
  "best_year",
  "worst_year",
  "avg_up_month",
  "avg_down_month",
  "kelly_criterion",
  "gain_pain_ratio",
  "gain_pain_1m",
  "ulcer_performance_index",
  "serenity_index",
]);

const NEGATIVE_RISK_KEYS = new Set([
  "max_drawdown",
  "avg_drawdown",
  "daily_value_at_risk",
  "expected_shortfall_cvar",
]);

function inferMetricTone(row: QuantStatsMetricRow): MetricTone {
  if (row.isMissing || row.numericValue === null) return "neutral";
  const v = row.numericValue;
  if (v === 0) return "neutral";

  if (NEGATIVE_RISK_KEYS.has(row.key)) {
    return v < 0 ? "negative" : "neutral";
  }
  if (row.key === "profit_factor" || row.key === "omega" || row.key === "payoff_ratio" || row.key === "win_loss_ratio") {
    return v > 1 ? "positive" : v < 1 ? "negative" : "neutral";
  }
  if (SIGNED_TONE_KEYS.has(row.key)) {
    return v > 0 ? "positive" : "negative";
  }
  return "neutral";
}

function buildFallbackRows(
  reportMetrics: Record<string, unknown>,
): Record<string, QuantStatsMetricRow> {
  const rows: Record<string, QuantStatsMetricRow> = {};
  const addPct = (key: string, label: string, ratio: unknown) => {
    const val = finiteNum(ratio);
    if (val === null) return;
    const pct = val * 100;
    rows[key] = {
      key,
      label,
      rawValue: `${pct.toFixed(2)}%`,
      numericValue: pct,
      unit: "percent",
      isMissing: false,
      groupIndex: 0,
    };
  };
  const addRatio = (key: string, label: string, valRaw: unknown) => {
    const val = finiteNum(valRaw);
    if (val === null) return;
    rows[key] = {
      key,
      label,
      rawValue: val.toFixed(2),
      numericValue: val,
      unit: "ratio",
      isMissing: false,
      groupIndex: 0,
    };
  };

  addPct("cumulative_return", "Cumulative Return", reportMetrics.cumulative_return);
  addPct("cagr", "CAGR", reportMetrics.cagr);
  addRatio("sharpe", "Sharpe", reportMetrics.sharpe);
  addRatio("sortino", "Sortino", reportMetrics.sortino);
  addPct("max_drawdown", "Max Drawdown", reportMetrics.max_drawdown);
  addRatio("calmar", "Calmar", reportMetrics.calmar);
  addPct("volatility_ann", "Volatility (ann.)", reportMetrics.volatility);
  addRatio("profit_factor", "Profit Factor", reportMetrics.profit_factor);
  addPct("win_days", "Win Periods", reportMetrics.win_rate_periods);
  addPct("time_in_market", "Time in Market", reportMetrics.exposure);

  return rows;
}

export function buildMetricCategories(
  parsedSheet: ParsedQuantStatsSheet | null,
  reportMetrics: Record<string, unknown>,
  tradeAnalytics: TradeAnalytics,
  currency: string,
): MetricCategoryGroup[] {
  const sheetByKey = parsedSheet?.metricsByKey ?? {};
  const fallbackByKey = buildFallbackRows(reportMetrics);
  const usedKeys = new Set<string>();

  const groups: MetricCategoryGroup[] = [];

  for (const spec of CATEGORY_KEY_SETS) {
    const items: CategorizedMetricItem[] = [];
    for (const key of spec.keys) {
      const row = sheetByKey[key] ?? fallbackByKey[key];
      if (!row) continue;
      usedKeys.add(key);
      items.push({
        key: row.key,
        label: row.label,
        value: row.rawValue,
        tone: inferMetricTone(row),
        description: METRIC_DESCRIPTIONS[row.key],
      });
    }
    if (items.length > 0) {
      groups.push({
        id: spec.id,
        title: spec.title,
        description: spec.description,
        items,
      });
    }
  }

  const netPnl = finiteNum(reportMetrics.net_pnl) ?? tradeAnalytics.netRealizedPnl;
  const initialBal = finiteNum(reportMetrics.initial_balance);
  const endingBal = finiteNum(reportMetrics.ending_balance);
  const endingEq = finiteNum(reportMetrics.ending_equity);
  const barsProcessed = finiteNum(reportMetrics.bars_processed);
  const totalOrders = finiteNum(reportMetrics.total_orders);
  const periodsPerYear =
    finiteNum(reportMetrics.periods_per_year) ?? parsedSheet?.periodsPerYear ?? null;

  const execItems: CategorizedMetricItem[] = [
    {
      key: "net_pnl",
      label: "Net PnL",
      value: formatSignedCurrency(netPnl, currency),
      tone: netPnl > 0 ? "positive" : netPnl < 0 ? "negative" : "neutral",
    },
    ...(initialBal !== null
      ? [
          {
            key: "initial_balance",
            label: "Starting Balance",
            value: `${formatNumber(initialBal, 2)} ${currency}`,
            tone: "neutral" as const,
          },
        ]
      : []),
    ...(endingBal !== null
      ? [
          {
            key: "ending_balance",
            label: "Ending Balance",
            value: `${formatNumber(endingBal, 2)} ${currency}`,
            tone: "neutral" as const,
          },
        ]
      : []),
    ...(endingEq !== null
      ? [
          {
            key: "ending_equity",
            label: "Ending Equity",
            value: `${formatNumber(endingEq, 2)} ${currency}`,
            tone: "neutral" as const,
          },
        ]
      : []),
    {
      key: "total_commissions",
      label: "Total Commissions",
      value: `${formatNumber(tradeAnalytics.totalCommissions, 4)} ${currency}`,
      tone: "neutral",
    },
    {
      key: "total_trades",
      label: "Total Trades",
      value: `${tradeAnalytics.totalTrades} (${tradeAnalytics.closedTrades} closed / ${tradeAnalytics.openTrades} open)`,
      tone: "neutral",
    },
    {
      key: "trade_win_rate",
      label: "Trade Win Rate",
      value:
        tradeAnalytics.winRatePct !== null
          ? `${tradeAnalytics.winRatePct.toFixed(1)}%`
          : "—",
      tone:
        tradeAnalytics.winRatePct !== null
          ? tradeAnalytics.winRatePct >= 50
            ? "positive"
            : "negative"
          : "neutral",
    },
    {
      key: "trade_profit_factor",
      label: "Profit Factor (Trades)",
      value:
        tradeAnalytics.profitFactor !== null
          ? tradeAnalytics.profitFactor.toFixed(2)
          : "—",
      tone:
        tradeAnalytics.profitFactor !== null
          ? tradeAnalytics.profitFactor > 1
            ? "positive"
            : tradeAnalytics.profitFactor < 1
              ? "negative"
              : "neutral"
          : "neutral",
    },
    {
      key: "trade_expectancy",
      label: "Trade Expectancy",
      value: formatSignedCurrency(tradeAnalytics.expectancy, currency),
      tone:
        tradeAnalytics.expectancy !== null
          ? tradeAnalytics.expectancy > 0
            ? "positive"
            : tradeAnalytics.expectancy < 0
              ? "negative"
              : "neutral"
          : "neutral",
    },
    ...(barsProcessed !== null
      ? [
          {
            key: "bars_processed",
            label: "Bars Processed",
            value: barsProcessed.toLocaleString(),
            tone: "neutral" as const,
          },
        ]
      : []),
    ...(totalOrders !== null
      ? [
          {
            key: "total_orders",
            label: "Total Orders",
            value: totalOrders.toLocaleString(),
            tone: "neutral" as const,
          },
        ]
      : []),
    ...(periodsPerYear !== null
      ? [
          {
            key: "periods_per_year",
            label: "Periods / Year",
            value: periodsPerYear.toLocaleString(),
            tone: "neutral" as const,
          },
        ]
      : []),
  ];

  groups.push({
    id: "execution_summary",
    title: "Execution & Portfolio Summary",
    description: "Engine balances, trade counts, commissions, and replay resolution.",
    items: execItems,
  });

  if (parsedSheet) {
    const remaining = parsedSheet.metrics.filter((row) => !usedKeys.has(row.key));
    if (remaining.length > 0) {
      groups.push({
        id: "other_quantstats",
        title: "Additional QuantStats Metrics",
        description: "Remaining indicators parsed directly from the QuantStats sheet.",
        items: remaining.map((row) => ({
          key: row.key,
          label: row.label,
          value: row.rawValue,
          tone: inferMetricTone(row),
          description: METRIC_DESCRIPTIONS[row.key],
        })),
      });
    }
  }

  return groups;
}
