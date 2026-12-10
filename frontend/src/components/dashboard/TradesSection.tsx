import { useState } from "react";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import {
  LoadingRows,
  OrderStatusBadge,
  PnlCell,
  SideCell,
  TRADES_PAGE_SIZE,
} from "@/components/dashboard/shared";
import { SectionAnchor } from "@/components/layout/metrics";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { TradeRow, TradesResponse, TradingNode } from "@/lib/api";

function formatExchangeLabel(adapter?: string | null): string {
  const norm = (adapter || "").trim().toLowerCase();
  if (norm === "bybit") return "Bybit";
  if (norm === "binance") return "Binance";
  if (norm === "interactive_brokers" || norm === "ibkr") return "IBKR";
  return adapter ? adapter : "—";
}

type TradesTab =
  | "positions"
  | "orders"
  | "past_orders"
  | "closed_positions"
  | "fills";

export interface TradesSectionProps {
  tradesData?: TradesResponse;
  nodes?: TradingNode[];
  isLoading: boolean;
  filterNode: string;
  filterExchange: string;
  filterInstrument: string;
  onChangeFilterNode: (value: string) => void;
  onChangeFilterExchange: (value: string) => void;
  onChangeFilterInstrument: (value: string) => void;
  tradesOffset: number;
  onChangeTradesOffset: (nextOffset: number) => void;
  title?: string;
  headingLevel?: "h1" | "h2";
  description?: string;
}

export function TradesSection({
  tradesData,
  nodes = [],
  isLoading,
  filterNode,
  filterExchange,
  filterInstrument,
  onChangeFilterNode,
  onChangeFilterExchange,
  onChangeFilterInstrument,
  tradesOffset,
  onChangeTradesOffset,
  title = "Trading activity",
  headingLevel: Heading = "h1",
  description = "Live open positions, open orders, past orders, closed positions, and fills across running trading nodes.",
}: TradesSectionProps) {
  const [activeTab, setActiveTab] = useState<TradesTab>("positions");

  const rawPositions = tradesData?.positions ?? [];
  const rawClosedPositions = tradesData?.closed_positions ?? [];
  const rawOrders = tradesData?.orders ?? [];
  const rawPastOrders = tradesData?.past_orders ?? [];
  const rawFills = tradesData?.fills ?? [];

  const allRows: TradeRow[] = [
    ...rawPositions,
    ...rawClosedPositions,
    ...rawOrders,
    ...rawPastOrders,
    ...rawFills,
  ];

  const exchangeValues = Array.from(
    new Set(
      [
        ...nodes.map((n) => (n.broker_adapter || "").trim().toLowerCase()),
        ...allRows.map((r) => (r.broker_adapter || "").trim().toLowerCase()),
      ].filter(Boolean),
    ),
  ).sort();

  const instrumentValues = Array.from(
    new Set(
      allRows.map((r) => (r.instrument_id || "").trim()).filter(Boolean),
    ),
  ).sort();

  const match = (row: TradeRow) => {
    if (filterNode && row.node_id !== filterNode) return false;
    if (
      filterExchange &&
      (row.broker_adapter || "").trim().toLowerCase() !==
        filterExchange.toLowerCase()
    ) {
      return false;
    }
    if (
      filterInstrument &&
      (row.instrument_id || "").trim() !== filterInstrument
    ) {
      return false;
    }
    return true;
  };

  const positions = rawPositions.filter(match);
  const closedPositions = rawClosedPositions.filter(match);
  const orders = rawOrders.filter(match);
  const pastOrders = rawPastOrders.filter(match);
  const fills = rawFills.filter(match);

  const hasClientFilter = Boolean(filterInstrument);
  const totalPositions = hasClientFilter
    ? positions.length
    : (tradesData?.total_positions ?? positions.length);
  const totalClosedPositions = hasClientFilter
    ? closedPositions.length
    : (tradesData?.total_closed_positions ?? closedPositions.length);
  const totalOrders = hasClientFilter
    ? orders.length
    : (tradesData?.total_orders ?? orders.length);
  const totalPastOrders = hasClientFilter
    ? pastOrders.length
    : (tradesData?.total_past_orders ?? pastOrders.length);
  const totalFills = hasClientFilter
    ? fills.length
    : (tradesData?.total_fills ?? fills.length);

  const tradesLimit = Math.max(1, tradesData?.limit ?? TRADES_PAGE_SIZE);
  const activeTabStats: Record<TradesTab, { rows: number; total: number }> = {
    positions: { rows: positions.length, total: totalPositions },
    orders: { rows: orders.length, total: totalOrders },
    past_orders: { rows: pastOrders.length, total: totalPastOrders },
    closed_positions: {
      rows: closedPositions.length,
      total: totalClosedPositions,
    },
    fills: { rows: fills.length, total: totalFills },
  };
  const { rows: pageRowCount, total: activeTotalRows } =
    activeTabStats[activeTab];
  const hasMoreForTab =
    !hasClientFilter && tradesOffset + tradesLimit < activeTotalRows;
  const showTradesPagination = tradesOffset > 0 || hasMoreForTab;
  const tradesPage = Math.floor(tradesOffset / tradesLimit) + 1;
  const tradesRangeLabel = isLoading
    ? `Page ${tradesPage} · Loading rows ${tradesOffset + 1}–${tradesOffset + tradesLimit}…`
    : pageRowCount > 0
      ? `Page ${tradesPage} · Showing ${tradesOffset + 1}–${tradesOffset + pageRowCount} of ${activeTotalRows}`
      : `Page ${tradesPage} · Offset ${tradesOffset}`;

  const hasAnyFilter = Boolean(
    filterNode || filterExchange || filterInstrument,
  );

  return (
    <SectionAnchor id="trades">
      <Card>
        <CardHeader className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <Heading className="page-heading">{title}</Heading>
            <CardDescription>{description}</CardDescription>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-44">
              <SelectMenu
                value={filterNode}
                onValueChange={onChangeFilterNode}
                ariaLabel="Filter by trading node"
                options={[
                  { value: "", label: "All nodes" },
                  ...nodes.map((n) => ({
                    value: n.node_id,
                    label: n.node_id,
                    description: n.strategy_name || n.strategy_slug,
                  })),
                ]}
              />
            </div>
            <div className="w-40">
              <SelectMenu
                value={filterExchange}
                onValueChange={onChangeFilterExchange}
                ariaLabel="Filter by exchange"
                options={[
                  { value: "", label: "All exchanges" },
                  ...exchangeValues.map((ex) => ({
                    value: ex,
                    label: formatExchangeLabel(ex),
                  })),
                ]}
              />
            </div>
            <div className="w-52">
              <SelectMenu
                value={filterInstrument}
                onValueChange={onChangeFilterInstrument}
                ariaLabel="Filter by instrument"
                options={[
                  { value: "", label: "All instruments" },
                  ...instrumentValues.map((inst) => ({
                    value: inst,
                    label: inst,
                  })),
                ]}
              />
            </div>
            {hasAnyFilter && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => {
                  onChangeFilterNode("");
                  onChangeFilterExchange("");
                  onChangeFilterInstrument("");
                }}
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                Clear
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent>
          <Tabs
            value={activeTab}
            onValueChange={(next) => {
              setActiveTab(next as TradesTab);
              if (tradesOffset !== 0) {
                onChangeTradesOffset(0);
              }
            }}
          >
            <TabsList className="flex-wrap">
              <TabsTrigger value="positions">
                Open Positions ({totalPositions})
              </TabsTrigger>
              <TabsTrigger value="orders">
                Open Orders ({totalOrders})
              </TabsTrigger>
              <TabsTrigger value="past_orders">
                Past Orders ({totalPastOrders})
              </TabsTrigger>
              <TabsTrigger value="closed_positions">
                Closed Positions ({totalClosedPositions})
              </TabsTrigger>
              <TabsTrigger value="fills">Fills ({totalFills})</TabsTrigger>
            </TabsList>

            <TabsContent value="positions">
              <Table className={positions.length > 0 ? "min-w-[920px]" : "table-fixed [&_thead]:hidden"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead>Strategy</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Qty</TableHead>
                    <TableHead>Avg open</TableHead>
                    <TableHead>Unreal. PnL</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={8} />
                  ) : positions.length === 0 ? (
                    <TableEmpty colSpan={8}>No open positions</TableEmpty>
                  ) : (
                    positions.map((p, i) => (
                      <TableRow key={`${p.node_id}-${p.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{p.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {formatExchangeLabel(p.broker_adapter)}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          {p.strategy_name || p.strategy_slug}
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{p.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={p.side} />
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {p.quantity ?? "—"}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {p.avg_px_open ?? "—"}
                        </TableCell>
                        <TableCell>
                          <PnlCell value={p.unrealized_pnl} />
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="orders">
              <Table className={orders.length > 0 ? "min-w-[920px]" : "table-fixed [&_thead]:hidden"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Qty</TableHead>
                    <TableHead>Price</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={8} />
                  ) : orders.length === 0 ? (
                    <TableEmpty colSpan={8}>No open orders</TableEmpty>
                  ) : (
                    orders.map((o, i) => (
                      <TableRow key={`${o.node_id}-${o.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{o.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {formatExchangeLabel(o.broker_adapter)}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{o.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={o.side} />
                        </TableCell>
                        <TableCell>{o.order_type ?? "—"}</TableCell>
                        <TableCell>
                          <OrderStatusBadge
                            status={o.status ?? o.order_bucket}
                          />
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {o.quantity ?? o.leaves_qty ?? "—"}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {o.price ?? o.avg_px ?? "—"}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="past_orders">
              <Table className={pastOrders.length > 0 ? "min-w-[920px]" : "table-fixed [&_thead]:hidden"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Type</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Filled / Qty</TableHead>
                    <TableHead>Avg px</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={8} />
                  ) : pastOrders.length === 0 ? (
                    <TableEmpty colSpan={8}>No past orders</TableEmpty>
                  ) : (
                    pastOrders.map((o, i) => (
                      <TableRow key={`${o.node_id}-${o.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{o.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {formatExchangeLabel(o.broker_adapter)}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{o.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={o.side} />
                        </TableCell>
                        <TableCell>{o.order_type ?? "—"}</TableCell>
                        <TableCell>
                          <OrderStatusBadge status={o.status ?? "CLOSED"} />
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {o.filled_qty ?? o.quantity ?? "—"}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {o.avg_px ?? o.price ?? "—"}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="closed_positions">
              <Table className={closedPositions.length > 0 ? "min-w-[920px]" : "table-fixed [&_thead]:hidden"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead>Strategy</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Avg open</TableHead>
                    <TableHead>Avg close</TableHead>
                    <TableHead>Realized PnL</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={8} />
                  ) : closedPositions.length === 0 ? (
                    <TableEmpty colSpan={8}>No closed positions</TableEmpty>
                  ) : (
                    closedPositions.map((p, i) => (
                      <TableRow key={`${p.node_id}-${p.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{p.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {formatExchangeLabel(p.broker_adapter)}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          {p.strategy_name || p.strategy_slug}
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{p.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={p.side} />
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {p.avg_px_open ?? "—"}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {p.avg_px_close ?? "—"}
                        </TableCell>
                        <TableCell>
                          <PnlCell value={p.realized_pnl} />
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>

            <TabsContent value="fills">
              <Table className={fills.length > 0 ? "min-w-[920px]" : "table-fixed [&_thead]:hidden"}>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Exchange</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Filled</TableHead>
                    <TableHead>Avg px</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={7} />
                  ) : fills.length === 0 ? (
                    <TableEmpty colSpan={7}>No fills yet</TableEmpty>
                  ) : (
                    fills.map((f, i) => (
                      <TableRow key={`${f.node_id}-${f.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{f.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <Badge variant="secondary">
                            {formatExchangeLabel(f.broker_adapter)}
                          </Badge>
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{f.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={f.side} />
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {f.filled_qty ?? "—"}
                        </TableCell>
                        <TableCell className="tabular-nums">
                          {f.avg_px ?? "—"}
                        </TableCell>
                        <TableCell>
                          <OrderStatusBadge status={f.status} />
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>
          </Tabs>
          {showTradesPagination ? (
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-4 text-xs text-muted-foreground">
              <span className="tabular-nums">{tradesRangeLabel}</span>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    onChangeTradesOffset(
                      Math.max(0, tradesOffset - TRADES_PAGE_SIZE),
                    )
                  }
                  disabled={tradesOffset === 0}
                >
                  <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Prev
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    onChangeTradesOffset(tradesOffset + TRADES_PAGE_SIZE)
                  }
                  disabled={!hasMoreForTab || isLoading}
                >
                  Next
                  <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
                </Button>
              </div>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </SectionAnchor>
  );
}
