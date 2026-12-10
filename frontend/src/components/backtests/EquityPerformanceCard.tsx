import { useMemo, useState } from "react";
import { TrendingDown, TrendingUp } from "lucide-react";
import {
  LightweightTimeChart,
  parseToUnixSeconds,
  type ChartHighlightBand,
  type ChartReferenceLine,
  type LightweightLineSeriesSpec,
  type LightweightPrimarySeriesSpec,
} from "@/components/charts/LightweightTimeChart";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { BacktestEquityPoint } from "@/lib/api";
import {
  canUseLogScale,
  downsampleEquityCurve,
  formatCompactNumber,
  formatNumber,
  formatSignedCurrency,
  formatSignedPercent,
  type DrawdownEpisode,
  type EquityChartPoint,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";
import {
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
  SegmentedControl,
} from "./ChartPrimitives";

interface EquityPerformanceCardProps {
  equityCurve: BacktestEquityPoint[];
  worstDrawdowns: DrawdownEpisode[];
  currency: string;
  initialBalance: number;
  endingEquity: number;
  netPnl: number;
  returnPct: number;
  periodsPerYear?: number | null;
}

export function EquityPerformanceCard({
  equityCurve,
  worstDrawdowns,
  currency,
  initialBalance,
  endingEquity,
  netPnl,
  returnPct,
  periodsPerYear,
}: EquityPerformanceCardProps) {
  const [mode, setMode] = useState<"return" | "equity">("return");
  const [scale, setScale] = useState<"linear" | "log">("linear");
  const [showBalance, setShowBalance] = useState(true);
  const [showDdBands, setShowDdBands] = useState(true);

  // Plot full-resolution ticks (Lightweight Charts renders on Canvas at 60fps)
  const chartPoints = useMemo(
    () => downsampleEquityCurve(equityCurve, Math.max(equityCurve.length, 8)),
    [equityCurve],
  );

  const logAllowed = useMemo(() => canUseLogScale(chartPoints), [chartPoints]);
  const activeScale: "linear" | "log" =
    scale === "log" && logAllowed ? "log" : "linear";

  const canPlotBalanceLog = useMemo(
    () =>
      activeScale === "linear" ||
      chartPoints.every((p) => Number.isFinite(p.balance) && p.balance > 0),
    [activeScale, chartPoints],
  );

  const ddBands = useMemo<ChartHighlightBand[]>(() => {
    if (!showDdBands || chartPoints.length < 3 || worstDrawdowns.length === 0) {
      return [];
    }
    const bands: ChartHighlightBand[] = [];
    for (const ep of worstDrawdowns.slice(0, 3)) {
      if (ep.drawdownPct >= -0.05) continue;
      let startIdx = chartPoints.findIndex((p) => p.dateStr >= ep.started);
      if (startIdx < 0) startIdx = 0;

      let endIdx = chartPoints.length - 1;
      if (!ep.isOngoing && ep.recovered && ep.recovered !== "Ongoing") {
        let lastMatch = -1;
        for (let i = startIdx; i < chartPoints.length; i++) {
          if (chartPoints[i].dateStr <= ep.recovered) {
            lastMatch = i;
          } else {
            break;
          }
        }
        if (lastMatch > startIdx) {
          endIdx = lastMatch;
        }
      }
      if (endIdx > startIdx) {
        const startSec = parseToUnixSeconds(chartPoints[startIdx].tsMs);
        const endSec = parseToUnixSeconds(chartPoints[endIdx].tsMs);
        if (startSec !== null && endSec !== null && endSec > startSec) {
          bands.push({
            id: `${ep.started}-${ep.recovered}-${bands.length}`,
            startTime: startSec,
            endTime: endSec,
            color: "rgba(239, 68, 68, 0.11)",
          });
        }
      }
    }
    return bands;
  }, [chartPoints, showDdBands, worstDrawdowns]);

  const isPositive = returnPct >= 0;
  const strokeColor = isPositive ? CHART_COLORS.emerald : CHART_COLORS.crimson;

  const primarySeries = useMemo<LightweightPrimarySeriesSpec<EquityChartPoint>>(
    () => ({
      kind: "area",
      points: chartPoints,
      getTime: (pt) => parseToUnixSeconds(pt.tsMs),
      getValue: (pt) =>
        mode === "return"
          ? activeScale === "log"
            ? pt.growthFactor
            : pt.returnPct
          : pt.equity,
      color: strokeColor,
      lineWidth: 2,
    }),
    [activeScale, chartPoints, mode, strokeColor],
  );

  const secondarySeries = useMemo<LightweightLineSeriesSpec<EquityChartPoint> | null>(
    () =>
      mode === "equity" && showBalance && canPlotBalanceLog
        ? {
            kind: "line",
            points: chartPoints,
            getTime: (pt) => parseToUnixSeconds(pt.tsMs),
            getValue: (pt) => pt.balance,
            color: CHART_COLORS.cyan,
            lineWidth: 1,
            dashed: true,
          }
        : null,
    [canPlotBalanceLog, chartPoints, mode, showBalance],
  );

  const referenceLines = useMemo<ChartReferenceLine[]>(
    () => [
      {
        value:
          mode === "return"
            ? activeScale === "log"
              ? 1
              : 0
            : initialBalance,
        color: CHART_COLORS.reference,
        dashed: true,
      },
    ],
    [activeScale, initialBalance, mode],
  );

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            {isPositive ? (
              <TrendingUp className="h-4 w-4 text-success" aria-hidden="true" />
            ) : (
              <TrendingDown
                className="h-4 w-4 text-destructive"
                aria-hidden="true"
              />
            )}
            <CardTitle>
              {mode === "return" ? "Cumulative Return" : "Account Equity Curve"}
            </CardTitle>
            <span
              className={cn(
                "rounded-md border px-2 py-0.5 font-mono text-xs font-semibold tabular-nums",
                isPositive
                  ? "border-success/30 bg-success/10 text-success"
                  : "border-destructive/30 bg-destructive/10 text-destructive",
              )}
            >
              {formatSignedPercent(returnPct)} ({formatSignedCurrency(netPnl, currency)})
            </span>
          </div>
          <CardDescription>
            {equityCurve.length > 0
              ? `Mark-to-market curve across ${equityCurve.length.toLocaleString()} equity ticks`
              : "No mark-to-market equity ticks available."}
            {periodsPerYear
              ? ` · ${periodsPerYear.toLocaleString()} periods/yr`
              : ""}
            {` · Ending ${formatNumber(endingEquity, 2)} ${currency}`}
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl
            ariaLabel="Chart metric mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: "return", label: "Return %" },
              { value: "equity", label: "Equity" },
            ]}
          />
          <SegmentedControl
            ariaLabel="Y-axis scale"
            value={activeScale}
            onChange={setScale}
            options={[
              { value: "linear", label: "Linear" },
              {
                value: "log",
                label: "Log",
                disabled: !logAllowed,
                title: logAllowed
                  ? "Logarithmic scale"
                  : "Log scale requires strictly positive equity points",
              },
            ]}
          />
          {mode === "equity" && (
            <button
              type="button"
              aria-pressed={showBalance}
              onClick={() => setShowBalance((prev) => !prev)}
              className={cn(
                "rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer",
                showBalance
                  ? "border-sky-400/40 bg-sky-400/15 text-sky-300"
                  : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
              )}
            >
              Cash Balance
            </button>
          )}
          {worstDrawdowns.length > 0 && (
            <button
              type="button"
              aria-pressed={showDdBands}
              onClick={() => setShowDdBands((prev) => !prev)}
              className={cn(
                "rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer",
                showDdBands
                  ? "border-destructive/40 bg-destructive/15 text-destructive"
                  : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
              )}
            >
              DD Bands
            </button>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {chartPoints.length < 2 ? (
          <ChartEmptyState
            heightClassName="h-[360px]"
            title="Insufficient equity curve points"
            description="At least 2 mark-to-market bars are needed to plot the equity performance curve."
          />
        ) : (
          <LightweightTimeChart
            height={360}
            primarySeries={primarySeries}
            secondarySeries={secondarySeries}
            referenceLines={referenceLines}
            highlightBands={ddBands}
            priceScaleMode={activeScale}
            showTimeOnAxis={true}
            formatPrice={(val) => {
              if (!Number.isFinite(val)) return "";
              if (mode === "return") {
                const pct = activeScale === "log" ? (val - 1) * 100 : val;
                return `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`;
              }
              return formatCompactNumber(val, 2);
            }}
            renderTooltip={(pt) => (
              <ChartTooltipBox
                title={`${pt.fullTimestamp} UTC`}
                rows={[
                  {
                    label: "Cumulative Return",
                    value: formatSignedPercent(pt.returnPct, 2),
                    color: strokeColor,
                    tone:
                      pt.returnPct > 0
                        ? "positive"
                        : pt.returnPct < 0
                          ? "negative"
                          : "neutral",
                  },
                  {
                    label: "Equity",
                    value: `${formatNumber(pt.equity, 2)} ${currency}`,
                    color: strokeColor,
                  },
                  {
                    label: "Cash Balance",
                    value: `${formatNumber(pt.balance, 2)} ${currency}`,
                    color: CHART_COLORS.cyan,
                  },
                  {
                    label: "Unrealized PnL",
                    value: formatSignedCurrency(pt.unrealizedPnl, currency),
                    tone:
                      pt.unrealizedPnl > 0
                        ? "positive"
                        : pt.unrealizedPnl < 0
                          ? "negative"
                          : "neutral",
                  },
                  {
                    label: "Drawdown",
                    value: `${pt.drawdownPct.toFixed(2)}%`,
                    color: CHART_COLORS.crimson,
                    tone: pt.drawdownPct < 0 ? "negative" : "neutral",
                  },
                ]}
              />
            )}
          />
        )}
      </CardContent>
    </Card>
  );
}
