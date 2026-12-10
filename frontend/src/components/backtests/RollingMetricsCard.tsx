import { useMemo, useState } from "react";
import { Gauge } from "lucide-react";
import {
  LightweightTimeChart,
  parseToUnixSeconds,
  type ChartReferenceLine,
  type LightweightPrimarySeriesSpec,
} from "@/components/charts/LightweightTimeChart";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type { BacktestEquityPoint } from "@/lib/api";
import {
  computeRollingMetrics,
  type RollingMetricPoint,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";
import {
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
  SegmentedControl,
} from "./ChartPrimitives";

interface RollingMetricsCardProps {
  equityCurve: BacktestEquityPoint[];
  periodsPerYear?: number | null;
}

type RollingMetricKey = "sharpe" | "sortino" | "volatility";

const METRIC_META: Record<
  RollingMetricKey,
  {
    title: string;
    dataKey: "sharpe" | "sortino" | "volatilityPct";
    color: string;
    gradSuffix: string;
    unit: string;
    zeroLine: boolean;
  }
> = {
  sharpe: {
    title: "Rolling Sharpe",
    dataKey: "sharpe",
    color: CHART_COLORS.emerald,
    gradSuffix: "sharpe",
    unit: "",
    zeroLine: true,
  },
  sortino: {
    title: "Rolling Sortino",
    dataKey: "sortino",
    color: CHART_COLORS.cyan,
    gradSuffix: "sortino",
    unit: "",
    zeroLine: true,
  },
  volatility: {
    title: "Rolling Volatility (ann.)",
    dataKey: "volatilityPct",
    color: CHART_COLORS.amber,
    gradSuffix: "vol",
    unit: "%",
    zeroLine: false,
  },
};

export function RollingMetricsCard({
  equityCurve,
  periodsPerYear,
}: RollingMetricsCardProps) {
  const [activeMetric, setActiveMetric] = useState<RollingMetricKey>("sharpe");
  const [preferredWindow, setPreferredWindow] = useState<number | undefined>(
    undefined,
  );

  const rolling = useMemo(
    () => computeRollingMetrics(equityCurve, periodsPerYear, preferredWindow),
    [equityCurve, periodsPerYear, preferredWindow],
  );

  const meta = METRIC_META[activeMetric];
  const avgValue =
    activeMetric === "sharpe"
      ? rolling.avgSharpe
      : activeMetric === "sortino"
        ? rolling.avgSortino
        : rolling.avgVolatilityPct;

  const hasValidSeries = useMemo(
    () => rolling.points.some((pt) => pt[meta.dataKey] !== null),
    [meta.dataKey, rolling.points],
  );

  const windowSuffix = rolling.unitLabel === "days" ? "d" : "b";

  const primarySeries = useMemo<LightweightPrimarySeriesSpec<RollingMetricPoint>>(
    () => ({
      kind: "area",
      points: rolling.points,
      getTime: (pt) => parseToUnixSeconds(pt.fullDate),
      getValue: (pt) => pt[meta.dataKey],
      color: meta.color,
      lineWidth: 2,
    }),
    [meta.color, meta.dataKey, rolling.points],
  );

  const referenceLines = useMemo<ChartReferenceLine[]>(() => {
    const lines: ChartReferenceLine[] = [];
    if (meta.zeroLine) {
      lines.push({ value: 0, color: CHART_COLORS.reference, dashed: false });
    }
    if (avgValue !== null) {
      lines.push({ value: avgValue, color: meta.color, dashed: true });
    }
    return lines;
  }, [avgValue, meta.color, meta.zeroLine]);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Gauge className="h-4 w-4 text-accent" aria-hidden="true" />
            <CardTitle>{meta.title}</CardTitle>
            {avgValue !== null && (
              <Badge variant="secondary" className="font-mono tabular-nums">
                Mean: {avgValue.toFixed(2)}
                {meta.unit}
              </Badge>
            )}
          </div>
          <CardDescription>
            {rolling.points.length > 0
              ? `Trailing ${rolling.window}-${rolling.unitLabel} annualized window (${rolling.granularity === "daily" ? "365d/yr" : `${periodsPerYear ?? 8760} periods/yr`}).`
              : "Trailing rolling risk-adjusted ratio and annualized volatility."}
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl
            ariaLabel="Rolling metric"
            value={activeMetric}
            onChange={setActiveMetric}
            options={[
              { value: "sharpe", label: "Sharpe" },
              { value: "sortino", label: "Sortino" },
              { value: "volatility", label: "Volatility" },
            ]}
          />

          {rolling.availableWindows.length > 0 && (
            <div
              role="group"
              aria-label="Rolling window size"
              className="inline-flex items-center gap-0.5 rounded-lg border border-white/[0.08] bg-white/[0.04] p-0.5"
            >
              {rolling.availableWindows.map((w) => {
                const active = w === rolling.window;
                return (
                  <button
                    key={w}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setPreferredWindow(w)}
                    className={cn(
                      "rounded-md px-2 py-1 font-mono text-[11px] font-semibold transition-all cursor-pointer",
                      active
                        ? "border border-white/10 bg-white/[0.12] text-foreground shadow-sm"
                        : "border border-transparent text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {w}
                    {windowSuffix}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {rolling.points.length === 0 ? (
          <ChartEmptyState
            heightClassName="h-[300px]"
            title="Insufficient data for rolling window"
            description="At least 6 return periods are needed to compute rolling risk-adjusted metrics."
          />
        ) : !hasValidSeries ? (
          <ChartEmptyState
            heightClassName="h-[300px]"
            title={`No rolling ${activeMetric} variance`}
            description="Returns inside the rolling windows have zero variance or zero downside deviation."
          />
        ) : (
          <LightweightTimeChart
            height={300}
            primarySeries={primarySeries}
            referenceLines={referenceLines}
            showTimeOnAxis={rolling.granularity !== "daily"}
            formatPrice={(v) => `${v.toFixed(1)}${meta.unit}`}
            renderTooltip={(pt) => (
              <ChartTooltipBox
                title={pt.fullDate}
                rows={[
                  {
                    label: `Sharpe (${rolling.window}${windowSuffix})`,
                    value: pt.sharpe !== null ? pt.sharpe.toFixed(2) : "—",
                    color: CHART_COLORS.emerald,
                    tone:
                      pt.sharpe !== null
                        ? pt.sharpe > 0
                          ? "positive"
                          : pt.sharpe < 0
                            ? "negative"
                            : "neutral"
                        : "neutral",
                  },
                  {
                    label: `Sortino (${rolling.window}${windowSuffix})`,
                    value: pt.sortino !== null ? pt.sortino.toFixed(2) : "—",
                    color: CHART_COLORS.cyan,
                    tone:
                      pt.sortino !== null
                        ? pt.sortino > 0
                          ? "positive"
                          : pt.sortino < 0
                            ? "negative"
                            : "neutral"
                        : "neutral",
                  },
                  {
                    label: "Volatility (ann.)",
                    value:
                      pt.volatilityPct !== null
                        ? `${pt.volatilityPct.toFixed(2)}%`
                        : "—",
                    color: CHART_COLORS.amber,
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
