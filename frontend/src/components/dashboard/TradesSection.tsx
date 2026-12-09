import { ChevronLeft, ChevronRight } from "lucide-react";
import {
  LoadingRows,
  SideCell,
  TRADES_PAGE_SIZE,
} from "@/components/dashboard/shared";
import { SectionAnchor } from "@/components/layout/metrics";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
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
import type { TradesResponse } from "@/lib/api";

export interface TradesSectionProps {
  tradesData?: TradesResponse;
  isLoading: boolean;
  filterNode: string;
  tradesOffset: number;
  onChangeTradesOffset: (nextOffset: number) => void;
}

export function TradesSection({
  tradesData,
  isLoading,
  filterNode,
  tradesOffset,
  onChangeTradesOffset,
}: TradesSectionProps) {
  const match = (row: { node_id: string }) => {
    if (filterNode && row.node_id !== filterNode) return false;
    return true;
  };

  const positions = (tradesData?.positions ?? []).filter(match);
  const orders = (tradesData?.orders ?? []).filter(match);
  const fills = (tradesData?.fills ?? []).filter(match);

  const totalPositions = tradesData?.total_positions ?? positions.length;
  const totalOrders = tradesData?.total_orders ?? orders.length;
  const totalFills = tradesData?.total_fills ?? fills.length;
  const tradesLimit = Math.max(1, tradesData?.limit ?? TRADES_PAGE_SIZE);
  const hasMoreTrades = Boolean(tradesData?.has_more);
  const showTradesPagination = tradesOffset > 0 || hasMoreTrades;
  const tradesPage = Math.floor(tradesOffset / tradesLimit) + 1;
  const pageRowCount = Math.max(positions.length, orders.length, fills.length);
  const hasServerTotals =
    tradesData?.total_positions != null ||
    tradesData?.total_orders != null ||
    tradesData?.total_fills != null;
  const maxTotalRows = Math.max(totalPositions, totalOrders, totalFills);
  const tradesRangeLabel = isLoading
    ? `Page ${tradesPage} · Loading rows ${tradesOffset + 1}–${tradesOffset + tradesLimit}…`
    : pageRowCount > 0
      ? hasServerTotals
        ? `Page ${tradesPage} · Showing ${tradesOffset + 1}–${tradesOffset + pageRowCount} of ${maxTotalRows}`
        : `Page ${tradesPage} · Showing ${tradesOffset + 1}–${tradesOffset + pageRowCount}`
      : `Page ${tradesPage} · Offset ${tradesOffset}`;

  return (
    <SectionAnchor id="trades">
      <Card>
        <CardHeader>
          <div>
            <h1 className="font-heading text-xl font-semibold">
              Trading activity
            </h1>
            <CardDescription>
              Review positions, orders, and fills.
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          <Tabs defaultValue="positions">
            <TabsList>
              <TabsTrigger value="positions">
                Positions ({totalPositions})
              </TabsTrigger>
              <TabsTrigger value="orders">Orders ({totalOrders})</TabsTrigger>
              <TabsTrigger value="fills">Fills ({totalFills})</TabsTrigger>
            </TabsList>

            <TabsContent value="positions">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Deployment</TableHead>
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
                    <LoadingRows cols={7} />
                  ) : positions.length === 0 ? (
                    <TableEmpty colSpan={7}>No open positions</TableEmpty>
                  ) : (
                    positions.map((p, i) => (
                      <TableRow key={`${p.node_id}-${p.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{p.node_id}</code>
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
                        <TableCell className="tabular-nums">
                          {p.unrealized_pnl ?? "—"}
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
                    <TableHead>Deployment</TableHead>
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
                    <LoadingRows cols={7} />
                  ) : orders.length === 0 ? (
                    <TableEmpty colSpan={7}>No open orders</TableEmpty>
                  ) : (
                    orders.map((o, i) => (
                      <TableRow key={`${o.node_id}-${o.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{o.node_id}</code>
                        </TableCell>
                        <TableCell>
                          <code className="data-cell">{o.instrument_id}</code>
                        </TableCell>
                        <TableCell>
                          <SideCell side={o.side} />
                        </TableCell>
                        <TableCell>{o.order_type ?? "—"}</TableCell>
                        <TableCell>
                          {o.status ?? o.order_bucket ?? "—"}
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

            <TabsContent value="fills">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Deployment</TableHead>
                    <TableHead>Instrument</TableHead>
                    <TableHead>Side</TableHead>
                    <TableHead>Filled</TableHead>
                    <TableHead>Avg px</TableHead>
                    <TableHead>Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {isLoading ? (
                    <LoadingRows cols={6} />
                  ) : fills.length === 0 ? (
                    <TableEmpty colSpan={6}>No fills yet</TableEmpty>
                  ) : (
                    fills.map((f, i) => (
                      <TableRow key={`${f.node_id}-${f.instrument_id}-${i}`}>
                        <TableCell>
                          <code className="data-cell">{f.node_id}</code>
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
                        <TableCell>{f.status ?? "—"}</TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            </TabsContent>
          </Tabs>
          {showTradesPagination ? (
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-white/[0.08] pt-4 text-xs text-muted-foreground">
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
                  disabled={!hasMoreTrades || isLoading}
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
