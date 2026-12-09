import { useMemo } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart2, BarChart3 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  formatSignedPercent,
  type PeriodReturnPoint,
  type PeriodReturnsResult,
  type ReturnDistributionResult,
  type ReturnHistogramBin,
} from "@/lib/backtest-analytics";
import {
  AXIS_TICK_STYLE,
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
} from "./ChartPrimitives";

interface PeriodReturnsCardProps {
  periodReturns: PeriodReturnsResult;
}

export function PeriodReturnsCard({ periodReturns }: PeriodReturnsCardProps) {
  const isDaily = periodReturns.granularity === "daily";
  const points = periodReturns.points;

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-accent" aria-hidden="true" />
            <CardTitle>{isDaily ? "Daily Returns" : "Period Returns"}</CardTitle>
          </div>
          <CardDescription>
            {isDaily
              ? `Close-to-close daily percentage returns across ${points.length} sessions.`
              : `Intraday bar-level return intervals across ${points.length} periods.`}
          </CardDescription>
        </div>

        <div className="flex flex-wrap gap-1.5 text-xs tabular-nums">
          <Badge variant="secondary">
            <span className="text-success">+{periodReturns.positiveCount}</span>
            <span className="mx-1 text-muted-foreground">/</span>
            <span className="text-destructive">-{periodReturns.negativeCount}</span>
          </Badge>
          {periodReturns.best && (
            <Badge variant="running">
              Best: {formatSignedPercent(periodReturns.best.returnPct, 2)}
            </Badge>
          )}
          {periodReturns.worst && (
            <Badge variant="destructive">
              Worst: {formatSignedPercent(periodReturns.worst.returnPct, 2)}
            </Badge>
          )}
          {periodReturns.mean !== null && (
            <Badge variant="secondary">
              Mean: {formatSignedPercent(periodReturns.mean, 2)}
            </Badge>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {points.length === 0 ? (
          <ChartEmptyState
            heightClassName="h-[260px]"
            title="No period returns"
            description="At least 2 equity bars are needed to compute period returns."
          />
        ) : (
          <div className="min-w-0 w-full">
            <ResponsiveContainer width="100%" height={260} minWidth={0}>
              <BarChart
                data={points}
                margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
              >
                <CartesianGrid
                  stroke={CHART_COLORS.grid}
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="index"
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={{ stroke: CHART_COLORS.grid }}
                  minTickGap={32}
                  tickFormatter={(v) => points[Number(v)]?.label ?? ""}
                />
                <YAxis
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={false}
                  width={56}
                  tickFormatter={(v) => `${Number(v).toFixed(1)}%`}
                />
                <ReferenceLine y={0} stroke={CHART_COLORS.reference} />
                {periodReturns.mean !== null && (
                  <ReferenceLine
                    y={periodReturns.mean}
                    stroke={CHART_COLORS.cyan}
                    strokeDasharray="4 4"
                  />
                )}
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.05)" }}
                  content={(tp) => {
                    const pt = tp.payload?.[0]?.payload as
                      | PeriodReturnPoint
                      | undefined;
                    if (!tp.active || !pt) return null;
                    return (
                      <ChartTooltipBox
                        title={pt.fullDate}
                        rows={[
                          {
                            label: isDaily ? "Daily Return" : "Period Return",
                            value: formatSignedPercent(pt.returnPct, 3),
                            color:
                              pt.returnPct >= 0
                                ? CHART_COLORS.emerald
                                : CHART_COLORS.crimsonDeep,
                            tone:
                              pt.returnPct > 0
                                ? "positive"
                                : pt.returnPct < 0
                                  ? "negative"
                                  : "neutral",
                          },
                        ]}
                      />
                    );
                  }}
                />
                <Bar dataKey="returnPct" maxBarSize={20} isAnimationActive={false}>
                  {points.map((pt) => (
                    <Cell
                      key={pt.index}
                      fill={
                        pt.returnPct >= 0
                          ? CHART_COLORS.emerald
                          : CHART_COLORS.crimsonDeep
                      }
                      fillOpacity={0.85}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

interface ReturnDistributionCardProps {
  distribution: ReturnDistributionResult;
  granularity: "daily" | "period";
  skew?: number | null;
  kurtosis?: number | null;
  dailyVarPct?: number | null;
  cvarPct?: number | null;
}

function findClosestBinLabel(
  bins: ReturnHistogramBin[],
  target: number | null,
): string | null {
  if (bins.length === 0 || target === null || !Number.isFinite(target)) {
    return null;
  }
  let best = bins[0];
  let bestDist = Math.abs(bins[0].binCenter - target);
  for (let i = 1; i < bins.length; i++) {
    const dist = Math.abs(bins[i].binCenter - target);
    if (dist < bestDist) {
      best = bins[i];
      bestDist = dist;
    }
  }
  return best.rangeLabel;
}

export function ReturnDistributionCard({
  distribution,
  granularity,
  skew,
  kurtosis,
  dailyVarPct,
  cvarPct,
}: ReturnDistributionCardProps) {
  const effectiveVar = dailyVarPct ?? distribution.var95;
  const effectiveCvar = cvarPct ?? distribution.cvar95;

  const meanBinLabel = useMemo(
    () => findClosestBinLabel(distribution.bins, distribution.mean),
    [distribution.bins, distribution.mean],
  );
  const varBinLabel = useMemo(
    () => findClosestBinLabel(distribution.bins, effectiveVar),
    [distribution.bins, effectiveVar],
  );

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <BarChart2 className="h-4 w-4 text-sky-400" aria-hidden="true" />
            <CardTitle>Return Distribution</CardTitle>
          </div>
          <CardDescription>
            Frequency histogram of {granularity === "daily" ? "daily" : "period"} returns with tail risk cutoffs.
          </CardDescription>
        </div>

        <div className="flex flex-wrap gap-1.5 text-xs tabular-nums">
          {skew != null && (
            <Badge variant="secondary">Skew: {skew.toFixed(2)}</Badge>
          )}
          {kurtosis != null && (
            <Badge variant="secondary">Kurt: {kurtosis.toFixed(2)}</Badge>
          )}
          {effectiveVar != null && (
            <Badge variant="destructive">
              VaR 95%: {effectiveVar.toFixed(2)}%
            </Badge>
          )}
          {effectiveCvar != null && (
            <Badge variant="secondary">
              cVaR: {effectiveCvar.toFixed(2)}%
            </Badge>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {distribution.bins.length === 0 ? (
          <ChartEmptyState
            heightClassName="h-[260px]"
            title="Zero-variance return profile"
            description="Returns are flat or insufficient to construct distribution buckets."
          />
        ) : (
          <div className="min-w-0 w-full">
            <ResponsiveContainer width="100%" height={260} minWidth={0}>
              <BarChart
                data={distribution.bins}
                margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
              >
                <CartesianGrid
                  stroke={CHART_COLORS.grid}
                  strokeDasharray="3 3"
                  vertical={false}
                />
                <XAxis
                  dataKey="rangeLabel"
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={{ stroke: CHART_COLORS.grid }}
                  minTickGap={28}
                />
                <YAxis
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={false}
                  width={42}
                  allowDecimals={false}
                />
                {meanBinLabel && (
                  <ReferenceLine
                    x={meanBinLabel}
                    stroke={CHART_COLORS.cyan}
                    strokeDasharray="4 4"
                  />
                )}
                {varBinLabel && (
                  <ReferenceLine
                    x={varBinLabel}
                    stroke={CHART_COLORS.amber}
                    strokeDasharray="4 4"
                  />
                )}
                <Tooltip
                  cursor={{ fill: "rgba(255,255,255,0.05)" }}
                  content={(tp) => {
                    const bin = tp.payload?.[0]?.payload as
                      | ReturnHistogramBin
                      | undefined;
                    if (!tp.active || !bin) return null;
                    return (
                      <ChartTooltipBox
                        title={`${formatSignedPercent(bin.binStart, 2)} → ${formatSignedPercent(bin.binEnd, 2)}`}
                        rows={[
                          {
                            label: "Occurrences",
                            value: `${bin.count} (${bin.frequencyPct.toFixed(1)}%)`,
                            color: bin.isPositive
                              ? CHART_COLORS.emerald
                              : CHART_COLORS.crimsonDeep,
                          },
                          {
                            label: "Bucket Mid",
                            value: formatSignedPercent(bin.binCenter, 2),
                            tone: bin.isPositive ? "positive" : "negative",
                          },
                        ]}
                      />
                    );
                  }}
                />
                <Bar dataKey="count" radius={[4, 4, 0, 0]} isAnimationActive={false}>
                  {distribution.bins.map((bin) => (
                    <Cell
                      key={bin.index}
                      fill={
                        bin.isPositive
                          ? CHART_COLORS.emerald
                          : CHART_COLORS.crimsonDeep
                      }
                      fillOpacity={0.82}
                    />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
