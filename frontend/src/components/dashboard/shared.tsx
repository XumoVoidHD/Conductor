import { Loader2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { TableCell, TableRow } from "@/components/ui/table";
import {
  api,
  type BacktestJob,
  type BacktestListResponse,
  type TradingNode,
} from "@/lib/api";
import { cn, pnlTone, sideTone, statusTone } from "@/lib/utils";

export type NodeAction = "run" | "stop" | "restart" | "halt" | "delete";

export const TRADES_PAGE_SIZE = 50;
export const BACKTESTS_PAGE_SIZE = 50;
export const LIST_PAGE_SIZE = 200;
export const MAX_LIST_PAGES = 50;

export function SideCell({ side }: { side?: string }) {
  const tone = sideTone(side);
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

export function StatusBadge({ status }: { status?: string }) {
  const tone = statusTone(status);
  return <Badge variant={tone}>{status || "—"}</Badge>;
}

export function PnlCell({ value }: { value?: string | number | null }) {
  const tone = pnlTone(value);
  const text =
    value == null || String(value).trim() === "" ? "—" : String(value);
  return (
    <span
      className={cn(
        "tabular-nums",
        tone === "positive" && "font-medium text-success",
        tone === "negative" && "font-medium text-destructive",
        tone === "neutral" && "text-muted-foreground",
      )}
    >
      {text}
    </span>
  );
}

export function OrderStatusBadge({ status }: { status?: string | null }) {
  const raw = String(status ?? "").trim();
  const norm = raw.toUpperCase();
  if (!norm) {
    return <span className="text-muted-foreground">—</span>;
  }
  const variant =
    norm === "FILLED"
      ? "running"
      : norm === "REJECTED" || norm === "DENIED"
        ? "destructive"
        : norm === "CANCELED" ||
            norm === "CANCELLED" ||
            norm === "EXPIRED" ||
            norm === "CLOSED"
          ? "stopped"
          : "pending";
  return <Badge variant={variant}>{raw}</Badge>;
}

export function TradingModeBadge({ mode }: { mode?: string }) {
  const normalized = String(mode || "").toLowerCase();
  if (!normalized) {
    return <span className="text-muted-foreground">—</span>;
  }
  const variant =
    normalized === "live"
      ? "destructive"
      : normalized === "paper"
        ? "running"
        : normalized === "backtest"
          ? "pending"
          : "secondary";
  return <Badge variant={variant}>{normalized}</Badge>;
}

export function BacktestStatusBadge({ status }: { status?: string }) {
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

export function LoadingRows({ cols }: { cols: number }) {
  return (
    <TableRow>
      <TableCell colSpan={cols} className="h-24 text-center">
        <Loader2
          className="mx-auto h-5 w-5 animate-spin text-muted-foreground"
          aria-label="Loading"
        />
      </TableCell>
    </TableRow>
  );
}

export async function fetchAllNodes(): Promise<{
  nodes: TradingNode[];
  node_count: number;
  max_trading_nodes: number;
}> {
  const all: TradingNode[] = [];
  let offset = 0;
  let nodeCount = 0;
  let maxNodes = 2;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<{
      nodes: TradingNode[];
      node_count: number;
      max_trading_nodes: number;
      has_more?: boolean;
    }>(`/api/v1/nodes?limit=${LIST_PAGE_SIZE}&offset=${offset}`);
    const items = page.nodes ?? [];
    all.push(...items);
    nodeCount = page.node_count ?? all.length;
    maxNodes = page.max_trading_nodes ?? maxNodes;
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return {
    nodes: all,
    node_count: nodeCount,
    max_trading_nodes: maxNodes,
  };
}

export async function fetchAllBacktests(): Promise<{
  jobs: BacktestJob[];
  total: number;
}> {
  const all: BacktestJob[] = [];
  let cursor: string | null = null;
  let total = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const qs = new URLSearchParams({ limit: String(BACKTESTS_PAGE_SIZE) });
    if (cursor) qs.set("cursor", cursor);
    const page = await api<BacktestListResponse>(
      `/api/v1/backtests?${qs.toString()}`,
    );
    const items = page.backtests ?? page.items ?? [];
    all.push(...items);
    total = page.total ?? all.length;
    if (!page.has_more || !page.next_cursor || items.length === 0) break;
    cursor = page.next_cursor;
  }
  return { jobs: all, total };
}
