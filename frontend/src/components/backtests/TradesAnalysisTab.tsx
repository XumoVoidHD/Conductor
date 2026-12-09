import { useId, useMemo, useState } from "react";
import {
  Area,
  AreaChart,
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
import { FileSpreadsheet } from "lucide-react";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { BacktestFill, BacktestTrade } from "@/lib/api";
import {
  formatDuration,
  formatNumber,
  formatSignedCurrency,
  formatSignedPercent,
  formatUtcTimestamp,
  type TradeAnalytics,
  type TradeSeriesPoint,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";
import {
  AXIS_TICK_STYLE,
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
} from "./ChartPrimitives";

interface TradesAnalysisTabProps {
  jobId: string;
  trades: BacktestTrade[];
  fills: BacktestFill[];
  analytics: TradeAnalytics;
  currency: string;
  onExportCsv: () => void;
}

type TradeFilter = "all" | "winners" | "losers" | "long" | "short";
type FillFilter = "all" | "buy" | "sell";

export function TradesAnalysisTab({
  jobId,
  trades,
  fills,
  analytics,
  currency,
  onExportCsv,
}: TradesAnalysisTabProps) {
  const gradId = useId().replace(/:/g, "");
  const [tradeFilter, setTradeFilter] = useState<TradeFilter>("all");
  const [fillFilter, setFillFilter] = useState<FillFilter>("all");

  const filteredTrades = useMemo(() => {
    return trades.filter((t) => {
      const side = String(t.side || "").toUpperCase();
      const pnl = t.realized_pnl;
      if (tradeFilter === "winners") return pnl != null && pnl > 0;
      if (tradeFilter === "losers") return pnl != null && pnl < 0;
      if (tradeFilter === "long") return side === "LONG";
      if (tradeFilter === "short") return side === "SHORT";
      return true;
    });
  }, [tradeFilter, trades]);

  const filteredFills = useMemo(() => {
    return fills.filter((f) => {
      const side = String(f.side || "").toUpperCase();
      if (fillFilter === "buy") return side === "BUY";
      if (fillFilter === "sell") return side === "SELL";
      return true;
    });
  }, [fillFilter, fills]);

  const seriesPositive = analytics.netRealizedPnl >= 0;
  const cumStroke = seriesPositive
    ? CHART_COLORS.emerald
    : CHART_COLORS.crimson;
  const longRatioPct =
    analytics.totalTrades > 0
      ? (analytics.longStats.count / analytics.totalTrades) * 100
      : 50;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="stat-glass">
          <p className="field-label">Win Rate & W/L</p>
          <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
            {analytics.winRatePct !== null
              ? `${analytics.winRatePct.toFixed(1)}%`
              : "—"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground tabular-nums">
            {analytics.winners}W / {analytics.losers}L
            {analytics.breakeven > 0 ? ` / ${analytics.breakeven}BE` : ""}
          </p>
        </div>

        <div className="stat-glass">
          <p className="field-label">Profit Factor & Payoff</p>
          <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
            {analytics.profitFactor !== null
              ? analytics.profitFactor.toFixed(2)
              : "—"}
          </p>
          <p className="mt-1 text-xs text-muted-foreground tabular-nums">
            Payoff Ratio:{" "}
            {analytics.payoffRatio !== null
              ? analytics.payoffRatio.toFixed(2)
              : "—"}
          </p>
        </div>

        <div className="stat-glass">
          <p className="field-label">Expectancy & Avg Win/Loss</p>
          <p
            className={cn(
              "mt-2 text-lg font-semibold tabular-nums",
              analytics.expectancy != null && analytics.expectancy > 0
                ? "text-success"
                : analytics.expectancy != null && analytics.expectancy < 0
                  ? "text-destructive"
                  : "text-foreground",
            )}
          >
            {formatSignedCurrency(analytics.expectancy, currency)}
          </p>
          <p className="mt-1 text-xs text-muted-foreground tabular-nums">
            +{formatNumber(analytics.avgWin, 2)} /{" "}
            {analytics.avgLoss !== null ? formatNumber(analytics.avgLoss, 2) : "—"}
          </p>
        </div>

        <div className="stat-glass">
          <p className="field-label">Streaks & Avg Hold</p>
          <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
            <span className="text-success">{analytics.maxWinStreak}W</span>
            <span className="mx-1.5 text-muted-foreground">/</span>
            <span className="text-destructive">{analytics.maxLossStreak}L</span>
          </p>
          <p className="mt-1 text-xs text-muted-foreground tabular-nums">
            Avg Hold: {formatDuration(analytics.avgDurationSeconds)} · Fees:{" "}
            {formatNumber(analytics.totalCommissions, 2)} {currency}
          </p>
        </div>
      </div>

      {analytics.totalTrades > 0 && (
        <Card>
          <CardContent className="space-y-4 pt-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <p className="field-label">Long vs Short Exposure & Outcome</p>
                <p className="text-xs text-muted-foreground tabular-nums">
                  Best trade:{" "}
                  <span className="font-mono text-success">
                    {formatSignedCurrency(analytics.bestTradePnl, currency)}
                  </span>{" "}
                  · Worst trade:{" "}
                  <span className="font-mono text-destructive">
                    {formatSignedCurrency(analytics.worstTradePnl, currency)}
                  </span>
                </p>
              </div>
              <div className="flex flex-wrap gap-3 text-xs tabular-nums">
                <div className="rounded-lg border border-success/25 bg-success/10 px-3 py-1.5">
                  <span className="font-semibold text-success">LONG</span>{" "}
                  <span className="text-foreground">
                    {analytics.longStats.count}
                  </span>{" "}
                  <span className="text-muted-foreground">
                    (
                    {analytics.longStats.winRatePct !== null
                      ? `${analytics.longStats.winRatePct.toFixed(0)}% WR · `
                      : ""}
                    {formatSignedCurrency(analytics.longStats.netPnl, currency)})
                  </span>
                </div>
                <div className="rounded-lg border border-destructive/25 bg-destructive/10 px-3 py-1.5">
                  <span className="font-semibold text-destructive">SHORT</span>{" "}
                  <span className="text-foreground">
                    {analytics.shortStats.count}
                  </span>{" "}
                  <span className="text-muted-foreground">
                    (
                    {analytics.shortStats.winRatePct !== null
                      ? `${analytics.shortStats.winRatePct.toFixed(0)}% WR · `
                      : ""}
                    {formatSignedCurrency(
                      analytics.shortStats.netPnl,
                      currency,
                    )}
                    )
                  </span>
                </div>
              </div>
            </div>

            <div className="flex h-2 w-full overflow-hidden rounded-full bg-white/[0.06]">
              <div
                className="bg-success/80 transition-all"
                style={{ width: `${longRatioPct}%` }}
                title={`Long: ${analytics.longStats.count}`}
              />
              <div
                className="bg-destructive/80 transition-all"
                style={{ width: `${100 - longRatioPct}%` }}
                title={`Short: ${analytics.shortStats.count}`}
              />
            </div>
          </CardContent>
        </Card>
      )}

      {analytics.tradeSeries.length > 0 && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                Cumulative Realized PnL
              </CardTitle>
              <CardDescription>
                Progression of realized trade PnL across closed positions.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="min-w-0 w-full">
                <ResponsiveContainer width="100%" height={250} minWidth={0}>
                  <AreaChart
                    data={analytics.tradeSeries}
                    margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
                  >
                    <defs>
                      <linearGradient
                        id={`tr-cum-${gradId}`}
                        x1="0"
                        y1="0"
                        x2="0"
                        y2="1"
                      >
                        <stop
                          offset="0%"
                          stopColor={cumStroke}
                          stopOpacity={0.32}
                        />
                        <stop
                          offset="95%"
                          stopColor={cumStroke}
                          stopOpacity={0.02}
                        />
                      </linearGradient>
                    </defs>
                    <CartesianGrid
                      stroke={CHART_COLORS.grid}
                      strokeDasharray="3 3"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="label"
                      tick={AXIS_TICK_STYLE}
                      tickLine={false}
                      axisLine={{ stroke: CHART_COLORS.grid }}
                      minTickGap={24}
                    />
                    <YAxis
                      tick={AXIS_TICK_STYLE}
                      tickLine={false}
                      axisLine={false}
                      width={60}
                      tickFormatter={(v) => formatNumber(Number(v), 1)}
                    />
                    <ReferenceLine y={0} stroke={CHART_COLORS.reference} />
                    <Tooltip
                      cursor={{
                        stroke: "rgba(255,255,255,0.22)",
                        strokeWidth: 1,
                      }}
                      content={(tp) => {
                        const pt = tp.payload?.[0]?.payload as
                          | TradeSeriesPoint
                          | undefined;
                        if (!tp.active || !pt) return null;
                        return (
                          <ChartTooltipBox
                            title={`Trade ${pt.label} · ${pt.side} · ${pt.closedAt}`}
                            rows={[
                              {
                                label: "Cumulative PnL",
                                value: formatSignedCurrency(
                                  pt.cumulativePnl,
                                  currency,
                                ),
                                color: cumStroke,
                                tone:
                                  pt.cumulativePnl > 0
                                    ? "positive"
                                    : pt.cumulativePnl < 0
                                      ? "negative"
                                      : "neutral",
                              },
                              {
                                label: "Trade PnL",
                                value: formatSignedCurrency(pt.pnl, currency),
                                tone:
                                  pt.pnl > 0
                                    ? "positive"
                                    : pt.pnl < 0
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
                      dataKey="cumulativePnl"
                      stroke={cumStroke}
                      strokeWidth={2}
                      fill={`url(#tr-cum-${gradId})`}
                      dot={false}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Per-Trade Realized PnL</CardTitle>
              <CardDescription>
                Profit and loss distribution across individual closed trades.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <div className="min-w-0 w-full">
                <ResponsiveContainer width="100%" height={250} minWidth={0}>
                  <BarChart
                    data={analytics.tradeSeries}
                    margin={{ top: 10, right: 12, left: 0, bottom: 4 }}
                  >
                    <CartesianGrid
                      stroke={CHART_COLORS.grid}
                      strokeDasharray="3 3"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="label"
                      tick={AXIS_TICK_STYLE}
                      tickLine={false}
                      axisLine={{ stroke: CHART_COLORS.grid }}
                      minTickGap={24}
                    />
                    <YAxis
                      tick={AXIS_TICK_STYLE}
                      tickLine={false}
                      axisLine={false}
                      width={60}
                      tickFormatter={(v) => formatNumber(Number(v), 1)}
                    />
                    <ReferenceLine y={0} stroke={CHART_COLORS.reference} />
                    <Tooltip
                      cursor={{ fill: "rgba(255,255,255,0.05)" }}
                      content={(tp) => {
                        const pt = tp.payload?.[0]?.payload as
                          | TradeSeriesPoint
                          | undefined;
                        if (!tp.active || !pt) return null;
                        return (
                          <ChartTooltipBox
                            title={`Trade ${pt.label} · ${pt.side}`}
                            rows={[
                              {
                                label: "Realized PnL",
                                value: formatSignedCurrency(pt.pnl, currency),
                                color:
                                  pt.pnl >= 0
                                    ? CHART_COLORS.emerald
                                    : CHART_COLORS.crimsonDeep,
                                tone:
                                  pt.pnl > 0
                                    ? "positive"
                                    : pt.pnl < 0
                                      ? "negative"
                                      : "neutral",
                              },
                              ...(pt.returnPct !== null
                                ? [
                                    {
                                      label: "Return",
                                      value: formatSignedPercent(
                                        pt.returnPct,
                                        3,
                                      ),
                                      tone: (pt.returnPct > 0
                                        ? "positive"
                                        : pt.returnPct < 0
                                          ? "negative"
                                          : "neutral") as
                                        | "positive"
                                        | "negative"
                                        | "neutral",
                                    },
                                  ]
                                : []),
                            ]}
                          />
                        );
                      }}
                    />
                    <Bar
                      dataKey="pnl"
                      maxBarSize={24}
                      radius={[4, 4, 0, 0]}
                      isAnimationActive={false}
                    >
                      {analytics.tradeSeries.map((pt) => (
                        <Cell
                          key={pt.tradeNum}
                          fill={
                            pt.pnl >= 0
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
            </CardContent>
          </Card>
        </div>
      )}

      {analytics.tradeSeries.length === 0 && trades.length === 0 && (
        <ChartEmptyState
          heightClassName="h-[180px]"
          title="No trades executed"
          description="This backtest produced zero positions. Check strategy signals or date window parameters."
        />
      )}

      <Card id="all-trades">
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <CardTitle>Trade & Order Ledger</CardTitle>
            <div className="flex flex-wrap gap-2 text-xs tabular-nums">
              <Badge variant="secondary">Total: {analytics.totalTrades}</Badge>
              <Badge variant="running">Winners: {analytics.winners}</Badge>
              <Badge variant="destructive">Losers: {analytics.losers}</Badge>
              <Badge variant="secondary">
                Realized PnL:{" "}
                {formatSignedCurrency(analytics.netRealizedPnl, currency)}
              </Badge>
              <Badge variant="secondary">
                Fees: {formatNumber(analytics.totalCommissions, 4)} {currency}
              </Badge>
            </div>
          </div>
          {trades.length > 0 && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={onExportCsv}
            >
              <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
              Export CSV
            </Button>
          )}
        </CardHeader>

        <CardContent>
          <Tabs key={jobId} defaultValue="trades">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <TabsList>
                <TabsTrigger value="trades">
                  Trades ({trades.length})
                </TabsTrigger>
                <TabsTrigger value="fills">
                  Order Fills ({fills.length})
                </TabsTrigger>
              </TabsList>
            </div>

            <TabsContent value="trades" className="space-y-4">
              {trades.length > 0 && (
                <div
                  className="flex flex-wrap gap-1.5"
                  role="group"
                  aria-label="Filter trades"
                >
                  {(
                    [
                      ["all", `All (${trades.length})`],
                      ["winners", `Winners (${analytics.winners})`],
                      ["losers", `Losers (${analytics.losers})`],
                      ["long", `Long (${analytics.longStats.count})`],
                      ["short", `Short (${analytics.shortStats.count})`],
                    ] as const
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      type="button"
                      aria-pressed={tradeFilter === val}
                      onClick={() => setTradeFilter(val)}
                      className={cn(
                        "rounded-full border px-3 py-1 text-xs font-medium transition-all cursor-pointer",
                        tradeFilter === val
                          ? "border-accent/40 bg-accent/15 text-accent"
                          : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}

              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>#</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Opened (UTC)</TableHead>
                    <TableHead>Closed (UTC)</TableHead>
                    <TableHead>Duration</TableHead>
                    <TableHead>Qty</TableHead>
                    <TableHead>Entry Price</TableHead>
                    <TableHead>Exit Price</TableHead>
                    <TableHead>Commissions</TableHead>
                    <TableHead>Realized PnL</TableHead>
                    <TableHead>Return %</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredTrades.length === 0 ? (
                    <TableEmpty colSpan={12}>
                      {trades.length === 0
                        ? "No trades were executed during this backtest."
                        : "No trades match the selected filter."}
                    </TableEmpty>
                  ) : (
                    filteredTrades.map((trade, index) => {
                      const isLong = trade.side.toUpperCase() === "LONG";
                      const isShort = trade.side.toUpperCase() === "SHORT";
                      const pnl = trade.realized_pnl;
                      const retPct =
                        trade.realized_return != null
                          ? trade.realized_return * 100
                          : null;
                      return (
                        <TableRow
                          key={trade.position_id ?? `trade-${index}`}
                        >
                          <TableCell className="tabular-nums text-muted-foreground">
                            {index + 1}
                          </TableCell>
                          <TableCell>
                            <span
                              className={cn(
                                "font-semibold",
                                isLong && "text-success",
                                isShort && "text-destructive",
                              )}
                            >
                              {trade.side}
                            </span>
                          </TableCell>
                          <TableCell>
                            <Badge
                              variant={
                                trade.status === "CLOSED"
                                  ? "secondary"
                                  : "pending"
                              }
                            >
                              {trade.status}
                            </Badge>
                          </TableCell>
                          <TableCell className="data-cell whitespace-nowrap tabular-nums">
                            {formatUtcTimestamp(trade.opened_at)}
                          </TableCell>
                          <TableCell className="data-cell whitespace-nowrap tabular-nums">
                            {formatUtcTimestamp(trade.closed_at)}
                          </TableCell>
                          <TableCell className="tabular-nums">
                            {formatDuration(trade.duration_seconds)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(trade.quantity, 6)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(trade.avg_px_open, 4)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(trade.avg_px_close, 4)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(trade.commissions, 4)}
                          </TableCell>
                          <TableCell
                            className={cn(
                              "data-cell font-medium tabular-nums whitespace-nowrap",
                              pnl != null && pnl > 0 && "text-success",
                              pnl != null && pnl < 0 && "text-destructive",
                            )}
                          >
                            {formatSignedCurrency(pnl, currency)}
                          </TableCell>
                          <TableCell
                            className={cn(
                              "data-cell font-medium tabular-nums whitespace-nowrap",
                              retPct != null && retPct > 0 && "text-success",
                              retPct != null && retPct < 0 && "text-destructive",
                            )}
                          >
                            {formatSignedPercent(retPct, 3)}
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="fills" className="space-y-4">
              {fills.length > 0 && (
                <div
                  className="flex flex-wrap gap-1.5"
                  role="group"
                  aria-label="Filter order fills"
                >
                  {(
                    [
                      ["all", `All (${fills.length})`],
                      ["buy", "BUY"],
                      ["sell", "SELL"],
                    ] as const
                  ).map(([val, label]) => (
                    <button
                      key={val}
                      type="button"
                      aria-pressed={fillFilter === val}
                      onClick={() => setFillFilter(val)}
                      className={cn(
                        "rounded-full border px-3 py-1 text-xs font-medium transition-all cursor-pointer",
                        fillFilter === val
                          ? "border-accent/40 bg-accent/15 text-accent"
                          : "border-white/10 bg-white/[0.04] text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}

              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>#</TableHead>
                    <TableHead>Time (UTC)</TableHead>
                    <TableHead>Order ID</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Filled Qty</TableHead>
                    <TableHead>Avg Price</TableHead>
                    <TableHead>Commission</TableHead>
                    <TableHead>Liquidity</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {filteredFills.length === 0 ? (
                    <TableEmpty colSpan={10}>
                      {fills.length === 0
                        ? "No order fills were recorded during this backtest."
                        : "No order fills match the selected filter."}
                    </TableEmpty>
                  ) : (
                    filteredFills.map((fill, index) => {
                      const side = String(fill.side || "").toUpperCase();
                      return (
                        <TableRow
                          key={fill.client_order_id ?? `fill-${index}`}
                        >
                          <TableCell className="tabular-nums text-muted-foreground">
                            {index + 1}
                          </TableCell>
                          <TableCell className="data-cell whitespace-nowrap tabular-nums">
                            {formatUtcTimestamp(fill.timestamp)}
                          </TableCell>
                          <TableCell className="data-cell whitespace-nowrap">
                            {fill.client_order_id || fill.venue_order_id || "—"}
                          </TableCell>
                          <TableCell>
                            <span
                              className={cn(
                                "font-semibold",
                                side === "BUY" && "text-success",
                                side === "SELL" && "text-destructive",
                              )}
                            >
                              {fill.side || "—"}
                            </span>
                          </TableCell>
                          <TableCell>{fill.order_type || "—"}</TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(fill.filled_qty ?? fill.quantity, 6)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(fill.avg_px, 4)}
                          </TableCell>
                          <TableCell className="data-cell tabular-nums">
                            {formatNumber(fill.commissions, 4)}
                          </TableCell>
                          <TableCell>{fill.liquidity_side || "—"}</TableCell>
                          <TableCell>
                            <Badge variant="secondary">
                              {fill.status || "—"}
                            </Badge>
                          </TableCell>
                        </TableRow>
                      );
                    })
                  )}
                </TableBody>
              </Table>
            </TabsContent>
          </Tabs>
        </CardContent>
      </Card>
    </div>
  );
}
