import { useMemo, useState } from "react";
import { TrendingDown, TrendingUp, Wallet } from "lucide-react";
import {
  CHART_COLORS,
  ChartEmptyState,
  ChartTooltipBox,
  SegmentedControl,
} from "@/components/backtests/ChartPrimitives";
import {
  LightweightTimeChart,
  parseToUnixSeconds,
  type ChartReferenceLine,
  type LightweightLineSeriesSpec,
  type LightweightPrimarySeriesSpec,
} from "@/components/charts/LightweightTimeChart";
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
  AccountEquityPoint,
  OverviewRange,
} from "@/lib/api";
import {
  formatCompactNumber,
  formatNumber,
  formatSignedCurrency,
  formatSignedPercent,
} from "@/lib/backtest-analytics";
import { cn } from "@/lib/utils";

type ChartView = "equity" | "return" | "drawdown";

const RANGE_OPTIONS: ReadonlyArray<{ value: OverviewRange; label: string }> = [
  { value: "1h", label: "1H" },
  { value: "24h", label: "24H" },
  { value: "7d", label: "7D" },
  { value: "30d", label: "30D" },
  { value: "all", label: "ALL" },
];

const VIEW_OPTIONS: ReadonlyArray<{ value: ChartView; label: string }> = [
  { value: "equity", label: "Equity" },
  { value: "return", label: "Return %" },
  { value: "drawdown", label: "Drawdown %" },
];

function formatTooltipTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString().replace("T", " ").slice(0, 19)} UTC`;
}

export function AccountEquityCard({
  equityCurve,
  accounts,
  currency,
  equity,
  equityChange,
  equityChangePct,
  range,
  onChangeRange,
}: {
  equityCurve: AccountEquityPoint[];
  accounts: AccountBrokerBreakdown[];
  currency: string;
  equity: number;
  equityChange: number;
  equityChangePct: number;
  range: OverviewRange;
  onChangeRange: (range: OverviewRange) => void;
}) {
  const [view, setView] = useState<ChartView>("equity");

  const isPositive = view === "drawdown" ? false : equityChange >= 0;
  const strokeColor =
    view === "drawdown"
      ? CHART_COLORS.crimson
      : isPositive
        ? CHART_COLORS.emerald
        : CHART_COLORS.crimson;

  const primarySeries = useMemo<LightweightPrimarySeriesSpec<AccountEquityPoint>>(
    () => ({
      kind: "area",
      points: equityCurve,
      getTime: (pt) => parseToUnixSeconds(pt.timestamp),
      getValue: (pt) =>
        view === "equity"
          ? pt.equity
          : view === "return"
            ? pt.return_pct
            : pt.drawdown_pct,
      color: strokeColor,
      invertFilledArea: view === "drawdown",
      lineWidth: 2,
    }),
    [equityCurve, strokeColor, view],
  );

  const secondarySeries = useMemo<LightweightLineSeriesSpec<AccountEquityPoint> | null>(
    () =>
      view === "equity" && equityCurve.length > 0
        ? {
            kind: "line",
            points: equityCurve,
            getTime: (pt) => parseToUnixSeconds(pt.timestamp),
            getValue: (pt) => pt.balance,
            color: CHART_COLORS.cyan,
            lineWidth: 1,
            dashed: true,
          }
        : null,
    [equityCurve, view],
  );

  const referenceLines = useMemo<ChartReferenceLine[]>(
    () =>
      view !== "equity"
        ? [{ value: 0, color: CHART_COLORS.reference, dashed: true }]
        : [],
    [view],
  );

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-4">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2.5">
            {equityChange >= 0 ? (
              <TrendingUp className="h-4 w-4 text-success" aria-hidden="true" />
            ) : (
              <TrendingDown
                className="h-4 w-4 text-destructive"
                aria-hidden="true"
              />
            )}
            <CardTitle>Account Equity Curve</CardTitle>
            <span
              className={cn(
                "rounded-md border px-2 py-0.5 font-mono text-xs font-semibold tabular-nums",
                equityChange >= 0
                  ? "border-success/30 bg-success/10 text-success"
                  : "border-destructive/30 bg-destructive/10 text-destructive",
              )}
            >
              {formatSignedCurrency(equityChange, currency)} (
              {formatSignedPercent(equityChangePct)})
            </span>
          </div>
          <CardDescription>
            Deduplicated account equity across connected broker profiles ({range.toUpperCase()}) · Current{" "}
            <span className="font-mono text-foreground">
              {formatNumber(equity, 2)} {currency}
            </span>
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <SegmentedControl
            options={RANGE_OPTIONS}
            value={range}
            onChange={onChangeRange}
            ariaLabel="Equity curve time range"
          />
          <SegmentedControl
            options={VIEW_OPTIONS}
            value={view}
            onChange={setView}
            ariaLabel="Equity curve display mode"
          />
        </div>
      </CardHeader>

      <CardContent className="space-y-5 pt-0">
        {equityCurve.length === 0 ? (
          <ChartEmptyState
            title="No equity snapshots yet"
            description="Deploy and run a trading node with a broker account to start recording your account equity curve."
            heightClassName="h-[260px]"
          />
        ) : (
          <LightweightTimeChart
            height={280}
            primarySeries={primarySeries}
            secondarySeries={secondarySeries}
            referenceLines={referenceLines}
            showTimeOnAxis={true}
            formatPrice={(v) =>
              view === "equity" ? formatCompactNumber(v) : `${v.toFixed(1)}%`
            }
            renderTooltip={(pt) => (
              <ChartTooltipBox
                title={formatTooltipTime(pt.timestamp)}
                rows={[
                  {
                    label: "Equity",
                    value: `${formatNumber(pt.equity, 2)} ${currency}`,
                    color: strokeColor,
                  },
                  {
                    label: "Wallet Balance",
                    value: `${formatNumber(pt.balance, 2)} ${currency}`,
                    color: CHART_COLORS.cyan,
                  },
                  {
                    label: "Unrealized PnL",
                    value: formatSignedCurrency(pt.unrealized_pnl, currency),
                    tone:
                      pt.unrealized_pnl > 0
                        ? "positive"
                        : pt.unrealized_pnl < 0
                          ? "negative"
                          : "neutral",
                  },
                  {
                    label: "Return",
                    value: formatSignedPercent(pt.return_pct),
                    tone:
                      pt.return_pct > 0
                        ? "positive"
                        : pt.return_pct < 0
                          ? "negative"
                          : "neutral",
                  },
                  {
                    label: "Drawdown",
                    value: formatSignedPercent(pt.drawdown_pct),
                    tone: pt.drawdown_pct < 0 ? "negative" : "neutral",
                  },
                  {
                    label: "Fleet / Open Pos",
                    value: `${pt.running_nodes} run · ${pt.open_positions} pos`,
                  },
                ]}
              />
            )}
          />
        )}

        {accounts.length > 0 && (
          <div className="border-t border-white/[0.08] pt-4">
            <div className="mb-2.5 flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-muted-foreground">
              <Wallet className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
              Connected broker accounts ({accounts.length})
            </div>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {accounts.map((acc) => (
                <div
                  key={acc.account_key}
                  className="rounded-xl border border-white/10 bg-white/[0.03] px-3.5 py-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-sm font-medium text-foreground">
                      {acc.label}
                    </span>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <Badge variant="secondary">
                        {acc.broker_adapter.toUpperCase()}
                      </Badge>
                      <TradingModeBadge mode={acc.trading_mode} />
                    </div>
                  </div>
                  <div className="mt-2 flex items-baseline justify-between gap-2">
                    <span className="font-mono text-base font-semibold tabular-nums text-foreground">
                      {formatNumber(acc.equity, 2)} {acc.currency}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {acc.node_count} {acc.node_count === 1 ? "node" : "nodes"} ·{" "}
                      {acc.open_positions} pos
                    </span>
                  </div>
                  {acc.balances.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {acc.balances.slice(0, 4).map((b) => (
                        <span
                          key={b.currency}
                          className="rounded-md border border-white/10 bg-white/[0.04] px-1.5 py-0.5 font-mono text-[11px] tabular-nums text-muted-foreground"
                        >
                          {formatNumber(b.total, 4)} {b.currency}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
