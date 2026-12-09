import { useId, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { Activity, ChevronDown, ChevronUp, ShieldAlert } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableEmpty,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type {
  DrawdownEpisode,
  EquityChartPoint,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";
import {
  AXIS_TICK_STYLE,
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
} from "./ChartPrimitives";

interface UnderwaterDrawdownCardProps {
  chartPoints: EquityChartPoint[];
  maxDrawdownPct: number | null;
  avgDrawdownPct: number | null;
  longestDdDays: number | null;
}

export function UnderwaterDrawdownCard({
  chartPoints,
  maxDrawdownPct,
  avgDrawdownPct,
  longestDdDays,
}: UnderwaterDrawdownCardProps) {
  const gradId = useId().replace(/:/g, "");

  const derived = useMemo(() => {
    if (chartPoints.length === 0) {
      return { maxDd: maxDrawdownPct, avgDd: avgDrawdownPct };
    }
    const deepest = Math.min(...chartPoints.map((p) => p.drawdownPct));
    const negs = chartPoints.filter((p) => p.drawdownPct < -1e-6);
    const meanNeg =
      negs.length > 0
        ? negs.reduce((acc, p) => acc + p.drawdownPct, 0) / negs.length
        : 0;
    return {
      maxDd: maxDrawdownPct ?? deepest,
      avgDd: avgDrawdownPct ?? meanNeg,
    };
  }, [avgDrawdownPct, chartPoints, maxDrawdownPct]);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Activity
              className="h-4 w-4 text-destructive"
              aria-hidden="true"
            />
            <CardTitle>Underwater Drawdown</CardTitle>
          </div>
          <CardDescription>
            Peak-to-trough decline across the equity curve.
          </CardDescription>
        </div>
        <div className="flex flex-wrap gap-1.5 text-xs tabular-nums">
          <Badge variant="destructive">
            Max: {derived.maxDd !== null ? `${derived.maxDd.toFixed(2)}%` : "—"}
          </Badge>
          {derived.avgDd !== null && (
            <Badge variant="secondary">
              Avg: {derived.avgDd.toFixed(2)}%
            </Badge>
          )}
          {longestDdDays !== null && (
            <Badge variant="secondary">Longest: {longestDdDays}d</Badge>
          )}
        </div>
      </CardHeader>

      <CardContent>
        {chartPoints.length < 2 ? (
          <ChartEmptyState
            heightClassName="h-[250px]"
            title="No drawdown series"
            description="At least 2 equity points are required to compute underwater drawdowns."
          />
        ) : (
          <div className="min-w-0 w-full">
            <ResponsiveContainer width="100%" height={250} minWidth={0}>
              <AreaChart
                data={chartPoints}
                margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
              >
                <defs>
                  <linearGradient
                    id={`dd-grad-${gradId}`}
                    x1="0"
                    y1="0"
                    x2="0"
                    y2="1"
                  >
                    <stop
                      offset="0%"
                      stopColor={CHART_COLORS.crimsonDeep}
                      stopOpacity={0.04}
                    />
                    <stop
                      offset="100%"
                      stopColor={CHART_COLORS.crimsonDeep}
                      stopOpacity={0.38}
                    />
                  </linearGradient>
                </defs>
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
                  minTickGap={40}
                  tickFormatter={(v) => chartPoints[Number(v)]?.label ?? ""}
                />
                <YAxis
                  domain={["dataMin", 0]}
                  tick={AXIS_TICK_STYLE}
                  tickLine={false}
                  axisLine={false}
                  width={58}
                  tickFormatter={(v) => `${Number(v).toFixed(1)}%`}
                />
                <ReferenceLine y={0} stroke={CHART_COLORS.reference} />
                {derived.avgDd !== null && derived.avgDd < 0 && (
                  <ReferenceLine
                    y={derived.avgDd}
                    stroke={CHART_COLORS.amber}
                    strokeDasharray="4 4"
                  />
                )}
                <Tooltip
                  cursor={{
                    stroke: "rgba(248, 113, 113, 0.35)",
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
                            label: "Drawdown",
                            value: `${pt.drawdownPct.toFixed(2)}%`,
                            color: CHART_COLORS.crimsonDeep,
                            tone: pt.drawdownPct < 0 ? "negative" : "neutral",
                          },
                          {
                            label: "Total Return",
                            value: `${pt.returnPct >= 0 ? "+" : ""}${pt.returnPct.toFixed(2)}%`,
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
                <Area
                  type="monotone"
                  dataKey="drawdownPct"
                  name="Drawdown %"
                  stroke={CHART_COLORS.crimson}
                  strokeWidth={1.75}
                  fill={`url(#dd-grad-${gradId})`}
                  baseValue={0}
                  dot={false}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

interface WorstDrawdownsCardProps {
  episodes: DrawdownEpisode[];
  maxRows?: number;
  title?: string;
}

export function WorstDrawdownsCard({
  episodes,
  maxRows,
  title = "Worst Drawdown Periods",
}: WorstDrawdownsCardProps) {
  const [expanded, setExpanded] = useState(false);

  const visible = useMemo(() => {
    if (!maxRows || expanded) return episodes;
    return episodes.slice(0, maxRows);
  }, [episodes, expanded, maxRows]);

  const maxAbsDd = useMemo(() => {
    if (episodes.length === 0) return 1;
    return Math.max(1e-6, ...episodes.map((e) => Math.abs(e.drawdownPct)));
  }, [episodes]);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <ShieldAlert
              className="h-4 w-4 text-destructive"
              aria-hidden="true"
            />
            <CardTitle>{title}</CardTitle>
          </div>
          <CardDescription>
            Deepest peak-to-trough drawdown episodes ordered by severity.
          </CardDescription>
        </div>
        {maxRows != null && episodes.length > maxRows && (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => setExpanded((prev) => !prev)}
          >
            {expanded ? (
              <>
                <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                Show top {maxRows}
              </>
            ) : (
              <>
                <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                Show all {episodes.length}
              </>
            )}
          </Button>
        )}
      </CardHeader>

      <CardContent>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>#</TableHead>
              <TableHead>Started</TableHead>
              <TableHead>Recovered</TableHead>
              <TableHead>Duration</TableHead>
              <TableHead>Depth</TableHead>
              <TableHead className="w-[180px]">Severity</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {visible.length === 0 ? (
              <TableEmpty colSpan={6}>
                No drawdown episodes were recorded during this simulation.
              </TableEmpty>
            ) : (
              visible.map((ep, idx) => {
                const widthPct = Math.min(
                  100,
                  Math.max(4, (Math.abs(ep.drawdownPct) / maxAbsDd) * 100),
                );
                return (
                  <TableRow key={`${ep.started}-${ep.recovered}-${idx}`}>
                    <TableCell className="tabular-nums text-muted-foreground">
                      {idx + 1}
                    </TableCell>
                    <TableCell className="data-cell whitespace-nowrap tabular-nums">
                      {ep.started}
                    </TableCell>
                    <TableCell className="data-cell whitespace-nowrap tabular-nums">
                      {ep.isOngoing ? (
                        <Badge variant="pending">Ongoing</Badge>
                      ) : (
                        ep.recovered
                      )}
                    </TableCell>
                    <TableCell className="tabular-nums text-muted-foreground">
                      {ep.days} {ep.days === 1 ? "day" : "days"}
                    </TableCell>
                    <TableCell
                      className={cn(
                        "data-cell font-semibold tabular-nums",
                        ep.drawdownPct < 0
                          ? "text-destructive"
                          : "text-foreground",
                      )}
                    >
                      {ep.drawdownPct.toFixed(2)}%
                    </TableCell>
                    <TableCell>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-destructive/70 to-destructive"
                          style={{ width: `${widthPct}%` }}
                        />
                      </div>
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
