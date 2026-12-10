import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { BarChart3, FlaskConical, Loader2, Play } from "lucide-react";
import { toast } from "sonner";
import { DeploymentConfig } from "@/components/DeploymentConfig";
import {
  BacktestStatusBadge,
  LoadingRows,
} from "@/components/dashboard/shared";
import { SectionAnchor } from "@/components/layout/metrics";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
import {
  Table,
  TableBody,
  TableCell,
  TableEmpty,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  api,
  type BacktestCreateRequest,
  type BacktestJob,
  type Strategy,
} from "@/lib/api";
import { withBacktestMarketDefaults } from "@/lib/builder";
import { configError, effectiveConfig } from "@/lib/strategy-config";
import { cn } from "@/lib/utils";

const TIMEFRAME_OPTIONS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"] as const;

function toDateInputValue(date: Date): string {
  return date.toISOString().slice(0, 10);
}

function defaultBacktestDates(): { start: string; end: string } {
  const end = new Date();
  const start = new Date(end.getTime() - 30 * 24 * 60 * 60 * 1000);
  return {
    start: toDateInputValue(start),
    end: toDateInputValue(end),
  };
}

function buildBacktestIsoRange(
  startStr: string,
  endStr: string,
): { startIso: string; endIso: string } | null {
  const defaults = defaultBacktestDates();
  const startDay = startStr || defaults.start;
  const endDay = endStr || defaults.end;
  const today = toDateInputValue(new Date());
  const startDate = new Date(`${startDay}T00:00:00.000Z`);
  const endDate =
    endDay >= today ? new Date() : new Date(`${endDay}T23:59:59.000Z`);
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(endDate.getTime())) {
    return null;
  }
  if (startDate.getTime() >= endDate.getTime()) {
    return null;
  }
  return {
    startIso: startDate.toISOString(),
    endIso: endDate.toISOString(),
  };
}

function formatShortDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 10);
}

function formatMetricLabel(key: string): string {
  return key.replace(/_/g, " ");
}

function formatMetricValue(value: unknown): string {
  if (value == null) return "—";
  if (typeof value === "number") {
    if (!Number.isFinite(value)) return String(value);
    return Number.isInteger(value)
      ? String(value)
      : value.toFixed(4).replace(/\.?0+$/, "");
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export interface BacktestsSectionProps {
  strategies: Strategy[];
  backtestJobs: BacktestJob[];
  isLoading: boolean;
  deploymentConfigs: Record<string, Record<string, unknown>>;
  onChangeDeploymentConfig: (
    strategyId: string,
    config: Record<string, unknown>,
  ) => void;
}

export function BacktestsSection({
  strategies,
  backtestJobs,
  isLoading,
  deploymentConfigs,
  onChangeDeploymentConfig,
}: BacktestsSectionProps) {
  const qc = useQueryClient();
  const [btStrategyId, setBtStrategyId] = useState("");
  const [btSymbol, setBtSymbol] = useState("BTCUSDT");
  const [btTimeframe, setBtTimeframe] = useState("1h");
  const [btStartDate, setBtStartDate] = useState(
    () => defaultBacktestDates().start,
  );
  const [btEndDate, setBtEndDate] = useState(() => defaultBacktestDates().end);
  const [btInitialBalance, setBtInitialBalance] = useState("10000");

  const runBacktest = useMutation({
    mutationFn: (payload: BacktestCreateRequest) =>
      api<BacktestJob>("/api/v1/backtests", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (job) => {
      toast.success(`Backtest queued → ${job.strategy_slug || job.id}`);
      void qc.invalidateQueries({ queryKey: ["backtests"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const effectiveBtStrategyId =
    btStrategyId && strategies.some((s) => s.id === btStrategyId)
      ? btStrategyId
      : (strategies[0]?.id ?? "");

  const selectedBtStrategy = strategies.find(
    (strategy) => strategy.id === effectiveBtStrategyId,
  );

  function launchBacktestForStrategy(strategyId: string, strictDates = false) {
    if (!strategyId) {
      toast.error("Select a strategy to backtest");
      return;
    }
    let isoRange = buildBacktestIsoRange(btStartDate, btEndDate);
    if (!isoRange) {
      if (strictDates) {
        toast.error("Start date must be earlier than end date");
        return;
      }
      const defaults = defaultBacktestDates();
      isoRange = buildBacktestIsoRange(defaults.start, defaults.end);
      if (!isoRange) return;
    }

    const parsedBalance = Number(btInitialBalance);
    if (
      strictDates &&
      (!Number.isFinite(parsedBalance) || parsedBalance <= 0)
    ) {
      toast.error("Initial balance must be a positive number");
      return;
    }

    const selectedStrategy = strategies.find(
      (strategy) => strategy.id === strategyId,
    );
    if (!selectedStrategy) return;
    const resolvedInput = withBacktestMarketDefaults(
      selectedStrategy,
      deploymentConfigs[strategyId] ?? {},
      btSymbol,
      btTimeframe || "1h",
    );
    const problem = configError(selectedStrategy, resolvedInput);
    if (problem) {
      toast.error(problem);
      return;
    }
    runBacktest.mutate({
      strategy_id: strategyId,
      symbol: btSymbol.trim().toUpperCase() || "BTCUSDT",
      timeframe: btTimeframe || "1h",
      start_date: isoRange.startIso,
      end_date: isoRange.endIso,
      config: effectiveConfig(selectedStrategy, resolvedInput),
      initial_balance:
        Number.isFinite(parsedBalance) && parsedBalance > 0
          ? parsedBalance
          : 10000,
    });
  }

  function handleRunBacktestForm(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!e.currentTarget.checkValidity()) {
      const invalid = e.currentTarget.querySelector<
        HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
      >(":invalid");
      const details = invalid?.closest("details");
      if (details) details.open = true;
      invalid?.reportValidity();
      toast.error(
        "Complete the required parameters and fix invalid values before running.",
      );
      return;
    }
    launchBacktestForStrategy(effectiveBtStrategyId, true);
  }

  return (
    <SectionAnchor id="backtests">
      <Card>
        <CardHeader className="border-b-0 pb-5">
          <div>
            <div className="flex items-center gap-2">
              <FlaskConical
                className="h-4 w-4 text-accent"
                aria-hidden="true"
              />
              <h1 className="page-heading">Backtests</h1>
            </div>
            <CardDescription>
              Queue historical strategy runs. Execution and performance results
              use the historical data saved in your catalog.
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent className="space-y-6 pt-0">
          <form
            noValidate
            onSubmit={handleRunBacktestForm}
            className="grid items-end gap-4 rounded-lg border border-border/70 bg-background/40 p-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-6"
          >
            <div className="flex flex-col">
              <Label htmlFor="bt-strategy">Strategy</Label>
              <SelectMenu
                id="bt-strategy"
                value={effectiveBtStrategyId}
                onValueChange={setBtStrategyId}
                disabled={strategies.length === 0}
                placeholder="No strategies"
                className="h-11"
                options={strategies.map((s) => ({
                  value: s.id,
                  label: s.name,
                }))}
              />
            </div>
            <div>
              <Label htmlFor="bt-symbol">Symbol</Label>
              <Input
                id="bt-symbol"
                value={btSymbol}
                onChange={(e) => setBtSymbol(e.target.value)}
                placeholder="BTCUSDT"
              />
            </div>
            <div className="flex flex-col">
              <Label htmlFor="bt-timeframe">Timeframe</Label>
              <SelectMenu
                id="bt-timeframe"
                value={btTimeframe}
                onValueChange={setBtTimeframe}
                className="h-11"
                options={TIMEFRAME_OPTIONS.map((tf) => ({
                  value: tf,
                  label: tf,
                }))}
              />
            </div>
            <div>
              <Label htmlFor="bt-start">Start date</Label>
              <Input
                id="bt-start"
                type="date"
                value={btStartDate}
                onChange={(e) => setBtStartDate(e.target.value)}
                required
              />
            </div>
            <div>
              <Label htmlFor="bt-end">End date</Label>
              <Input
                id="bt-end"
                type="date"
                value={btEndDate}
                onChange={(e) => setBtEndDate(e.target.value)}
                required
              />
            </div>
            <div className="flex items-end gap-2">
              <div className="min-w-0 flex-1">
                <Label htmlFor="bt-balance">Balance</Label>
                <Input
                  id="bt-balance"
                  type="number"
                  min={1}
                  step="any"
                  value={btInitialBalance}
                  onChange={(e) => setBtInitialBalance(e.target.value)}
                  placeholder="10000"
                />
              </div>
              <Button
                type="submit"
                className="h-11 shrink-0"
                disabled={runBacktest.isPending || !effectiveBtStrategyId}
              >
                {runBacktest.isPending ? (
                  <Loader2
                    className="h-3.5 w-3.5 animate-spin"
                    aria-hidden="true"
                  />
                ) : (
                  <Play className="h-3.5 w-3.5" aria-hidden="true" />
                )}
                Run
              </Button>
            </div>
            <div className="sm:col-span-2 xl:col-span-3 2xl:col-span-6">
              {selectedBtStrategy && (
                <DeploymentConfig
                  key={effectiveBtStrategyId}
                  strategy={selectedBtStrategy}
                  value={withBacktestMarketDefaults(
                    selectedBtStrategy,
                    deploymentConfigs[effectiveBtStrategyId] ??
                      selectedBtStrategy.default_config ??
                      {},
                    btSymbol,
                    btTimeframe || "1h",
                  )}
                  onChange={(config) =>
                    onChangeDeploymentConfig(effectiveBtStrategyId, config)
                  }
                />
              )}
            </div>
          </form>

          <Table className={backtestJobs.length > 0 ? "min-w-[940px]" : "table-fixed [&_thead]:hidden"}>
            <TableHeader>
              <TableRow>
                <TableHead>Strategy</TableHead>
                <TableHead>Market</TableHead>
                <TableHead>Date range</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Summary</TableHead>
                <TableHead className="text-right">Results</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <LoadingRows cols={6} />
              ) : backtestJobs.length === 0 ? (
                <TableEmpty colSpan={6}>
                  No backtests yet. Configure your first run above.
                </TableEmpty>
              ) : (
                backtestJobs.map((job) => {
                  const summary = job.result_summary ?? {};
                  const summaryEntries = Object.entries(summary);
                  const currency = String(summary.currency ?? "USDT");
                  const balanceChange =
                    typeof summary.balance_change === "number" &&
                    Number.isFinite(summary.balance_change)
                      ? summary.balance_change
                      : null;
                  const returnPct =
                    typeof summary.return_pct === "number" &&
                    Number.isFinite(summary.return_pct)
                      ? summary.return_pct
                      : null;
                  const endingVal =
                    typeof summary.ending_equity === "number" &&
                    Number.isFinite(summary.ending_equity)
                      ? summary.ending_equity
                      : typeof summary.ending_balance === "number" &&
                          Number.isFinite(summary.ending_balance)
                        ? summary.ending_balance
                        : null;
                  const tradesCount =
                    typeof summary.total_trades === "number"
                      ? summary.total_trades
                      : typeof summary.total_positions === "number"
                        ? summary.total_positions
                        : null;
                  const sharpe =
                    typeof summary.sharpe === "number" &&
                    Number.isFinite(summary.sharpe)
                      ? summary.sharpe
                      : null;
                  const maxDd =
                    typeof summary.max_drawdown === "number" &&
                    Number.isFinite(summary.max_drawdown)
                      ? summary.max_drawdown
                      : null;
                  const barsProcessed =
                    typeof summary.bars_processed === "number"
                      ? summary.bars_processed
                      : null;
                  const hasStandardSummary =
                    balanceChange != null ||
                    endingVal != null ||
                    tradesCount != null ||
                    barsProcessed != null;

                  return (
                    <TableRow key={job.id}>
                      <TableCell>
                        <div className="font-medium text-foreground">
                          {job.strategy_name || job.strategy_slug || "—"}
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-2">
                          <code className="data-cell">
                            {job.symbol || "—"}
                          </code>
                          <Badge variant="secondary">
                            {job.timeframe || "—"}
                          </Badge>
                        </div>
                      </TableCell>
                      <TableCell>
                        <div className="tabular-nums text-foreground">
                          {formatShortDate(job.start_date)} →{" "}
                          {formatShortDate(job.end_date)}
                        </div>
                        <div className="text-[11px] tabular-nums text-muted-foreground">
                          Initial: ${job.initial_balance}
                        </div>
                      </TableCell>
                      <TableCell>
                        <BacktestStatusBadge status={job.status} />
                      </TableCell>
                      <TableCell>
                        {job.error_message ? (
                          <p
                            className="max-w-md whitespace-normal text-xs text-destructive"
                            title={job.error_message}
                          >
                            {job.error_message}
                          </p>
                        ) : hasStandardSummary ? (
                          <div className="flex flex-wrap gap-1.5">
                            {(balanceChange != null || returnPct != null) && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  PnL:
                                </span>
                                <span
                                  className={cn(
                                    "font-medium",
                                    (balanceChange ?? returnPct ?? 0) > 0
                                      ? "text-success"
                                      : (balanceChange ?? returnPct ?? 0) < 0
                                        ? "text-destructive"
                                        : "text-foreground",
                                  )}
                                >
                                  {balanceChange != null
                                    ? `${balanceChange > 0 ? "+" : ""}${balanceChange.toFixed(2)} ${currency}`
                                    : ""}
                                  {returnPct != null
                                    ? ` (${returnPct > 0 ? "+" : ""}${returnPct.toFixed(2)}%)`
                                    : ""}
                                </span>
                              </span>
                            )}
                            {endingVal != null && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  Ending:
                                </span>
                                <span className="font-medium text-foreground">
                                  {endingVal.toFixed(2)} {currency}
                                </span>
                              </span>
                            )}
                            {tradesCount != null && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  Trades:
                                </span>
                                <span className="font-medium text-foreground">
                                  {tradesCount}
                                </span>
                              </span>
                            )}
                            {sharpe != null && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  Sharpe:
                                </span>
                                <span className="font-medium text-foreground">
                                  {sharpe.toFixed(2)}
                                </span>
                              </span>
                            )}
                            {maxDd != null && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  Max DD:
                                </span>
                                <span
                                  className={cn(
                                    "font-medium",
                                    maxDd < 0
                                      ? "text-destructive"
                                      : "text-foreground",
                                  )}
                                >
                                  {(maxDd * 100).toFixed(2)}%
                                </span>
                              </span>
                            )}
                            {barsProcessed != null && (
                              <span className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums">
                                <span className="text-muted-foreground">
                                  Bars:
                                </span>
                                <span className="font-medium text-foreground">
                                  {barsProcessed}
                                </span>
                              </span>
                            )}
                          </div>
                        ) : summaryEntries.length > 0 ? (
                          <div className="flex flex-wrap gap-1.5">
                            {summaryEntries.map(([key, val]) => (
                              <span
                                key={key}
                                className="inline-flex items-center gap-1 rounded-md border border-border bg-muted/40 px-2 py-0.5 text-xs tabular-nums"
                              >
                                <span className="text-muted-foreground">
                                  {formatMetricLabel(key)}:
                                </span>
                                <span className="font-medium text-foreground">
                                  {formatMetricValue(val)}
                                </span>
                              </span>
                            ))}
                          </div>
                        ) : job.status.toLowerCase() === "queued" ? (
                          <span className="text-xs text-muted-foreground">
                            Queued — waiting for the backtest worker
                          </span>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        {job.status.toLowerCase() === "completed" ? (
                          <Link
                            to={`/backtests/${encodeURIComponent(job.id)}`}
                            className={cn(
                              buttonVariants({
                                variant: "secondary",
                                size: "sm",
                              }),
                              "border-accent/25 hover:border-accent/50 hover:bg-accent/10",
                            )}
                          >
                            <BarChart3
                              className="h-3.5 w-3.5 text-accent"
                              aria-hidden="true"
                            />
                            Results
                          </Link>
                        ) : (
                          <span className="text-xs text-muted-foreground">
                            —
                          </span>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </SectionAnchor>
  );
}
