import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, Navigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowDownToLine,
  ArrowLeft,
  BarChart3,
  FileSpreadsheet,
  ListOrdered,
  Loader2,
} from "lucide-react";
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
import {
  api,
  type BacktestReportResponse,
  type BacktestTrade,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { cn } from "@/lib/utils";

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function formatDateRangeDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 10);
}

function formatUtcTimestamp(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19);
}

function formatDuration(seconds: number | null): string {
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

function formatNumber(value: number | null, maxDecimals = 4): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDecimals,
  });
}

function formatSignedCurrency(value: number | null, currency: string): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  const formatted = Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  return `${sign}${formatted} ${currency}`.trim();
}

function formatSignedPercent(value: number | null, decimals = 2): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : "";
  return `${sign}${value.toFixed(decimals)}%`;
}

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
  downloadBlob([headers.join(","), ...rows].join("\n"), filename, "text/csv;charset=utf-8");
}

export function BacktestResultsPage() {
  const { id } = useParams<{ id: string }>();
  const jobId = id?.trim() ?? "";
  const { user, logout } = useAuth();
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const resizeObserverRef = useRef<ResizeObserver | null>(null);
  const [iframeHeight, setIframeHeight] = useState(1400);

  useEffect(() => {
    setIframeHeight(1400);
  }, [jobId]);

  const reportQuery = useQuery({
    queryKey: ["backtest-report", user?.id, jobId],
    queryFn: () => api<BacktestReportResponse>(`/api/v1/backtests/${encodeURIComponent(jobId)}/report`),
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

  const syncIframeHeight = useCallback(() => {
    const iframe = iframeRef.current;
    const doc = iframe?.contentDocument;
    if (!doc) return;
    const bodyHeight = doc.body?.scrollHeight ?? 0;
    const rootHeight = doc.documentElement?.scrollHeight ?? 0;
    const measured = Math.max(900, bodyHeight, rootHeight);
    setIframeHeight(measured + 24);
  }, []);

  useEffect(() => {
    resizeObserverRef.current?.disconnect();
    resizeObserverRef.current = null;
    const iframe = iframeRef.current;
    const doc = iframe?.contentDocument;
    if (!doc || !data?.quantstats_html) return;

    syncIframeHeight();
    if (typeof ResizeObserver !== "undefined") {
      const observer = new ResizeObserver(() => syncIframeHeight());
      if (doc.body) observer.observe(doc.body);
      if (doc.documentElement) observer.observe(doc.documentElement);
      resizeObserverRef.current = observer;
    }
    return () => {
      resizeObserverRef.current?.disconnect();
      resizeObserverRef.current = null;
    };
  }, [data?.quantstats_html, syncIframeHeight]);

  const metrics = data?.metrics ?? {};
  const summary = job?.result_summary ?? {};
  const trades = data?.trades ?? [];
  const fills = data?.fills ?? [];
  const equityCurve = data?.equity_curve ?? [];

  const currency = String(metrics.currency ?? summary.currency ?? "USDT");
  const initialBalance = num(metrics.initial_balance) ?? job?.initial_balance ?? 0;
  const endingEquity =
    num(metrics.ending_equity) ??
    num(summary.ending_equity) ??
    num(summary.ending_balance) ??
    initialBalance;
  const netPnl = num(metrics.net_pnl) ?? num(summary.balance_change) ?? endingEquity - initialBalance;
  const returnPct =
    num(metrics.return_pct) ??
    num(summary.return_pct) ??
    (initialBalance > 0 ? (netPnl / initialBalance) * 100 : 0);
  const sharpe = num(metrics.sharpe) ?? num(summary.sharpe);
  const sortino = num(metrics.sortino);
  const maxDrawdownRatio = num(metrics.max_drawdown) ?? num(summary.max_drawdown);
  const maxDrawdownPct = maxDrawdownRatio != null ? maxDrawdownRatio * 100 : null;
  const profitFactor = num(metrics.profit_factor);
  const barsProcessed = num(metrics.bars_processed) ?? num(summary.bars_processed);
  const periodsPerYear = num(metrics.periods_per_year);

  const tradeStats = useMemo(() => {
    const closed = trades.filter((t) => t.status === "CLOSED");
    const winners =
      num(metrics.winning_trades) ??
      closed.filter((t) => (t.realized_pnl ?? 0) > 0).length;
    const losers =
      num(metrics.losing_trades) ??
      closed.filter((t) => (t.realized_pnl ?? 0) < 0).length;
    const winRateRatio =
      num(metrics.trade_win_rate) ??
      (closed.length > 0 ? winners / closed.length : null);
    const totalCommissions =
      num(metrics.total_commissions) ??
      trades.reduce((acc, t) => acc + (t.commissions || 0), 0);
    const netRealizedPnl = closed.reduce((acc, t) => acc + (t.realized_pnl ?? 0), 0);
    return {
      total: trades.length,
      closed: closed.length,
      winners,
      losers,
      winRatePct: winRateRatio != null ? winRateRatio * 100 : null,
      totalCommissions,
      netRealizedPnl,
    };
  }, [metrics, trades]);

  const baseFilePrefix = job
    ? `${job.strategy_slug || "backtest"}_${job.symbol}_${job.timeframe}`
    : `backtest_${jobId}`;

  if (!jobId) {
    return <Navigate to="/backtests" replace />;
  }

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
              </div>
            ) : (
              <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
                Backtest Results
              </h1>
            )}
            {job && (
              <p className="text-xs text-muted-foreground tabular-nums">
                {formatDateRangeDate(job.start_date)} → {formatDateRangeDate(job.end_date)} · Initial Balance:{" "}
                {formatNumber(job.initial_balance, 2)} {currency}
                {job.completed_at ? ` · Completed ${formatUtcTimestamp(job.completed_at)} UTC` : ""}
              </p>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {job?.status.toLowerCase() === "completed" && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() =>
                  document.getElementById("all-trades")?.scrollIntoView({ behavior: "smooth" })
                }
              >
                <ListOrdered className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
                Trades ({trades.length})
              </Button>
            )}
            {trades.length > 0 && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => exportTradesCsv(trades, `${baseFilePrefix}_trades.csv`)}
              >
                <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
                Export Trades CSV
              </Button>
            )}
            {data?.quantstats_html && (
              <Button
                type="button"
                variant="default"
                size="sm"
                onClick={() =>
                  downloadBlob(
                    data.quantstats_html!,
                    `${baseFilePrefix}_quantstats.html`,
                    "text/html;charset=utf-8",
                  )
                }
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
              <Loader2 className="h-8 w-8 animate-spin text-accent" aria-label="Loading backtest report" />
              <p className="text-sm text-muted-foreground">Loading backtest report and trades…</p>
            </CardContent>
          </Card>
        ) : reportQuery.isError ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-4 py-14 text-center">
              <AlertTriangle className="h-8 w-8 text-destructive" aria-hidden="true" />
              <div className="space-y-1">
                <p className="text-base font-semibold text-foreground">Unable to load backtest report</p>
                <p className="text-sm text-muted-foreground">{reportQuery.error.message}</p>
              </div>
              <Link to="/backtests" className={buttonVariants({ variant: "secondary", size: "sm" })}>
                <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                Return to Backtests
              </Link>
            </CardContent>
          </Card>
        ) : job && (job.status.toLowerCase() === "queued" || job.status.toLowerCase() === "running") ? (
          <Card>
            <CardContent className="flex flex-col items-center justify-center gap-3 py-16 text-center">
              <Loader2 className="h-8 w-8 animate-spin text-accent" aria-hidden="true" />
              <p className="text-base font-medium text-foreground">
                Backtest is {job.status.toLowerCase()}…
              </p>
              <p className="text-sm text-muted-foreground">
                This page refreshes automatically and will display the QuantStats tearsheet and trades when complete.
              </p>
            </CardContent>
          </Card>
        ) : job && job.status.toLowerCase() === "failed" ? (
          <Card>
            <CardHeader>
              <CardTitle className="text-destructive">Backtest Failed</CardTitle>
              <CardDescription>The historical simulation exited with an error.</CardDescription>
            </CardHeader>
            <CardContent>
              <p className="rounded-lg border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive">
                {job.error_message || "Unknown failure."}
              </p>
            </CardContent>
          </Card>
        ) : (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-6">
              <div className="stat-glass">
                <p className="field-label">Net PnL & Return</p>
                <p
                  className={cn(
                    "mt-2 text-lg font-semibold tabular-nums",
                    netPnl > 0 ? "text-success" : netPnl < 0 ? "text-destructive" : "text-foreground",
                  )}
                >
                  {formatSignedCurrency(netPnl, currency)}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  {formatSignedPercent(returnPct)}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Ending Equity</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {formatNumber(endingEquity, 2)} {currency}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Start: {formatNumber(initialBalance, 2)} {currency}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Sharpe Ratio</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {sharpe != null ? sharpe.toFixed(2) : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Sortino: {sortino != null ? sortino.toFixed(2) : "—"}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Max Drawdown</p>
                <p
                  className={cn(
                    "mt-2 text-lg font-semibold tabular-nums",
                    maxDrawdownPct != null && maxDrawdownPct < 0 ? "text-destructive" : "text-foreground",
                  )}
                >
                  {maxDrawdownPct != null ? `${maxDrawdownPct.toFixed(2)}%` : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Bars: {barsProcessed != null ? barsProcessed.toLocaleString() : "—"}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Trades & Win Rate</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {tradeStats.total} {tradeStats.total === 1 ? "trade" : "trades"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  {tradeStats.winRatePct != null
                    ? `${tradeStats.winRatePct.toFixed(1)}% win rate (${tradeStats.winners}W / ${tradeStats.losers}L)`
                    : "No closed trades"}
                </p>
              </div>

              <div className="stat-glass">
                <p className="field-label">Profit Factor & Fees</p>
                <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                  {profitFactor != null ? profitFactor.toFixed(2) : "—"}
                </p>
                <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                  Fees: {formatNumber(tradeStats.totalCommissions, 4)} {currency}
                </p>
              </div>
            </div>

            <Card>
              <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2">
                    <BarChart3 className="h-4 w-4 text-accent" aria-hidden="true" />
                    <CardTitle>QuantStats Performance Report</CardTitle>
                  </div>
                  <CardDescription className="mt-1">
                    {equityCurve.length > 0
                      ? `Generated from ${equityCurve.length.toLocaleString()} mark-to-market equity ticks${periodsPerYear ? ` (${periodsPerYear.toLocaleString()} periods/year)` : ""}.`
                      : "Full tearsheet generated from bar-level equity ticks."}
                  </CardDescription>
                </div>
                {data?.quantstats_html && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      downloadBlob(
                        data.quantstats_html!,
                        `${baseFilePrefix}_quantstats.html`,
                        "text/html;charset=utf-8",
                      )
                    }
                  >
                    <ArrowDownToLine className="h-3.5 w-3.5" aria-hidden="true" />
                    Download HTML
                  </Button>
                )}
              </CardHeader>
              <CardContent>
                {data?.quantstats_html ? (
                  <div className="overflow-hidden rounded-xl border border-white/15 bg-white shadow-glass">
                    <iframe
                      ref={iframeRef}
                      title="QuantStats Backtest Report"
                      srcDoc={data.quantstats_html}
                      sandbox="allow-same-origin"
                      className="block w-full border-0 bg-white"
                      style={{ height: `${iframeHeight}px` }}
                      onLoad={syncIframeHeight}
                    />
                  </div>
                ) : (
                  <div className="rounded-xl border border-white/10 bg-white/[0.03] p-5 text-sm text-muted-foreground">
                    {data?.report_error ||
                      "This backtest completed before QuantStats reports were stored. Submit a new backtest run to generate the full QuantStats tearsheet."}
                  </div>
                )}
              </CardContent>
            </Card>

            <Card id="all-trades">
              <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
                <div className="space-y-2">
                  <CardTitle>All Trades</CardTitle>
                  <div className="flex flex-wrap gap-2 text-xs tabular-nums">
                    <Badge variant="secondary">Total: {tradeStats.total}</Badge>
                    <Badge variant="running">Winners: {tradeStats.winners}</Badge>
                    <Badge variant="destructive">Losers: {tradeStats.losers}</Badge>
                    <Badge variant="secondary">
                      Win Rate:{" "}
                      {tradeStats.winRatePct != null ? `${tradeStats.winRatePct.toFixed(1)}%` : "—"}
                    </Badge>
                    <Badge variant="secondary">
                      Realized PnL: {formatSignedCurrency(tradeStats.netRealizedPnl, currency)}
                    </Badge>
                    <Badge variant="secondary">
                      Fees: {formatNumber(tradeStats.totalCommissions, 4)} {currency}
                    </Badge>
                  </div>
                </div>
                {trades.length > 0 && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => exportTradesCsv(trades, `${baseFilePrefix}_trades.csv`)}
                  >
                    <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
                    Export CSV
                  </Button>
                )}
              </CardHeader>
              <CardContent>
                <Tabs key={jobId} defaultValue="trades">
                  <TabsList>
                    <TabsTrigger value="trades">Trades ({trades.length})</TabsTrigger>
                    <TabsTrigger value="fills">Order Fills ({fills.length})</TabsTrigger>
                  </TabsList>

                  <TabsContent value="trades">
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
                        {trades.length === 0 ? (
                          <TableEmpty colSpan={12}>
                            No trades were executed during this backtest.
                          </TableEmpty>
                        ) : (
                          trades.map((trade, index) => {
                            const isLong = trade.side.toUpperCase() === "LONG";
                            const isShort = trade.side.toUpperCase() === "SHORT";
                            const pnl = trade.realized_pnl;
                            const retPct =
                              trade.realized_return != null ? trade.realized_return * 100 : null;
                            return (
                              <TableRow key={trade.position_id ?? `trade-${index}`}>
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
                                  <Badge variant={trade.status === "CLOSED" ? "secondary" : "pending"}>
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

                  <TabsContent value="fills">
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
                        {fills.length === 0 ? (
                          <TableEmpty colSpan={10}>
                            No order fills were recorded during this backtest.
                          </TableEmpty>
                        ) : (
                          fills.map((fill, index) => {
                            const side = String(fill.side || "").toUpperCase();
                            return (
                              <TableRow key={fill.client_order_id ?? `fill-${index}`}>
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
                                  <Badge variant="secondary">{fill.status || "—"}</Badge>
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
          </>
        )}
      </div>
    </AppShell>
  );
}
