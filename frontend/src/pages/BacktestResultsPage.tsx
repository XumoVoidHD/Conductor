import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDownToLine,
  ArrowLeft,
  ArrowRight,
  FileCode2,
  FileSpreadsheet,
  Info,
  ListOrdered,
  Loader2,
  Sparkles,
} from "lucide-react";
import {
  UnderwaterDrawdownCard,
  WorstDrawdownsCard,
} from "@/components/backtests/DrawdownSection";
import { EquityPerformanceCard } from "@/components/backtests/EquityPerformanceCard";
import { MetricsBreakdownTab } from "@/components/backtests/MetricsBreakdownTab";
import { MonthlyHeatmapCard } from "@/components/backtests/MonthlyHeatmapCard";
import { RawQuantStatsDialog } from "@/components/backtests/RawQuantStatsDialog";
import {
  PeriodReturnsCard,
  ReturnDistributionCard,
} from "@/components/backtests/ReturnsAnalysisSection";
import { RollingMetricsCard } from "@/components/backtests/RollingMetricsCard";
import { TradesAnalysisTab } from "@/components/backtests/TradesAnalysisTab";
import { AppShell } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  api,
  type BacktestReportResponse,
  type BacktestTrade,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  buildMetricCategories,
  computeEoyReturns,
  computeMonthlyHeatmap,
  computePeriodReturns,
  computeReturnDistribution,
  computeTradeAnalytics,
  computeWorstDrawdowns,
  downsampleEquityCurve,
  finiteNum,
  formatNumber,
  formatShortDate,
  formatSignedCurrency,
  formatSignedPercent,
  formatUtcTimestamp,
} from "@/lib/backtest-analytics";
import { parseQuantStatsHtml } from "@/lib/quantstats-parser";
import { cn } from "@/lib/utils";

type ResultsTab = "overview" | "risk" | "metrics" | "trades";

function StatusBadge({ status }: { status?: string }) {
  const normalized = String(status || "").toLowerCase();
  const variant =
    normalized === "completed" ||
    normalized === "succeeded" ||
    normalized === "done"
      ? "running"
      : normalized === "failed" ||
          normalized === "error" ||
          normalized === "cancelled"
        ? "destructive"
        : normalized === "running" ||
            normalized === "queued" ||
            normalized === "pending" ||
            normalized === "starting"
          ? "pending"
          : "stopped";
  return <Badge variant={variant}>{status || "—"}</Badge>;
}

function downloadBlob(content: string, filename: string, mimeType: string) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

function csvCell(value: unknown): string {
  const text = value == null ? "" : String(value);
  if (/[",\n\r]/.test(text)) {
    return `"${text.replace(/"/g, '""')}"`;
  }
  return text;
}

function exportTradesCsv(trades: BacktestTrade[], filename: string) {
  const headers = [
    "position_id",
    "instrument_id",
    "side",
    "status",
    "opened_at",
    "closed_at",
    "duration_seconds",
    "quantity",
    "avg_px_open",
    "avg_px_close",
    "commissions",
    "realized_pnl",
    "realized_return",
    "opening_order_id",
    "closing_order_id",
  ];
  const rows = trades.map((t) =>
    [
      t.position_id,
      t.instrument_id,
      t.side,
      t.status,
      t.opened_at,
      t.closed_at,
      t.duration_seconds,
      t.quantity,
      t.avg_px_open,
      t.avg_px_close,
      t.commissions,
      t.realized_pnl,
      t.realized_return,
      t.opening_order_id,
      t.closing_order_id,
    ]
      .map(csvCell)
      .join(","),
  );
  downloadBlob(
    [headers.join(","), ...rows].join("\n"),
    filename,
    "text/csv;charset=utf-8",
  );
}

export function BacktestResultsPage() {
  const { id } = useParams<{ id: string }>();
  const jobId = id?.trim() ?? "";
  const { user, logout } = useAuth();

  const [activeTab, setActiveTab] = useState<ResultsTab>("overview");
  const [rawDialogOpen, setRawDialogOpen] = useState(false);

  useEffect(() => {
    setActiveTab("overview");
    setRawDialogOpen(false);
  }, [jobId]);

  const reportQuery = useQuery({
    queryKey: ["backtest-report", user?.id, jobId],
    queryFn: () =>
      api<BacktestReportResponse>(
        `/api/v1/backtests/${encodeURIComponent(jobId)}/report`,
      ),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.job?.status?.toLowerCase();
      return status === "queued" || status === "running" ? 2500 : false;
    },
  });

  const data = reportQuery.data;
  const job = data?.job;

  useEffect(() => {
    const prevTitle = document.title;
    if (job) {
      document.title = `${job.strategy_name || job.strategy_slug} (${job.symbol}) — Backtest Results · Conductor`;
    } else {
      document.title = "Backtest Results · Conductor";
    }
    return () => {
      document.title = prevTitle;
    };
  }, [job]);

  const metrics = data?.metrics ?? {};
  const summary = job?.result_summary ?? {};
  const trades = data?.trades ?? [];
  const fills = data?.fills ?? [];
  const equityCurve = data?.equity_curve ?? [];

  const parsedSheet = useMemo(
    () => parseQuantStatsHtml(data?.quantstats_html),
    [data?.quantstats_html],
  );

  const chartPoints = useMemo(
    () => downsampleEquityCurve(equityCurve, Math.max(equityCurve.length, 8)),
    [equityCurve],
  );
  const periodReturns = useMemo(
    () => computePeriodReturns(equityCurve),
    [equityCurve],
  );
  const distribution = useMemo(
    () => computeReturnDistribution(periodReturns.points, 20),
    [periodReturns.points],
  );
  const monthlyHeatmap = useMemo(
    () => computeMonthlyHeatmap(equityCurve),
    [equityCurve],
  );
  const eoyReturns = useMemo(
    () => computeEoyReturns(parsedSheet, equityCurve),
    [parsedSheet, equityCurve],
  );
  const worstDrawdowns = useMemo(
    () => computeWorstDrawdowns(parsedSheet, equityCurve),
    [parsedSheet, equityCurve],
  );
  const tradeStats = useMemo(
    () => computeTradeAnalytics(trades, fills, metrics),
    [trades, fills, metrics],
  );

  const currency = String(metrics.currency ?? summary.currency ?? "USDT");
  const metricCategories = useMemo(
    () => buildMetricCategories(parsedSheet, metrics, tradeStats, currency),
    [parsedSheet, metrics, tradeStats, currency],
  );

  const totalCategoryMetrics = useMemo(
    () => metricCategories.reduce((acc, g) => acc + g.items.length, 0),
    [metricCategories],
  );

  const initialBalance =
    finiteNum(metrics.initial_balance) ?? job?.initial_balance ?? 0;
  const endingEquity =
    finiteNum(metrics.ending_equity) ??
    finiteNum(summary.ending_equity) ??
    finiteNum(summary.ending_balance) ??
    initialBalance;
  const netPnl =
    finiteNum(metrics.net_pnl) ??
    finiteNum(summary.balance_change) ??
    endingEquity - initialBalance;
  const returnPct =
    finiteNum(metrics.return_pct) ??
    finiteNum(summary.return_pct) ??
    parsedSheet?.metricsByKey.cumulative_return?.numericValue ??
    (initialBalance > 0 ? (netPnl / initialBalance) * 100 : 0);

  const sheetMetricNum = (key: string): number | null => {
    const row = parsedSheet?.metricsByKey[key];
    return row && !row.isMissing ? row.numericValue : null;
  };
  const pctMetric = (sheetKey: string, ratioValue: unknown): number | null => {
    const fromSheet = sheetMetricNum(sheetKey);
    if (fromSheet !== null) return fromSheet;
    const r = finiteNum(ratioValue);
    return r !== null ? r * 100 : null;
  };

  const cagrPct = pctMetric("cagr", metrics.cagr);
  const sharpe = finiteNum(metrics.sharpe) ?? finiteNum(summary.sharpe) ?? sheetMetricNum("sharpe");
  const sortino = finiteNum(metrics.sortino) ?? sheetMetricNum("sortino");
  const calmar = finiteNum(metrics.calmar) ?? sheetMetricNum("calmar");
  const maxDrawdownPct =
    pctMetric("max_drawdown", metrics.max_drawdown ?? summary.max_drawdown);
  const avgDrawdownPct = sheetMetricNum("avg_drawdown");
  const longestDdDays = sheetMetricNum("longest_dd_days");
  const recoveryFactor = sheetMetricNum("recovery_factor");
  const volatilityPct = pctMetric("volatility_ann", metrics.volatility);
  const exposurePct = pctMetric("time_in_market", metrics.exposure);
  const profitFactor =
    finiteNum(metrics.profit_factor) ??
    sheetMetricNum("profit_factor") ??
    tradeStats.profitFactor;
  const skew = sheetMetricNum("skew");
  const kurtosis = sheetMetricNum("kurtosis");
  const dailyVarPct = sheetMetricNum("daily_value_at_risk");
  const cvarPct = sheetMetricNum("expected_shortfall_cvar");
  const periodsPerYear =
    finiteNum(metrics.periods_per_year) ?? parsedSheet?.periodsPerYear ?? null;

  const highlightItems = useMemo(() => {
    const preferredKeys = [
      "cagr",
      "prob_sharpe_ratio",
      "smart_sharpe",
      "omega",
      "calmar",
      "ulcer_index",
      "recovery_factor",
      "kelly_criterion",
      "daily_value_at_risk",
      "expected_shortfall_cvar",
      "tail_ratio",
      "best_day",
      "worst_day",
      "win_days",
    ];
    const flatByKey = new Map<
      string,
      { key: string; label: string; value: string; tone: "positive" | "negative" | "neutral" }
    >();
    for (const cat of metricCategories) {
      for (const item of cat.items) {
        if (!flatByKey.has(item.key)) {
          flatByKey.set(item.key, item);
        }
      }
    }
    const picks: Array<{
      key: string;
      label: string;
      value: string;
      tone: "positive" | "negative" | "neutral";
    }> = [];
    for (const k of preferredKeys) {
      const item = flatByKey.get(k);
      if (item) picks.push(item);
    }
    return picks.slice(0, 12);
  }, [metricCategories]);

  const baseFilePrefix = job
    ? `${job.strategy_slug || "backtest"}_${job.symbol}_${job.timeframe}`
    : `backtest_${jobId}`;

  const handleDownloadHtml = () => {
    if (!data?.quantstats_html) return;
    downloadBlob(
      data.quantstats_html,
      `${baseFilePrefix}_quantstats.html`,
      "text/html;charset=utf-8",
    );
  };

  if (!jobId) {
    return <Navigate to="/backtests" replace />;
  }

  const totalWinsLosses = tradeStats.winners + tradeStats.losers;
  const winBarPct =
    totalWinsLosses > 0 ? (tradeStats.winners / totalWinsLosses) * 100 : 0;

  return (
    <AppShell username={user?.username} redisOk={true} onLogout={logout}>
      <div className="space-y-6">
        <div className="glass flex flex-wrap items-center justify-between gap-4 px-6 py-5">
          <div className="space-y-2">
            <Link
              to="/backtests"
              className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Back to Backtests
            </Link>
            {job ? (
              <div className="flex flex-wrap items-center gap-3">
                <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
                  {job.strategy_name || job.strategy_slug}
                </h1>
                <code className="rounded-md border border-white/10 bg-white/[0.05] px-2 py-0.5 text-xs font-medium text-foreground">
                  {job.symbol}
                </code>
                <Badge variant="secondary">{job.timeframe}</Badge>
                <StatusBadge status={job.status} />
                {parsedSheet?.quantstatsVersion && (
                  <Badge variant="ready">
                    QuantStats v{parsedSheet.quantstatsVersion}
                  </Badge>
                )}
              </div>
            ) : (
              <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
                Backtest Results
              </h1>
            )}
            {job && (
              <p className="text-xs text-muted-foreground tabular-nums">
                {formatShortDate(job.start_date)} → {formatShortDate(job.end_date)} · Initial Balance:{" "}
                {formatNumber(job.initial_balance, 2)} {currency}
                {job.completed_at
                  ? ` · Completed ${formatUtcTimestamp(job.completed_at)} UTC`
                  : ""}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {job?.status.toLowerCase() === "completed" && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setActiveTab("trades");
                  requestAnimationFrame(() => {
                    document
                      .getElementById("results-tabs")
                      ?.scrollIntoView({ behavior: "smooth" });
                  });
                }}
              >
                <ListOrdered
                  className="h-3.5 w-3.5 text-accent"
                  aria-hidden="true"
                />
                Trades ({trades.length})
              </Button>
            )}
            {trades.length > 0 && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  exportTradesCsv(trades, `${baseFilePrefix}_trades.csv`)
                }
              >
                <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
                Export Trades CSV
              </Button>
            )}
            {data?.quantstats_html && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setRawDialogOpen(true)}
              >
                <FileCode2 className="h-3.5 w-3.5" aria-hidden="true" />
                Raw Sheet
              </Button>
            )}
            {data?.quantstats_html && (
              <Button
                type="button"
                variant="default"
                size="sm"
                onClick={handleDownloadHtml}
              >
                <ArrowDownToLine className="h-3.5 w-3.5" aria-hidden="true" />
                Download HTML
              </Button>
            )}
          </div>
        </div>

        {reportQuery.isLoading ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-3 py-16">
              <Loader2
                className="h-8 w-8 animate-spin text-accent"
                aria-label="Loading backtest report"
              />
              <p className="text-sm text-muted-foreground">
                Loading backtest report, QuantStats metrics, and trades…
              </p>
            </CardContent>
          </Card>
        ) : reportQuery.isError ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-4 py-14 text-center">
              <AlertTriangle
                className="h-8 w-8 text-destructive"
                aria-hidden="true"
              />
              <div className="space-y-1">
                <p className="text-base font-semibold text-foreground">
                  Unable to load backtest report
                </p>
                <p className="text-sm text-muted-foreground">
                  {reportQuery.error.message}
                </p>
              </div>
              <Link
                to="/backtests"
                className={buttonVariants({ variant: "secondary", size: "sm" })}
              >
                <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Return to Backtests
              </Link>
            </CardContent>
          </Card>
        ) : job &&
          (job.status.toLowerCase() === "queued" ||
            job.status.toLowerCase() === "running") ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-3 py-16 text-center">
              <Loader2
                className="h-8 w-8 animate-spin text-accent"
                aria-hidden="true"
              />
              <p className="text-base font-medium text-foreground">
                Backtest is {job.status.toLowerCase()}…
              </p>
              <p className="text-sm text-muted-foreground">
                This page refreshes automatically and will display interactive
                QuantStats charts, metrics, and trades when complete.
              </p>
            </CardContent>
          </Card>
        ) : job && job.status.toLowerCase() === "failed" ? (
          <Card>
            <CardHeader>
              <CardTitle className="text-destructive">Backtest Failed</CardTitle>
              <CardDescription>
                The historical simulation exited with an error.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <p className="rounded-lg border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">
                {job.error_message || "Unknown failure."}
              </p>
            </CardContent>
          </Card>
        ) : (
          <>
            {(data?.report_error || !data?.has_report) && (
              <div className="flex items-start gap-3 rounded-xl border border-amber-400/25 bg-amber-400/10 px-4 py-3 text-xs text-amber-200">
                <Info
                  className="mt-0.5 h-4 w-4 shrink-0 text-amber-300"
                  aria-hidden="true"
                />
                <div className="space-y-0.5">
                  <p className="font-semibold text-amber-100">
                    {data?.report_error
                      ? "Partial QuantStats tearsheet"
                      : "Legacy backtest summary"}
                  </p>
                  <p className="text-amber-200/80">
                    {data?.report_error ||
                      "This backtest completed before full QuantStats tearsheets were persisted. Available metrics and summary figures are shown below."}
                  </p>
                </div>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
              <div className="stat-glass">
                <p className="field-label">Total Return & Net PnL</p>
                <p
                  className={cn(
                    "mt-2 text-lg font-semibold tabular-nums",
                    returnPct > 0
                      ? "text-success"
                      : returnPct < 0
                        ? "text-destructive"
                        : "text-foreground",
                  )}
                >
                  {formatSignedPercent(returnPct, 2)}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  {formatSignedCurrency(netPnl, currency)}
                  {cagrPct !== null
                    ? ` · CAGR ${formatSignedPercent(cagrPct, 1)}`
                    : ""}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Ending Equity</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {formatNumber(endingEquity, 2)} {currency}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Start: {formatNumber(initialBalance, 2)} · Fees:{" "}
                  {formatNumber(tradeStats.totalCommissions, 2)}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Sharpe Ratio</p>
                <p
                  className={cn(
                    "mt-2 text-lg font-semibold tabular-nums",
                    sharpe != null && sharpe > 0
                      ? "text-success"
                      : sharpe != null && sharpe < 0
                        ? "text-destructive"
                        : "text-foreground",
                  )}
                >
                  {sharpe != null ? sharpe.toFixed(2) : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Sortino: {sortino != null ? sortino.toFixed(2) : "—"} ·
                  Calmar: {calmar != null ? calmar.toFixed(2) : "—"}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Max Drawdown</p>
                <p
                  className={cn(
                    "mt-2 text-lg font-semibold tabular-nums",
                    maxDrawdownPct != null && maxDrawdownPct < 0
                      ? "text-destructive"
                      : "text-foreground",
                  )}
                >
                  {maxDrawdownPct != null
                    ? `${maxDrawdownPct.toFixed(2)}%`
                    : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Longest: {longestDdDays != null ? `${longestDdDays}d` : "—"}{" "}
                  · Rec:{" "}
                  {recoveryFactor != null ? recoveryFactor.toFixed(2) : "—"}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Trades & Win Rate</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {tradeStats.totalTrades}{" "}
                  {tradeStats.totalTrades === 1 ? "trade" : "trades"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  {tradeStats.winRatePct != null
                    ? `${tradeStats.winRatePct.toFixed(1)}% (${tradeStats.winners}W / ${tradeStats.losers}L)`
                    : "No closed trades"}
                </p>
                {totalWinsLosses > 0 && (
                  <div className="mt-2 flex h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                    <div
                      className="bg-success/85"
                      style={{ width: `${winBarPct}%` }}
                    />
                    <div
                      className="bg-destructive/85"
                      style={{ width: `${100 - winBarPct}%` }}
                    />
                  </div>
                )}
              </div>

              <div className="stat-glass">
                <p className="field-label">Profit Factor & Vol</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {profitFactor != null ? profitFactor.toFixed(2) : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Vol: {volatilityPct != null ? `${volatilityPct.toFixed(1)}%` : "—"}{" "}
                  · Time:{" "}
                  {exposurePct != null ? `${exposurePct.toFixed(0)}%` : "—"}
                </p>
              </div>
            </div>

            <Tabs
              id="results-tabs"
              value={activeTab}
              onValueChange={(v) => setActiveTab(v as ResultsTab)}
            >
              <TabsList className="flex-wrap h-auto">
                <TabsTrigger value="overview">Overview</TabsTrigger>
                <TabsTrigger value="risk">Risk & Returns</TabsTrigger>
                <TabsTrigger value="metrics">
                  All Metrics ({totalCategoryMetrics})
                </TabsTrigger>
                <TabsTrigger value="trades">
                  Trades & Fills ({trades.length})
                </TabsTrigger>
              </TabsList>

              <TabsContent value="overview" className="space-y-6">
                <EquityPerformanceCard
                  equityCurve={equityCurve}
                  worstDrawdowns={worstDrawdowns}
                  currency={currency}
                  initialBalance={initialBalance}
                  endingEquity={endingEquity}
                  netPnl={netPnl}
                  returnPct={returnPct}
                  periodsPerYear={periodsPerYear}
                />

                <div className="grid gap-6 lg:grid-cols-2">
                  <UnderwaterDrawdownCard
                    chartPoints={chartPoints}
                    maxDrawdownPct={maxDrawdownPct}
                    avgDrawdownPct={avgDrawdownPct}
                    longestDdDays={longestDdDays}
                  />

                  <Card>
                    <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
                      <div>
                        <div className="flex items-center gap-2">
                          <Sparkles
                            className="h-4 w-4 text-accent"
                            aria-hidden="true"
                          />
                          <CardTitle>Key Tearsheet Highlights</CardTitle>
                        </div>
                        <CardDescription>
                          Snapshot of QuantStats risk, expectancy, and tail
                          metrics.
                        </CardDescription>
                      </div>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => setActiveTab("metrics")}
                      >
                        View all {totalCategoryMetrics}
                        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    </CardHeader>
                    <CardContent>
                      {highlightItems.length === 0 ? (
                        <div className="flex h-[250px] items-center justify-center rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-6 text-center text-xs text-muted-foreground">
                          No detailed tearsheet highlights are available for this run yet.
                        </div>
                      ) : (
                        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
                          {highlightItems.map((item) => (
                            <div
                              key={item.key}
                              className="rounded-lg border border-white/[0.07] bg-white/[0.03] px-3 py-2.5"
                            >
                              <p
                                className="truncate text-[11px] font-medium text-muted-foreground"
                                title={item.label}
                              >
                                {item.label}
                              </p>
                              <p
                                className={cn(
                                  "mt-1 font-mono text-sm font-semibold tabular-nums",
                                  item.tone === "positive" && "text-success",
                                  item.tone === "negative" && "text-destructive",
                                  item.tone === "neutral" && "text-foreground",
                                )}
                              >
                                {item.value}
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </CardContent>
                  </Card>
                </div>

                <MonthlyHeatmapCard
                  heatmap={monthlyHeatmap}
                  eoyReturns={eoyReturns}
                />

                <div className="grid gap-6 lg:grid-cols-2">
                  <PeriodReturnsCard periodReturns={periodReturns} />
                  <ReturnDistributionCard
                    distribution={distribution}
                    granularity={periodReturns.granularity}
                    skew={skew}
                    kurtosis={kurtosis}
                    dailyVarPct={dailyVarPct}
                    cvarPct={cvarPct}
                  />
                </div>

                <WorstDrawdownsCard episodes={worstDrawdowns} maxRows={5} />
              </TabsContent>

              <TabsContent value="risk" className="space-y-6">
                <RollingMetricsCard
                  equityCurve={equityCurve}
                  periodsPerYear={periodsPerYear}
                />

                <div className="grid gap-6 lg:grid-cols-2">
                  <PeriodReturnsCard periodReturns={periodReturns} />
                  <ReturnDistributionCard
                    distribution={distribution}
                    granularity={periodReturns.granularity}
                    skew={skew}
                    kurtosis={kurtosis}
                    dailyVarPct={dailyVarPct}
                    cvarPct={cvarPct}
                  />
                </div>

                <UnderwaterDrawdownCard
                  chartPoints={chartPoints}
                  maxDrawdownPct={maxDrawdownPct}
                  avgDrawdownPct={avgDrawdownPct}
                  longestDdDays={longestDdDays}
                />

                <WorstDrawdownsCard
                  episodes={worstDrawdowns}
                  title="Worst 10 Drawdowns"
                />

                <MonthlyHeatmapCard
                  heatmap={monthlyHeatmap}
                  eoyReturns={eoyReturns}
                />
              </TabsContent>

              <TabsContent value="metrics">
                <MetricsBreakdownTab
                  categories={metricCategories}
                  jobConfig={job?.config}
                  parsedMeta={
                    parsedSheet
                      ? {
                          periodsPerYear: parsedSheet.periodsPerYear,
                          riskFreeRate: parsedSheet.riskFreeRate,
                          quantstatsVersion: parsedSheet.quantstatsVersion,
                        }
                      : undefined
                  }
                />
              </TabsContent>

              <TabsContent value="trades">
                <TradesAnalysisTab
                  jobId={jobId}
                  trades={trades}
                  fills={fills}
                  analytics={tradeStats}
                  currency={currency}
                  onExportCsv={() =>
                    exportTradesCsv(trades, `${baseFilePrefix}_trades.csv`)
                  }
                />
              </TabsContent>
            </Tabs>
          </>
        )}
      </div>

      <RawQuantStatsDialog
        open={rawDialogOpen}
        onOpenChange={setRawDialogOpen}
        quantstatsHtml={data?.quantstats_html ?? null}
        onDownloadHtml={handleDownloadHtml}
      />
    </AppShell>
  );
}
