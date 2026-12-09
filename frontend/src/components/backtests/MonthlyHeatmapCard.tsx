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
import { CalendarDays } from "lucide-react";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  formatSignedPercent,
  MONTH_LABELS,
  type MonthlyHeatmapResult,
} from "@/lib/backtest-analytics";
import type { QuantStatsEoyRow } from "@/lib/quantstats-parser";
import { cn } from "@/lib/utils";
import {
  AXIS_TICK_STYLE,
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
} from "./ChartPrimitives";

interface MonthlyHeatmapCardProps {
  heatmap: MonthlyHeatmapResult;
  eoyReturns: QuantStatsEoyRow[];
}

function heatCellStyle(
  value: number | null,
  maxAbs: number,
): React.CSSProperties | undefined {
  if (value === null || Math.abs(value) < 1e-9) return undefined;
  const scale = maxAbs > 0 ? Math.min(1, Math.abs(value) / maxAbs) : 0.5;
  const alpha = 0.1 + scale * 0.34;
  return {
    backgroundColor:
      value > 0
        ? `rgba(34, 197, 94, ${alpha.toFixed(3)})`
        : `rgba(239, 68, 68, ${alpha.toFixed(3)})`,
  };
}

export function MonthlyHeatmapCard({
  heatmap,
  eoyReturns,
}: MonthlyHeatmapCardProps) {
  const maxScale = Math.max(1, heatmap.maxAbsReturn);
  const hasEoyChart = eoyReturns.some((r) => r.returnPct !== null);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <CalendarDays
              className="h-4 w-4 text-accent"
              aria-hidden="true"
            />
            <CardTitle>Monthly & Annual Returns</CardTitle>
          </div>
          <CardDescription>
            Compounded monthly return matrix (UTC) and end-of-year performance.
          </CardDescription>
        </div>

        <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
          <span>Loss</span>
          <div className="flex items-center gap-1" aria-hidden="true">
            <span className="h-3 w-3 rounded bg-destructive/40 border border-white/10" />
            <span className="h-3 w-3 rounded bg-destructive/20 border border-white/10" />
            <span className="h-3 w-3 rounded bg-white/[0.05] border border-white/10" />
            <span className="h-3 w-3 rounded bg-success/20 border border-white/10" />
            <span className="h-3 w-3 rounded bg-success/40 border border-white/10" />
          </div>
          <span>Gain</span>
        </div>
      </CardHeader>

      <CardContent className="space-y-6">
        {heatmap.years.length === 0 ? (
          <ChartEmptyState
            heightClassName="h-[180px]"
            title="No monthly return matrix"
            description="At least 2 equity points with valid UTC timestamps are required to build the calendar heatmap."
          />
        ) : (
          <div className="overflow-x-auto rounded-xl border border-white/[0.08] bg-white/[0.02]">
            <table className="w-full min-w-[760px] border-collapse text-xs tabular-nums">
              <thead>
                <tr className="border-b border-white/[0.08] bg-white/[0.04] text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                  <th className="px-3 py-2.5 text-left">Year</th>
                  {MONTH_LABELS.map((mon) => (
                    <th key={mon} className="px-2 py-2.5 text-center">
                      {mon}
                    </th>
                  ))}
                  <th className="border-l border-white/[0.08] px-3 py-2.5 text-right">
                    YTD
                  </th>
                </tr>
              </thead>
              <tbody>
                {heatmap.years.map((row) => (
                  <tr
                    key={row.year}
                    className="border-b border-white/[0.05] last:border-b-0"
                  >
                    <td className="px-3 py-2.5 font-mono font-semibold text-foreground">
                      {row.year}
                    </td>
                    {row.months.map((val, monthIdx) => (
                      <td key={monthIdx} className="p-1">
                        <div
                          style={heatCellStyle(val, maxScale)}
                          className={cn(
                            "flex h-8 items-center justify-center rounded-md border border-white/[0.05] px-1.5 font-mono text-[11px] font-medium transition-all hover:border-white/25",
                            val === null
                              ? "bg-transparent border-transparent text-muted-foreground/35"
                              : val > 0
                                ? "text-success"
                                : val < 0
                                  ? "text-destructive"
                                  : "bg-white/[0.04] text-muted-foreground",
                          )}
                        >
                          {val === null ? "—" : formatSignedPercent(val, 2)}
                        </div>
                      </td>
                    ))}
                    <td className="border-l border-white/[0.08] p-1">
                      <div
                        style={heatCellStyle(row.ytdPct, maxScale)}
                        className={cn(
                          "flex h-8 items-center justify-end rounded-md border border-white/[0.08] px-2.5 font-mono text-xs font-semibold",
                          row.ytdPct === null
                            ? "text-muted-foreground/40"
                            : row.ytdPct > 0
                              ? "text-success"
                              : row.ytdPct < 0
                                ? "text-destructive"
                                : "bg-white/[0.04] text-foreground",
                        )}
                      >
                        {row.ytdPct === null
                          ? "—"
                          : formatSignedPercent(row.ytdPct, 2)}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {hasEoyChart && (
          <div className="rounded-xl border border-white/[0.08] bg-white/[0.02] p-4">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <p className="field-label">EOY Returns & Cumulative Growth</p>
              <div className="flex items-center gap-4 text-[11px] text-muted-foreground">
                <span className="flex items-center gap-1.5">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: CHART_COLORS.emerald }}
                    aria-hidden="true"
                  />
                  Annual Return %
                </span>
                <span className="flex items-center gap-1.5">
                  <span
                    className="h-2 w-2 rounded-full"
                    style={{ backgroundColor: CHART_COLORS.cyan }}
                    aria-hidden="true"
                  />
                  Cumulative %
                </span>
              </div>
            </div>

            <div className="min-w-0 w-full">
              <ResponsiveContainer width="100%" height={220} minWidth={0}>
                <BarChart
                  data={eoyReturns}
                  margin={{ top: 8, right: 12, left: 0, bottom: 4 }}
                >
                  <CartesianGrid
                    stroke={CHART_COLORS.grid}
                    strokeDasharray="3 3"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="year"
                    tick={AXIS_TICK_STYLE}
                    tickLine={false}
                    axisLine={{ stroke: CHART_COLORS.grid }}
                  />
                  <YAxis
                    tick={AXIS_TICK_STYLE}
                    tickLine={false}
                    axisLine={false}
                    width={56}
                    tickFormatter={(v) => `${Number(v).toFixed(1)}%`}
                  />
                  <ReferenceLine y={0} stroke={CHART_COLORS.reference} />
                  <Tooltip
                    cursor={{ fill: "rgba(255,255,255,0.05)" }}
                    content={(tp) => {
                      const row = tp.payload?.[0]?.payload as
                        | QuantStatsEoyRow
                        | undefined;
                      if (!tp.active || !row) return null;
                      return (
                        <ChartTooltipBox
                          title={`Year ${row.year}`}
                          rows={[
                            {
                              label: "Annual Return",
                              value: formatSignedPercent(row.returnPct, 2),
                              color:
                                (row.returnPct ?? 0) >= 0
                                  ? CHART_COLORS.emerald
                                  : CHART_COLORS.crimsonDeep,
                              tone:
                                (row.returnPct ?? 0) > 0
                                  ? "positive"
                                  : (row.returnPct ?? 0) < 0
                                    ? "negative"
                                    : "neutral",
                            },
                            {
                              label: "Cumulative Return",
                              value: formatSignedPercent(row.cumulativePct, 2),
                              color: CHART_COLORS.cyan,
                              tone:
                                (row.cumulativePct ?? 0) > 0
                                  ? "positive"
                                  : (row.cumulativePct ?? 0) < 0
                                    ? "negative"
                                    : "neutral",
                            },
                          ]}
                        />
                      );
                    }}
                  />
                  <Bar
                    dataKey="returnPct"
                    name="Annual Return"
                    maxBarSize={40}
                    radius={[4, 4, 0, 0]}
                    isAnimationActive={false}
                  >
                    {eoyReturns.map((row) => (
                      <Cell
                        key={row.year}
                        fill={
                          (row.returnPct ?? 0) >= 0
                            ? CHART_COLORS.emerald
                            : CHART_COLORS.crimsonDeep
                        }
                        fillOpacity={0.85}
                      />
                    ))}
                  </Bar>
                  <Bar
                    dataKey="cumulativePct"
                    name="Cumulative Return"
                    fill={CHART_COLORS.cyan}
                    fillOpacity={0.68}
                    maxBarSize={40}
                    radius={[4, 4, 0, 0]}
                    isAnimationActive={false}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
