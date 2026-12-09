import { useId, useMemo, useState } from "react";
import {
  Area,
  Brush,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { TrendingDown, TrendingUp } from "lucide-react";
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
  AXIS_TICK_STYLE,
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
  const gradId = useId().replace(/:/g, "");
  const [mode, setMode] = useState<"return" | "equity">("return");
  const [scale, setScale] = useState<"linear" | "log">("linear");
  const [showBalance, setShowBalance] = useState(true);
  const [showDdBands, setShowDdBands] = useState(true);

  const chartPoints = useMemo(
    () => downsampleEquityCurve(equityCurve, 450),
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

  const ddBands = useMemo(() => {
    if (!showDdBands || chartPoints.length < 3 || worstDrawdowns.length === 0) {
      return [];
    }
    const bands: Array<{
      id: string;
      x1: number;
      x2: number;
      drawdownPct: number;
    }> = [];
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
        bands.push({
          id: `${ep.started}-${ep.recovered}-${bands.length}`,
          x1: chartPoints[startIdx].index,
          x2: chartPoints[endIdx].index,
          drawdownPct: ep.drawdownPct,
        });
      }
    }
    return bands;
  }, [chartPoints, showDdBands, worstDrawdowns]);

  const isPositive = returnPct >= 0;
  const strokeColor = isPositive ? CHART_COLORS.emerald : CHART_COLORS.crimson;
  const fillGradientId = `eq-grad-${gradId}`;

  const primaryDataKey =
    mode === "return"
      ? activeScale === "log"
        ? "growthFactor"
        : "returnPct"
      : "equity";

  const yDomain: [number | "auto", number | "auto"] =
    activeScale === "log" ? ["auto", "auto"] : ["auto", "auto"];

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
          <div className="min-w-0 w-full">
            <ResponsiveContainer width="100%" height={360} minWidth={0}>
              <ComposedChart
                data={chartPoints}
                margin={{ top: 10, right: 14, left: 4, bottom: 4 }}
              >
                <defs>
                  <linearGradient
                    id={fillGradientId}
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="1"
                  >
                    <stop
                      offset="0%"
                      stopColor={strokeColor}
                      stopOpacity={0.34}
                    />
                    <stop
                      offset="95%"
                      stopColor={strokeColor}
                      stopOpacity={0.02}
                    />
                  </linearGradient>
                </defs>

                <CartesianGrid
                  stroke={CHART_COLORS.grid}
                  strokeDasharray="3 3"
                  vertical={false}
                />

                {ddBands.map((band) => (
                  <ReferenceArea
                    key={band.id}
                    x1={band.x1}
                    x2={band.x2}
                    fill={CHART_COLORS.crimsonDeep}
                    fillOpacity={0.09}
                    strokeOpacity={0}
                  />
                ))}

                <XAxis
                  dataKey="index"
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={{ stroke: CHART_COLORS.grid }}
                  minTickGap={36}
                  tickFormatter={(v) => chartPoints[Number(v)]?.label ?? ""}
                />

                <YAxis
                  scale={activeScale}
                  domain={yDomain}
                  allowDataOverflow={activeScale === "log"}
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={false}
                  width={68}
                  tickFormatter={(val) => {
                    const num = Number(val);
                    if (!Number.isFinite(num)) return "";
                    if (mode === "return") {
                      const pct =
                        activeScale === "log" ? (num - 1) * 100 : num;
                      return `${pct > 0 ? "+" : ""}${pct.toFixed(1)}%`;
                    }
                    return formatCompactNumber(num, 2);
                  }}
                />

                <ReferenceLine
                  y={
                    mode === "return"
                      ? activeScale === "log"
                        ? 1
                        : 0
                      : initialBalance
                  }
                  stroke={CHART_COLORS.reference}
                  strokeDasharray="4 4"
                />

                <Tooltip
                  cursor={{
                    stroke: "rgba(255,255,255,0.22)",
                    strokeWidth: 1,
                  }}
                  content={(tp) => {
                    const pt = tp.payload?.[0]?.payload as
                      | EquityChartPoint
                      | undefined;
                    if (!tp.active || !pt) return null;
                    return (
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
                            value: formatSignedCurrency(
                              pt.unrealizedPnl,
                              currency,
                            ),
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
                    );
                  }}
                />

                <Area
                  type="monotone"
                  dataKey={primaryDataKey}
                  name={mode === "return" ? "Return" : "Equity"}
                  stroke={strokeColor}
                  strokeWidth={2}
                  fill={`url(#${fillGradientId})`}
                  dot={false}
                  activeDot={{
                    r: 4,
                    fill: strokeColor,
                    stroke: "#020617",
                    strokeWidth: 2,
                  }}
                  isAnimationActive={false}
                />

                {mode === "equity" && showBalance && canPlotBalanceLog && (
                  <Line
                    type="monotone"
                    dataKey="balance"
                    name="Cash Balance"
                    stroke={CHART_COLORS.cyan}
                    strokeWidth={1.5}
                    strokeDasharray="4 4"
                    dot={false}
                    isAnimationActive={false}
                  />
                )}

                {chartPoints.length > 20 && (
                  <Brush
                    dataKey="index"
                    height={26}
                    stroke="rgba(34, 197, 94, 0.45)"
                    fill="rgba(15, 23, 42, 0.72)"
                    travellerWidth={8}
                    tickFormatter={(v) => chartPoints[Number(v)]?.label ?? ""}
                  />
                )}
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
