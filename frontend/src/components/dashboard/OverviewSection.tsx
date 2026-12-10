import {
  OctagonAlert,
  Plus,
  Server,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  Wallet,
} from "lucide-react";
import { AccountEquityCard } from "@/components/dashboard/AccountEquityCard";
import { OverviewAttributionGrid } from "@/components/dashboard/OverviewAttributionGrid";
import { Button } from "@/components/ui/button";
import { SegmentedControl } from "@/components/backtests/ChartPrimitives";
import type {
  AccountOverviewResponse,
  OverviewMode,
  OverviewRange,
} from "@/lib/api";
import {
  formatNumber,
  formatSignedCurrency,
  formatSignedPercent,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";

export interface OverviewSectionProps {
  overview?: AccountOverviewResponse;
  mode: OverviewMode;
  range: OverviewRange;
  onChangeMode: (mode: OverviewMode) => void;
  onChangeRange: (range: OverviewRange) => void;
  atLimit: boolean;
  onOpenDeploy: () => void;
  onOpenKillSwitch: () => void;
}

export function OverviewSection({
  overview,
  mode,
  range,
  onChangeMode,
  onChangeRange,
  atLimit,
  onOpenDeploy,
  onOpenKillSwitch,
}: OverviewSectionProps) {
  const summary = overview?.summary;
  const currency = summary?.currency ?? "USD";
  const allNodes = overview?.nodes ?? [];
  const activeForKillSwitch = allNodes.filter(
    (n) => String(n.status).toLowerCase() !== "stopped",
  ).length;

  const equity = summary?.equity ?? 0;
  const balance = summary?.balance ?? 0;
  const totalPnl = summary?.total_pnl ?? 0;
  const realizedPnl = summary?.realized_pnl ?? 0;
  const unrealizedPnl = summary?.unrealized_pnl ?? 0;
  const commissions = summary?.total_commissions ?? 0;
  const runningCount = summary?.running_nodes ?? 0;
  const readyCount = summary?.ready_nodes ?? 0;
  const stoppedCount = summary?.stopped_nodes ?? 0;
  const totalNodes = summary?.total_nodes ?? 0;
  const maxNodes = summary?.max_trading_nodes ?? 2;
  const quotaPct =
    maxNodes > 0 ? Math.min(100, (totalNodes / maxNodes) * 100) : 0;

  return (
    <div className="space-y-6">
      {/* Top header + Mode selector + Kill Switch */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="page-heading">
            <span>Account overview</span>
          </h1>
          <p className="page-description">
            Live account equity, running strategies, and emergency fleet
            controls across all connected brokers.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <SegmentedControl
            options={[{ value: "all", label: "All accounts" }, { value: "paper", label: "Paper" }, { value: "live", label: "Live" }]}
            value={mode}
            onChange={onChangeMode}
            ariaLabel="Filter overview by trading mode"
          />

          <Button
            size="sm"
            disabled={atLimit}
            onClick={onOpenDeploy}
            title={atLimit ? "Delete a deployment to free a slot" : undefined}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Deploy
          </Button>

          <Button
            size="sm"
            variant="destructive"
            disabled={activeForKillSwitch === 0}
            onClick={onOpenKillSwitch}
          >
            <OctagonAlert className="h-3.5 w-3.5" aria-hidden="true" />
            Kill Switch ({activeForKillSwitch})
          </Button>
        </div>
      </div>

      {/* 4 KPI cards */}
      <div className="metric-strip">
        {/* Account Equity */}
        <div>
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Account Equity</span>
            <Wallet className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          </div>
          <div className="mt-2.5 flex items-baseline gap-2">
            <span className="text-[26px] font-semibold tabular-nums text-foreground">
              {formatNumber(equity, 2)}
            </span>
            <span className="font-mono text-xs text-muted-foreground">
              {currency}
            </span>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-muted-foreground tabular-nums">
              Wallet: {formatNumber(balance, 2)} {currency}
            </span>
            <span
              className={cn(
                "font-mono font-medium tabular-nums",
                (summary?.equity_change ?? 0) >= 0
                  ? "text-success"
                  : "text-destructive",
              )}
            >
              {formatSignedPercent(summary?.equity_change_pct ?? 0)}
            </span>
          </div>
        </div>

        {/* Total PnL */}
        <div>
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Total PnL</span>
            {totalPnl >= 0 ? (
              <TrendingUp className="h-4 w-4 text-success" aria-hidden="true" />
            ) : (
              <TrendingDown
                className="h-4 w-4 text-destructive"
                aria-hidden="true"
              />
            )}
          </div>
          <div className="mt-2.5">
            <span
              className={cn(
                "text-[26px] font-semibold tabular-nums",
                totalPnl > 0
                  ? "text-success"
                  : totalPnl < 0
                    ? "text-destructive"
                    : "text-foreground",
              )}
            >
              {formatSignedCurrency(totalPnl, currency)}
            </span>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground tabular-nums">
            <span>Real: {formatSignedCurrency(realizedPnl, currency)}</span>
            <span>Unreal: {formatSignedCurrency(unrealizedPnl, currency)}</span>
          </div>
        </div>

        {/* Running Fleet */}
        <div>
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Running Fleet</span>
            <Server className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          </div>
          <div className="mt-2.5 flex items-baseline gap-2">
            <span className="text-[26px] font-semibold tabular-nums text-foreground">
              {runningCount}
            </span>
            <span className="text-xs text-muted-foreground">
              running · {totalNodes}/{maxNodes} slots
            </span>
          </div>
          <div className="mt-2.5 space-y-1.5">
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted/40">
              <div
                className="h-full rounded-full bg-accent/70 transition-[width]"
                style={{ width: `${quotaPct}%` }}
              />
            </div>
            <div className="flex justify-between text-[11px] text-muted-foreground tabular-nums">
              <span>{readyCount} ready</span>
              <span>{stoppedCount} stopped</span>
            </div>
          </div>
        </div>

        {/* Performance & Risk */}
        <div>
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>Performance &amp; Risk</span>
            <ShieldCheck className="h-4 w-4 text-muted-foreground" aria-hidden="true" />
          </div>
          <div className="mt-2.5 flex items-baseline gap-3">
            <span className="text-[26px] font-semibold tabular-nums text-foreground">
              {summary?.win_rate_pct != null
                ? `${summary.win_rate_pct.toFixed(1)}%`
                : "—"}
            </span>
            <span className="text-xs text-muted-foreground">
              win rate ({summary?.closed_trades ?? 0} closed)
            </span>
          </div>
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground tabular-nums">
            <span>
              Max DD:{" "}
              <span className="text-destructive">
                {formatSignedPercent(summary?.max_drawdown_pct ?? 0)}
              </span>
            </span>
            <span>
              {summary?.open_positions ?? 0} pos · {summary?.open_orders ?? 0} ord · Fees{" "}
              {formatNumber(commissions, 2)}
            </span>
          </div>
        </div>
      </div>

      {/* Equity Curve */}
      <AccountEquityCard
        equityCurve={overview?.equity_curve ?? []}
        accounts={overview?.accounts ?? []}
        currency={currency}
        equity={equity}
        equityChange={summary?.equity_change ?? 0}
        equityChangePct={summary?.equity_change_pct ?? 0}
        range={range}
        onChangeRange={onChangeRange}
      />

      {/* Strategy PnL Attribution & Asset Allocation */}
      <OverviewAttributionGrid
        nodes={allNodes}
        accounts={overview?.accounts ?? []}
        currency={currency}
        balance={balance}
        realizedPnl={realizedPnl}
        unrealizedPnl={unrealizedPnl}
      />
    </div>
  );
}
