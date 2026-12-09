import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Info, Loader2, RefreshCw } from "lucide-react";
import { api, type NodeResultsResponse } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { cn, sideTone } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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

interface NodeResultsDialogProps {
  nodeId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function formatUtc(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 19);
}

function formatNumber(value: number | null | undefined, maxDecimals = 4): string {
  if (value == null || !Number.isFinite(value)) return "—";
  return value.toLocaleString(undefined, {
    minimumFractionDigits: 0,
    maximumFractionDigits: maxDecimals,
  });
}

function formatSignedCurrency(
  value: number | null | undefined,
  currency: string,
): string {
  if (value == null || !Number.isFinite(value)) return "—";
  const sign = value > 0 ? "+" : value < 0 ? "-" : "";
  const formatted = Math.abs(value).toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 4,
  });
  return `${sign}${formatted} ${currency}`.trim();
}

function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  const mins = Math.floor(seconds / 60);
  if (mins < 60) return `${mins}m ${Math.round(seconds % 60)}s`;
  const hours = Math.floor(mins / 60);
  const remMins = mins % 60;
  if (hours < 24) return remMins > 0 ? `${hours}h ${remMins}m` : `${hours}h`;
  const days = Math.floor(hours / 24);
  const remHours = hours % 24;
  return remHours > 0 ? `${days}d ${remHours}h` : `${days}d`;
}

function pnlColor(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value) || value === 0) {
    return "text-foreground";
  }
  return value > 0 ? "text-success" : "text-destructive";
}

function SideLabel({ side }: { side?: string | null }) {
  const tone = sideTone(side ?? undefined);
  return (
    <span
      className={cn(
        "font-medium",
        tone === "buy" && "text-success",
        tone === "sell" && "text-destructive",
        tone === "neutral" && "text-muted-foreground",
      )}
    >
      {side || "—"}
    </span>
  );
}

function OutcomeBadge({ outcome }: { outcome?: string | null }) {
  const norm = String(outcome || "").toUpperCase();
  const variant =
    norm === "WIN"
      ? "running"
      : norm === "LOSS"
        ? "destructive"
        : "secondary";
  return <Badge variant={variant}>{norm || "—"}</Badge>;
}

function OrderStatusBadge({ status }: { status?: string | null }) {
  const norm = String(status || "").toUpperCase();
  const variant =
    norm === "FILLED"
      ? "running"
      : norm === "REJECTED" || norm === "DENIED"
        ? "destructive"
        : norm === "CANCELED" || norm === "CANCELLED" || norm === "EXPIRED"
          ? "stopped"
          : "pending";
  return <Badge variant={variant}>{status || "—"}</Badge>;
}

export function NodeResultsDialog({
  nodeId,
  open,
  onOpenChange,
}: NodeResultsDialogProps) {
  const { user } = useAuth();

  const resultsQuery = useQuery({
    queryKey: ["node-results", user?.id, nodeId],
    queryFn: () =>
      api<NodeResultsResponse>(
        `/api/v1/nodes/${encodeURIComponent(nodeId!)}/results`,
      ),
    enabled: open && Boolean(nodeId),
    refetchInterval: (query) =>
      open && query.state.data?.reachable ? 5000 : false,
  });

  const data = resultsQuery.data;
  const m = data?.metrics;
  const currency = m?.currency || "USD";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-w-5xl flex-col">
        <DialogHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1.5">
              <DialogTitle className="flex flex-wrap items-center gap-2">
                Trading Results
                {data ? (
                  data.reachable ? (
                    <span className="inline-flex items-center gap-1.5 rounded-full border border-success/30 bg-success/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-success">
                      <span
                        className="h-1.5 w-1.5 animate-pulse rounded-full bg-success"
                        aria-hidden="true"
                      />
                      Live
                    </span>
                  ) : data.snapshot_source === "cached" ? (
                    <Badge variant="pending">Cached snapshot</Badge>
                  ) : (
                    <Badge variant="stopped">Offline</Badge>
                  )
                ) : null}
              </DialogTitle>
              <DialogDescription>
                {nodeId ? (
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <code className="rounded-md border border-white/10 bg-white/[0.05] px-1.5 py-0.5 font-mono text-xs text-accent">
                      {nodeId}
                    </code>
                    {data ? (
                      <>
                        <span>·</span>
                        <span>{data.strategy_name || data.strategy_slug}</span>
                        <span>·</span>
                        <span className="uppercase">{data.broker_adapter}</span>
                        <span>·</span>
                        <span>{data.trading_mode}</span>
                        <span>·</span>
                        <span className="tabular-nums">
                          Captured {formatUtc(data.captured_at)} UTC
                        </span>
                      </>
                    ) : null}
                  </span>
                ) : (
                  "Select a deployment"
                )}
              </DialogDescription>
            </div>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!nodeId || resultsQuery.isFetching}
              onClick={() => void resultsQuery.refetch()}
            >
              <RefreshCw
                className={cn(
                  "h-3.5 w-3.5",
                  resultsQuery.isFetching && "animate-spin",
                )}
                aria-hidden="true"
              />
              Refresh
            </Button>
          </div>
        </DialogHeader>

        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {resultsQuery.isLoading ? (
            <div className="flex flex-col items-center justify-center gap-3 py-16">
              <Loader2
                className="h-7 w-7 animate-spin text-accent"
                aria-label="Loading trading results"
              />
              <p className="text-sm text-muted-foreground">
                Loading trading results…
              </p>
            </div>
          ) : resultsQuery.isError ? (
            <div className="flex flex-col items-center justify-center gap-4 py-12 text-center">
              <AlertTriangle
                className="h-8 w-8 text-destructive"
                aria-hidden="true"
              />
              <div className="space-y-1">
                <p className="text-base font-semibold text-foreground">
                  Unable to load trading results
                </p>
                <p className="text-sm text-muted-foreground">
                  {resultsQuery.error.message}
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => void resultsQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          ) : data && m ? (
            <>
              {data.snapshot_source !== "live" && data.offline_reason ? (
                <div className="flex items-start gap-2.5 rounded-xl border border-amber-400/25 bg-amber-400/10 px-4 py-3 text-xs text-amber-200">
                  <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{data.offline_reason}</span>
                </div>
              ) : null}

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <div className="stat-glass">
                  <p className="field-label">Total PnL</p>
                  <p
                    className={cn(
                      "mt-2 text-lg font-semibold tabular-nums",
                      pnlColor(m.total_pnl),
                    )}
                  >
                    {formatSignedCurrency(m.total_pnl, currency)}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    Realized: {formatSignedCurrency(m.realized_pnl, currency)} ·
                    Unrealized: {formatSignedCurrency(m.unrealized_pnl, currency)}
                  </p>
                </div>

                <div className="stat-glass">
                  <p className="field-label">Win Rate</p>
                  <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                    {m.win_rate_pct != null
                      ? `${m.win_rate_pct.toFixed(1)}%`
                      : "—"}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    {m.winning_trades}W / {m.losing_trades}L
                    {m.breakeven_trades > 0 ? ` / ${m.breakeven_trades}BE` : ""}
                  </p>
                </div>

                <div className="stat-glass">
                  <p className="field-label">Trades</p>
                  <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                    {m.total_trades}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    {m.open_trades} open · {m.closed_trades} closed
                  </p>
                </div>

                <div className="stat-glass">
                  <p className="field-label">Placed Orders</p>
                  <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                    {m.placed_orders}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    {m.filled_orders} filled · {m.open_orders} open ·{" "}
                    {m.canceled_orders} canceled · {m.rejected_orders} rejected
                  </p>
                </div>

                <div className="stat-glass">
                  <p className="field-label">Profit Factor</p>
                  <p className="mt-2 text-lg font-semibold text-foreground tabular-nums">
                    {m.profit_factor != null
                      ? m.profit_factor.toFixed(2)
                      : "—"}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    Avg trade: {formatSignedCurrency(m.avg_trade_pnl, currency)} ·
                    Payoff:{" "}
                    {m.payoff_ratio != null ? m.payoff_ratio.toFixed(2) : "—"}
                  </p>
                </div>

                <div className="stat-glass">
                  <p className="field-label">Gross Profit / Loss</p>
                  <p className="mt-2 text-sm font-semibold tabular-nums">
                    <span className="text-success">
                      {formatSignedCurrency(m.gross_profit, currency)}
                    </span>
                    <span className="mx-1.5 text-muted-foreground">/</span>
                    <span className="text-destructive">
                      {formatSignedCurrency(m.gross_loss, currency)}
                    </span>
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground tabular-nums">
                    Fees: {formatNumber(m.total_commissions, 4)} {currency} ·
                    Buy/Sell: {m.buy_orders}/{m.sell_orders}
                  </p>
                </div>
              </div>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-4 py-3">
                  <p className="field-label">Avg Win</p>
                  <p className="mt-1 text-sm font-semibold text-success tabular-nums">
                    {formatSignedCurrency(m.avg_win, currency)}
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-4 py-3">
                  <p className="field-label">Avg Loss</p>
                  <p className="mt-1 text-sm font-semibold text-destructive tabular-nums">
                    {formatSignedCurrency(m.avg_loss, currency)}
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-4 py-3">
                  <p className="field-label">Largest Win / Loss</p>
                  <p className="mt-1 text-xs font-semibold tabular-nums">
                    <span className="text-success">
                      {formatSignedCurrency(m.largest_win, currency)}
                    </span>
                    <span className="mx-1 text-muted-foreground">/</span>
                    <span className="text-destructive">
                      {formatSignedCurrency(m.largest_loss, currency)}
                    </span>
                  </p>
                </div>
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-4 py-3">
                  <p className="field-label">Streaks & Avg Duration</p>
                  <p className="mt-1 text-sm font-semibold text-foreground tabular-nums">
                    {m.max_win_streak}W / {m.max_loss_streak}L
                    <span className="ml-2 text-xs font-normal text-muted-foreground">
                      · {formatDuration(m.avg_duration_seconds)}
                    </span>
                  </p>
                </div>
              </div>

              <Tabs defaultValue="open">
                <TabsList className="flex-wrap">
                  <TabsTrigger value="open">
                    Open Trades ({data.open_positions.length})
                  </TabsTrigger>
                  <TabsTrigger value="closed">
                    Closed Trades ({data.closed_positions.length})
                  </TabsTrigger>
                  <TabsTrigger value="orders">
                    Placed Orders ({data.placed_orders.length})
                  </TabsTrigger>
                  <TabsTrigger value="fills">
                    Fills ({data.fills.length})
                  </TabsTrigger>
                  <TabsTrigger value="balances">
                    Balances ({data.balances.length})
                  </TabsTrigger>
                </TabsList>

                <TabsContent value="open">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Entry Px</TableHead>
                        <TableHead>Unrealized PnL</TableHead>
                        <TableHead>Realized PnL</TableHead>
                        <TableHead>Opened (UTC)</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.open_positions.length === 0 ? (
                        <TableEmpty colSpan={7}>No open trades</TableEmpty>
                      ) : (
                        data.open_positions.map((p, idx) => (
                          <TableRow key={p.id || `${p.instrument_id}-${idx}`}>
                            <TableCell>
                              <code className="data-cell">
                                {p.instrument_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <SideLabel side={p.side} />
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {p.quantity ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatNumber(p.avg_px_open, 4)}
                            </TableCell>
                            <TableCell
                              className={cn(
                                "font-medium tabular-nums",
                                pnlColor(p.unrealized_pnl_num),
                              )}
                            >
                              {p.unrealized_pnl ??
                                formatSignedCurrency(
                                  p.unrealized_pnl_num,
                                  currency,
                                )}
                            </TableCell>
                            <TableCell
                              className={cn(
                                "tabular-nums",
                                pnlColor(p.realized_pnl_num),
                              )}
                            >
                              {p.realized_pnl ??
                                formatSignedCurrency(
                                  p.realized_pnl_num,
                                  currency,
                                )}
                            </TableCell>
                            <TableCell className="text-xs text-muted-foreground tabular-nums">
                              {formatUtc(p.opened_at)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TabsContent>

                <TabsContent value="closed">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Outcome</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Entry</TableHead>
                        <TableHead>Exit</TableHead>
                        <TableHead>Realized PnL</TableHead>
                        <TableHead>Duration</TableHead>
                        <TableHead>Closed (UTC)</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.closed_positions.length === 0 ? (
                        <TableEmpty colSpan={9}>No closed trades yet</TableEmpty>
                      ) : (
                        data.closed_positions.map((p, idx) => (
                          <TableRow key={p.id || `${p.instrument_id}-${idx}`}>
                            <TableCell>
                              <code className="data-cell">
                                {p.instrument_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <SideLabel side={p.side} />
                            </TableCell>
                            <TableCell>
                              <OutcomeBadge outcome={p.outcome} />
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {p.quantity ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatNumber(p.avg_px_open, 4)}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatNumber(p.avg_px_close, 4)}
                            </TableCell>
                            <TableCell
                              className={cn(
                                "font-medium tabular-nums",
                                pnlColor(p.realized_pnl_num),
                              )}
                            >
                              {p.realized_pnl ??
                                formatSignedCurrency(
                                  p.realized_pnl_num,
                                  currency,
                                )}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatDuration(p.duration_seconds)}
                            </TableCell>
                            <TableCell className="text-xs text-muted-foreground tabular-nums">
                              {formatUtc(p.closed_at)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TabsContent>

                <TabsContent value="orders">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Order ID</TableHead>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Filled</TableHead>
                        <TableHead>Price / Avg Px</TableHead>
                        <TableHead>Time (UTC)</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.placed_orders.length === 0 ? (
                        <TableEmpty colSpan={9}>
                          No placed orders yet
                        </TableEmpty>
                      ) : (
                        data.placed_orders.map((o, idx) => (
                          <TableRow
                            key={
                              o.client_order_id ||
                              `${o.instrument_id}-${idx}`
                            }
                          >
                            <TableCell>
                              <code className="data-cell">
                                {o.client_order_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <code className="data-cell">
                                {o.instrument_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <SideLabel side={o.side} />
                            </TableCell>
                            <TableCell>{o.order_type ?? "—"}</TableCell>
                            <TableCell>
                              <OrderStatusBadge status={o.status} />
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {o.quantity ?? o.leaves_qty ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {o.filled_qty ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {o.avg_px != null
                                ? formatNumber(o.avg_px, 4)
                                : (o.price ?? "—")}
                            </TableCell>
                            <TableCell className="text-xs text-muted-foreground tabular-nums">
                              {formatUtc(o.timestamp)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TabsContent>

                <TabsContent value="fills">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Order ID</TableHead>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Filled Qty</TableHead>
                        <TableHead>Avg Px</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Time (UTC)</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.fills.length === 0 ? (
                        <TableEmpty colSpan={7}>No fills yet</TableEmpty>
                      ) : (
                        data.fills.map((f, idx) => (
                          <TableRow
                            key={
                              f.client_order_id ||
                              `${f.instrument_id}-${idx}`
                            }
                          >
                            <TableCell>
                              <code className="data-cell">
                                {f.client_order_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <code className="data-cell">
                                {f.instrument_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell>
                              <SideLabel side={f.side} />
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {f.filled_qty ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {formatNumber(f.avg_px, 4)}
                            </TableCell>
                            <TableCell>
                              <OrderStatusBadge status={f.status} />
                            </TableCell>
                            <TableCell className="text-xs text-muted-foreground tabular-nums">
                              {formatUtc(f.timestamp)}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TabsContent>

                <TabsContent value="balances">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Account</TableHead>
                        <TableHead>Currency</TableHead>
                        <TableHead>Total</TableHead>
                        <TableHead>Free</TableHead>
                        <TableHead>Locked</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {data.balances.length === 0 ? (
                        <TableEmpty colSpan={5}>
                          No account balances available
                        </TableEmpty>
                      ) : (
                        data.balances.map((b, idx) => (
                          <TableRow
                            key={`${b.account_id || "acct"}-${b.currency || idx}`}
                          >
                            <TableCell>
                              <code className="data-cell">
                                {b.account_id || "—"}
                              </code>
                            </TableCell>
                            <TableCell className="font-medium">
                              {b.currency || "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {b.total ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {b.free ?? "—"}
                            </TableCell>
                            <TableCell className="tabular-nums">
                              {b.locked ?? "—"}
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TabsContent>
              </Tabs>
            </>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}
