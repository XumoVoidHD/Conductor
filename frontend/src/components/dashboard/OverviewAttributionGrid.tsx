import { useMemo } from "react";
import { BarChart3, Coins, Layers } from "lucide-react";
import { TradingModeBadge } from "@/components/dashboard/shared";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import type {
  AccountBrokerBreakdown,
  OverviewNodeSummary,
} from "@/lib/api";
import {
  formatNumber,
  formatSignedCurrency,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";

interface StrategyAttributionRow {
  slug: string;
  name: string;
  nodeCount: number;
  runningCount: number;
  realizedPnl: number;
  unrealizedPnl: number;
  totalPnl: number;
  totalFills: number;
  openPositions: number;
  winRatePct: number | null;
}

interface AggregatedAssetBalance {
  currency: string;
  total: number;
  free: number;
  locked: number;
}

const USD_LIKE_CURRENCIES = new Set(["USD", "USDT", "USDC", "BUSD", "FDUSD"]);

export function OverviewAttributionGrid({
  nodes,
  accounts,
  currency,
  balance,
  realizedPnl,
  unrealizedPnl,
}: {
  nodes: OverviewNodeSummary[];
  accounts: AccountBrokerBreakdown[];
  currency: string;
  balance: number;
  realizedPnl: number;
  unrealizedPnl: number;
}) {
  const strategyRows = useMemo<StrategyAttributionRow[]>(() => {
    const grouped = new Map<
      string,
      StrategyAttributionRow & { winRates: number[] }
    >();

    for (const node of nodes) {
      const slug = node.strategy_slug || "unknown";
      const existing = grouped.get(slug);
      const isRunning = String(node.status).toLowerCase() === "running";
      if (existing) {
        existing.nodeCount += 1;
        if (isRunning) existing.runningCount += 1;
        existing.realizedPnl += node.realized_pnl;
        existing.unrealizedPnl += node.unrealized_pnl;
        existing.totalPnl += node.total_pnl;
        existing.totalFills += node.total_fills;
        existing.openPositions += node.open_positions;
        if (node.win_rate_pct !== null && Number.isFinite(node.win_rate_pct)) {
          existing.winRates.push(node.win_rate_pct);
        }
      } else {
        grouped.set(slug, {
          slug,
          name: node.strategy_name || slug,
          nodeCount: 1,
          runningCount: isRunning ? 1 : 0,
          realizedPnl: node.realized_pnl,
          unrealizedPnl: node.unrealized_pnl,
          totalPnl: node.total_pnl,
          totalFills: node.total_fills,
          openPositions: node.open_positions,
          winRatePct: null,
          winRates:
            node.win_rate_pct !== null && Number.isFinite(node.win_rate_pct)
              ? [node.win_rate_pct]
              : [],
        });
      }
    }

    return Array.from(grouped.values())
      .map(({ winRates, ...row }) => ({
        ...row,
        winRatePct:
          winRates.length > 0
            ? winRates.reduce((acc, v) => acc + v, 0) / winRates.length
            : null,
      }))
      .sort(
        (a, b) =>
          Math.abs(b.totalPnl) - Math.abs(a.totalPnl) ||
          b.totalFills - a.totalFills ||
          a.name.localeCompare(b.name),
      );
  }, [nodes]);

  const maxAbsStrategyPnl = useMemo(
    () =>
      strategyRows.reduce(
        (max, row) => Math.max(max, Math.abs(row.totalPnl)),
        0,
      ),
    [strategyRows],
  );

  const assetBalances = useMemo<AggregatedAssetBalance[]>(() => {
    const byCurrency = new Map<string, AggregatedAssetBalance>();
    for (const acct of accounts) {
      for (const b of acct.balances) {
        const key = b.currency.toUpperCase();
        const existing = byCurrency.get(key);
        if (existing) {
          existing.total += b.total;
          existing.free += b.free;
          existing.locked += b.locked;
        } else {
          byCurrency.set(key, {
            currency: key,
            total: b.total,
            free: b.free,
            locked: b.locked,
          });
        }
      }
    }
    return Array.from(byCurrency.values()).sort((a, b) => b.total - a.total);
  }, [accounts]);

  const totalUsdEquiv = useMemo(
    () =>
      assetBalances.reduce(
        (sum, item) =>
          USD_LIKE_CURRENCIES.has(item.currency) ? sum + Math.max(0, item.total) : sum,
        0,
      ),
    [assetBalances],
  );

  const totalFills = useMemo(
    () => strategyRows.reduce((sum, row) => sum + row.totalFills, 0),
    [strategyRows],
  );

  return (
    <div className="grid gap-6 lg:grid-cols-12">
      {/* Left: Strategy PnL Attribution */}
      <Card className="lg:col-span-7">
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <BarChart3 className="h-4 w-4 text-accent" aria-hidden="true" />
              <CardTitle>Strategy PnL Attribution</CardTitle>
            </div>
            <CardDescription>
              Realized and unrealized performance contribution grouped by
              strategy.
            </CardDescription>
          </div>
          <div className="flex items-center gap-2 text-xs text-muted-foreground tabular-nums">
            <span>{strategyRows.length} strategies</span>
            <span>·</span>
            <span>{totalFills} fills</span>
          </div>
        </CardHeader>

        <CardContent className="space-y-3 pt-0">
          {strategyRows.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-4 py-8 text-center text-sm text-muted-foreground">
              Deploy a strategy to see per-strategy PnL attribution.
            </div>
          ) : (
            <div className="space-y-2.5">
              {strategyRows.map((row) => {
                const pct =
                  maxAbsStrategyPnl > 0
                    ? Math.max(
                        4,
                        Math.min(
                          100,
                          (Math.abs(row.totalPnl) / maxAbsStrategyPnl) * 100,
                        ),
                      )
                    : 0;
                const isPositive = row.totalPnl > 0;
                const isNegative = row.totalPnl < 0;

                return (
                  <div
                    key={row.slug}
                    className="rounded-xl border border-white/[0.08] bg-white/[0.025] px-3.5 py-2.5 transition-colors hover:border-white/15"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-foreground">
                          {row.name}
                        </span>
                        <Badge variant="secondary" className="font-mono text-[10px]">
                          {row.runningCount}/{row.nodeCount} running
                        </Badge>
                        {row.openPositions > 0 && (
                          <Badge variant="default" className="font-mono text-[10px]">
                            {row.openPositions} open
                          </Badge>
                        )}
                      </div>
                      <span
                        className={cn(
                          "font-mono text-sm font-semibold tabular-nums",
                          isPositive
                            ? "text-success"
                            : isNegative
                              ? "text-destructive"
                              : "text-foreground",
                        )}
                      >
                        {formatSignedCurrency(row.totalPnl, currency)}
                      </span>
                    </div>

                    <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                      <div
                        className={cn(
                          "h-full rounded-full transition-all",
                          isPositive
                            ? "bg-success"
                            : isNegative
                              ? "bg-destructive"
                              : "bg-white/25",
                        )}
                        style={{ width: `${pct}%` }}
                      />
                    </div>

                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-muted-foreground tabular-nums">
                      <span>
                        Real: {formatSignedCurrency(row.realizedPnl, currency)} ·
                        Unreal: {formatSignedCurrency(row.unrealizedPnl, currency)}
                      </span>
                      <span>
                        {row.totalFills} fills
                        {row.winRatePct !== null
                          ? ` · ${row.winRatePct.toFixed(1)}% win`
                          : ""}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.08] pt-3 text-xs text-muted-foreground tabular-nums">
            <span>
              Total Realized:{" "}
              <strong
                className={cn(
                  "font-mono",
                  realizedPnl > 0
                    ? "text-success"
                    : realizedPnl < 0
                      ? "text-destructive"
                      : "text-foreground",
                )}
              >
                {formatSignedCurrency(realizedPnl, currency)}
              </strong>
            </span>
            <span>
              Total Unrealized:{" "}
              <strong
                className={cn(
                  "font-mono",
                  unrealizedPnl > 0
                    ? "text-success"
                    : unrealizedPnl < 0
                      ? "text-destructive"
                      : "text-foreground",
                )}
              >
                {formatSignedCurrency(unrealizedPnl, currency)}
              </strong>
            </span>
          </div>
        </CardContent>
      </Card>

      {/* Right: Asset & Account Allocation */}
      <Card className="lg:col-span-5">
        <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <Coins className="h-4 w-4 text-amber-400" aria-hidden="true" />
              <CardTitle>Asset &amp; Wallet Allocation</CardTitle>
            </div>
            <CardDescription>
              Deduplicated balances across connected broker accounts.
            </CardDescription>
          </div>
          <span className="font-mono text-xs text-muted-foreground tabular-nums">
            {formatNumber(balance, 2)} {currency}
          </span>
        </CardHeader>

        <CardContent className="space-y-4 pt-0">
          {assetBalances.length === 0 ? (
            <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-4 py-8 text-center text-sm text-muted-foreground">
              No broker wallet balances reported yet.
            </div>
          ) : (
            <div className="space-y-2.5">
              {assetBalances.map((asset) => {
                const isUsdLike = USD_LIKE_CURRENCIES.has(asset.currency);
                const sharePct =
                  isUsdLike && totalUsdEquiv > 0
                    ? Math.min(100, (Math.max(0, asset.total) / totalUsdEquiv) * 100)
                    : null;
                const decimals = isUsdLike ? 2 : 6;

                return (
                  <div
                    key={asset.currency}
                    className="rounded-xl border border-white/[0.08] bg-white/[0.025] px-3.5 py-2.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge variant="secondary" className="font-mono text-[11px]">
                          {asset.currency}
                        </Badge>
                        {sharePct !== null && (
                          <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                            {sharePct.toFixed(1)}% of USD
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-sm font-semibold tabular-nums text-foreground">
                        {formatNumber(asset.total, decimals)}
                      </span>
                    </div>

                    {sharePct !== null && (
                      <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
                        <div
                          className="h-full rounded-full bg-amber-400/80 transition-all"
                          style={{ width: `${Math.max(2, sharePct)}%` }}
                        />
                      </div>
                    )}

                    {(asset.free > 0 || asset.locked > 0) && (
                      <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground tabular-nums">
                        <span>Free: {formatNumber(asset.free, decimals)}</span>
                        <span>Locked: {formatNumber(asset.locked, decimals)}</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}

          {accounts.length > 0 && (
            <div className="space-y-2 border-t border-white/[0.08] pt-3">
              <div className="flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Broker Accounts ({accounts.length})</span>
              </div>
              <div className="space-y-2">
                {accounts.map((acct) => (
                  <div
                    key={acct.account_key}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/[0.06] bg-white/[0.02] px-3 py-2 text-xs"
                  >
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-foreground">
                        {acct.label}
                      </span>
                      <TradingModeBadge mode={acct.trading_mode} />
                    </div>
                    <div className="flex items-center gap-3 font-mono tabular-nums">
                      <span className="text-foreground">
                        {formatNumber(acct.equity, 2)} {acct.currency}
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        {acct.node_count} nodes · {acct.open_positions} pos
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
