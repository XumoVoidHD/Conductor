import { useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  FlaskConical,
  KeyRound,
  Loader2,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCw,
  Square,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { AppShell, PageIntro } from "@/components/layout/app-shell";
import { SectionAnchor, StatCard } from "@/components/layout/metrics";
import { TradingModeLabel } from "@/components/layout/trading-mode-switcher";
import { LogDialog } from "@/components/LogDialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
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
  ApiError,
  type BacktestCreateRequest,
  type BacktestJob,
  type BacktestListResponse,
  type BrokerAdapter,
  type BrokerProfile,
  type BrokerProfileCreateRequest,
  type BrokerProfileListResponse,
  type Strategy,
  type TradesResponse,
  type TradingNode,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { useTradingMode, type TradingMode } from "@/lib/trading-mode-context";
import { cn, sideTone, statusTone } from "@/lib/utils";

function SideCell({ side }: { side?: string }) {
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

function StatusBadge({ status }: { status?: string }) {
  const tone = statusTone(status);
  return <Badge variant={tone === "stopped" ? "stopped" : tone}>{status || "—"}</Badge>;
}

function TradingModeBadge({ mode }: { mode?: string }) {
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

function EnvironmentBadge({ environment }: { environment?: string }) {
  const normalized = String(environment || "").toLowerCase();
  if (!normalized) return <span className="text-muted-foreground">—</span>;
  const variant =
    normalized === "mainnet" || normalized === "live"
      ? "destructive"
      : normalized === "testnet" || normalized === "paper" || normalized === "demo"
        ? "running"
        : "secondary";
  return <Badge variant={variant}>{normalized}</Badge>;
}

function BacktestStatusBadge({ status }: { status?: string }) {
  const normalized = String(status || "").toLowerCase();
  const variant =
    normalized === "completed" || normalized === "succeeded" || normalized === "done"
      ? "running"
      : normalized === "failed" || normalized === "error" || normalized === "cancelled"
        ? "destructive"
        : normalized === "running" ||
            normalized === "queued" ||
            normalized === "pending" ||
            normalized === "starting"
          ? "pending"
          : "stopped";
  return <Badge variant={variant}>{status || "—"}</Badge>;
}

function LoadingRows({ cols }: { cols: number }) {
  return (
    <TableRow>
      <TableCell colSpan={cols} className="h-24 text-center">
        <Loader2 className="mx-auto h-5 w-5 animate-spin text-muted-foreground" aria-label="Loading" />
      </TableCell>
    </TableRow>
  );
}

type NodeAction = "run" | "stop" | "restart" | "halt" | "delete";

const TRADES_PAGE_SIZE = 50;
const BACKTESTS_PAGE_SIZE = 50;
const LIST_PAGE_SIZE = 200;
const MAX_LIST_PAGES = 50;

const BINANCE_ENVIRONMENTS = ["testnet", "paper", "demo", "mainnet"] as const;
const BYBIT_ENVIRONMENTS = ["testnet", "paper", "demo", "mainnet"] as const;
const IBKR_ENVIRONMENTS = ["paper", "live"] as const;
const TIMEFRAME_OPTIONS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"] as const;

function adapterLabel(adapter: string): string {
  if (adapter === "binance") return "Binance";
  if (adapter === "bybit") return "Bybit";
  if (adapter === "interactive_brokers") return "Interactive Brokers";
  return adapter || "—";
}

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
    return Number.isInteger(value) ? String(value) : value.toFixed(4).replace(/\.?0+$/, "");
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function formatBrokerMetadataSummary(metadata: Record<string, unknown> | undefined): string[] {
  if (!metadata) return [];
  const items: string[] = [];
  if (typeof metadata.account_type === "string" && metadata.account_type) {
    items.push(`Account: ${metadata.account_type}`);
  }
  if (Array.isArray(metadata.product_types) && metadata.product_types.length > 0) {
    items.push(`Products: ${metadata.product_types.map(String).join(", ")}`);
  }
  if (Array.isArray(metadata.instrument_ids) && metadata.instrument_ids.length > 0) {
    items.push(`Instruments: ${metadata.instrument_ids.map(String).join(", ")}`);
  }
  if (Array.isArray(metadata.load_contracts) && metadata.load_contracts.length > 0) {
    const specs = metadata.load_contracts
      .map((c) => {
        if (!c || typeof c !== "object") return String(c);
        const rec = c as Record<string, unknown>;
        return `${rec.secType ?? ""} ${rec.symbol ?? ""} (${rec.exchange ?? ""}/${rec.currency ?? ""})`.trim();
      })
      .filter(Boolean);
    if (specs.length > 0) items.push(`Contracts: ${specs.join(", ")}`);
  }
  if (typeof metadata.use_regular_trading_hours === "boolean") {
    items.push(`RTH: ${metadata.use_regular_trading_hours ? "On" : "Off"}`);
  }
  return items;
}

async function fetchAllStrategies(): Promise<{ strategies: Strategy[] }> {
  const all: Strategy[] = [];
  let offset = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<{ strategies: Strategy[]; has_more?: boolean }>(
      `/api/v1/strategies?limit=${LIST_PAGE_SIZE}&offset=${offset}`,
    );
    const items = page.strategies ?? [];
    all.push(...items);
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return { strategies: all };
}

async function fetchAllNodes(): Promise<{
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

async function fetchAllBrokers(): Promise<{ profiles: BrokerProfile[]; total: number }> {
  const all: BrokerProfile[] = [];
  let offset = 0;
  let total = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<BrokerProfileListResponse>(
      `/api/v1/brokers?limit=${LIST_PAGE_SIZE}&offset=${offset}`,
    );
    const items = page.profiles ?? [];
    all.push(...items);
    total = page.total ?? all.length;
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return { profiles: all, total };
}

async function fetchAllBacktests(): Promise<{ jobs: BacktestJob[]; total: number }> {
  const all: BacktestJob[] = [];
  let offset = 0;
  let total = 0;
  for (let pageIdx = 0; pageIdx < MAX_LIST_PAGES; pageIdx += 1) {
    const page = await api<BacktestListResponse>(
      `/api/v1/backtests?limit=${BACKTESTS_PAGE_SIZE}&offset=${offset}`,
    );
    const items = page.backtests ?? page.items ?? [];
    all.push(...items);
    total = page.total ?? all.length;
    if (!page.has_more || items.length === 0) break;
    offset += items.length;
  }
  return { jobs: all, total };
}

function deployIntentKey(
  strategyId: string,
  mode: Exclude<TradingMode, "backtest">,
  brokerProfileId: string | null,
): string {
  return `${strategyId}:${mode}:${brokerProfileId || "env"}`;
}

function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  return `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}${Math.random().toString(16).slice(2)}`;
}

export function DashboardPage() {
  const { user, logout } = useAuth();
  const { mode } = useTradingMode();
  const qc = useQueryClient();
  const [filterNode, setFilterNode] = useState("");
  const [filterBroker, setFilterBroker] = useState("");
  const [tradesOffset, setTradesOffset] = useState(0);
  const [logNodeId, setLogNodeId] = useState<string | null>(null);
  const [selectedProfileByStrategy, setSelectedProfileByStrategy] = useState<Record<string, string>>({});
  const pendingDeployKeysRef = useRef<Record<string, string>>({});

  // Broker Vault form state (raw secret fields are cleared immediately after submit)
  const [brokerLabel, setBrokerLabel] = useState("");
  const [brokerAdapter, setBrokerAdapter] = useState<BrokerAdapter>("bybit");
  const [brokerEnvironment, setBrokerEnvironment] = useState<string>("testnet");
  const [bybitApiKey, setBybitApiKey] = useState("");
  const [bybitApiSecret, setBybitApiSecret] = useState("");
  const [bybitProductType, setBybitProductType] = useState("");
  const [bybitInstrumentIds, setBybitInstrumentIds] = useState("");
  const [binanceAccountType, setBinanceAccountType] = useState("");
  const [ibAccountId, setIbAccountId] = useState("");
  const [ibHost, setIbHost] = useState("127.0.0.1");
  const [ibPort, setIbPort] = useState("4002");
  const [ibClientId, setIbClientId] = useState("1");
  const [ibSymbol, setIbSymbol] = useState("");
  const [ibSecType, setIbSecType] = useState("STK");
  const [ibExchange, setIbExchange] = useState("SMART");
  const [ibCurrency, setIbCurrency] = useState("USD");
  const [ibUseRth, setIbUseRth] = useState(true);

  // Backtest launcher state
  const [btStrategyId, setBtStrategyId] = useState("");
  const [btSymbol, setBtSymbol] = useState("BTCUSDT");
  const [btTimeframe, setBtTimeframe] = useState("1h");
  const [btStartDate, setBtStartDate] = useState(() => defaultBacktestDates().start);
  const [btEndDate, setBtEndDate] = useState(() => defaultBacktestDates().end);
  const [btInitialBalance, setBtInitialBalance] = useState("10000");

  function getOrCreateDeployKey(intentKey: string): string {
    const existing = pendingDeployKeysRef.current[intentKey];
    if (existing) return existing;
    const generated = newIdempotencyKey();
    pendingDeployKeysRef.current[intentKey] = generated;
    return generated;
  }

  function handleFilterNodeChange(value: string) {
    setFilterNode(value);
    setTradesOffset(0);
  }

  function handleFilterBrokerChange(value: string) {
    setFilterBroker(value);
    setTradesOffset(0);
  }

  function handleAdapterChange(nextAdapter: BrokerAdapter) {
    setBrokerAdapter(nextAdapter);
    setBrokerEnvironment(nextAdapter === "interactive_brokers" ? "paper" : "testnet");
  }

  function handleBrokerEnvironmentChange(nextEnv: string) {
    setBrokerEnvironment(nextEnv);
    if (brokerAdapter === "interactive_brokers") {
      if (nextEnv === "live" && ibPort === "4002") setIbPort("4001");
      if (nextEnv === "paper" && ibPort === "4001") setIbPort("4002");
    }
  }

  const statusQuery = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () => api<{ redis_ok: boolean; user_id: string }>("/api/v1/status"),
    refetchInterval: 30_000,
  });

  const strategiesQuery = useQuery({
    queryKey: ["strategies", user?.id],
    queryFn: fetchAllStrategies,
    refetchInterval: 15_000,
  });

  const nodesQuery = useQuery({
    queryKey: ["nodes", user?.id],
    queryFn: fetchAllNodes,
    refetchInterval: 10_000,
  });

  const brokersQuery = useQuery({
    queryKey: ["brokers", user?.id],
    queryFn: fetchAllBrokers,
    refetchInterval: 30_000,
  });

  const backtestsQuery = useQuery({
    queryKey: ["backtests", user?.id],
    queryFn: fetchAllBacktests,
    refetchInterval: (query) => {
      const jobs = query.state.data?.jobs ?? [];
      const hasActive = jobs.some((j) =>
        ["queued", "pending", "running", "starting"].includes((j.status || "").toLowerCase()),
      );
      return hasActive ? 3_000 : 15_000;
    },
  });

  const tradesQuery = useQuery({
    queryKey: ["trades", user?.id, tradesOffset, filterNode, filterBroker],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(TRADES_PAGE_SIZE),
        offset: String(tradesOffset),
      });
      if (filterNode) params.set("node_id", filterNode);
      if (filterBroker) params.set("broker", filterBroker);
      return api<TradesResponse>(`/api/v1/trades?${params.toString()}`);
    },
    refetchInterval: 15_000,
  });

  const nodeAction = useMutation({
    mutationFn: ({ action, node_id }: { action: NodeAction; node_id: string }) => {
      const encodedId = encodeURIComponent(node_id);
      if (action === "delete") {
        return api(`/api/v1/nodes/${encodedId}`, {
          method: "DELETE",
        });
      }
      return api(`/api/v1/nodes/${encodedId}/${action}`, {
        method: "POST",
      });
    },
    onSuccess: (_, { action }) => {
      toast.success(action.charAt(0).toUpperCase() + action.slice(1));
      void qc.invalidateQueries({ queryKey: ["nodes"] });
      void qc.invalidateQueries({ queryKey: ["trades"] });
      void qc.invalidateQueries({ queryKey: ["strategies"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deploy = useMutation({
    mutationFn: ({
      strategy_id,
      mode: deployMode,
      broker_profile_id,
      idempotencyKey,
    }: {
      strategy_id: string;
      mode: Exclude<TradingMode, "backtest">;
      broker_profile_id: string | null;
      intentKey: string;
      idempotencyKey: string;
    }) =>
      api<{ node_id?: string }>("/api/v1/nodes", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          strategy_id,
          mode: deployMode,
          broker_profile_id,
        }),
      }),
    onSuccess: (data, { intentKey }) => {
      delete pendingDeployKeysRef.current[intentKey];
      toast.success(`Deployed → ${data.node_id || "ok"}`);
      void qc.invalidateQueries({ queryKey: ["nodes"] });
      void qc.invalidateQueries({ queryKey: ["trades"] });
      void qc.invalidateQueries({ queryKey: ["strategies"] });
    },
    onError: (err: Error, { intentKey }) => {
      if (
        err instanceof ApiError &&
        err.status >= 400 &&
        err.status < 500 &&
        err.status !== 408 &&
        err.status !== 409 &&
        err.status !== 429
      ) {
        delete pendingDeployKeysRef.current[intentKey];
      }
      toast.error(err.message);
    },
  });

  const createBrokerProfile = useMutation({
    mutationFn: (payload: BrokerProfileCreateRequest) =>
      api<BrokerProfile>("/api/v1/brokers", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (profile) => {
      // Clear credentials immediately so raw secrets are never retained in UI state.
      setBrokerLabel("");
      setBybitApiKey("");
      setBybitApiSecret("");
      setBybitProductType("");
      setBybitInstrumentIds("");
      setBinanceAccountType("");
      setIbAccountId("");
      setIbSymbol("");
      toast.success(`Broker profile "${profile.label}" saved`);
      void qc.invalidateQueries({ queryKey: ["brokers"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteBrokerProfile = useMutation({
    mutationFn: (profileId: string) =>
      api(`/api/v1/brokers/${encodeURIComponent(profileId)}`, {
        method: "DELETE",
      }),
    onSuccess: (_, profileId) => {
      setSelectedProfileByStrategy((prev) => {
        const next = { ...prev };
        for (const [stratId, selectedId] of Object.entries(next)) {
          if (selectedId === profileId) {
            delete next[stratId];
          }
        }
        return next;
      });
      toast.success("Broker profile deleted");
      void qc.invalidateQueries({ queryKey: ["brokers"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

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

  const strategies = strategiesQuery.data?.strategies ?? [];
  const brokerProfiles = brokersQuery.data?.profiles ?? [];
  const backtestJobs = backtestsQuery.data?.jobs ?? [];
  const nodes = nodesQuery.data?.nodes ?? [];
  const quotaUsed = nodesQuery.data?.node_count ?? nodes.length;
  const quotaMax = nodesQuery.data?.max_trading_nodes ?? user?.trading_nodes ?? 2;
  const atLimit = quotaUsed >= quotaMax;

  const brokerProfileMap = useMemo(() => {
    const map = new Map<string, BrokerProfile>();
    brokerProfiles.forEach((p) => map.set(p.id, p));
    return map;
  }, [brokerProfiles]);

  const getSelectedBrokerId = (strategyId: string): string => {
    const selected = selectedProfileByStrategy[strategyId] ?? "";
    return selected && brokerProfileMap.has(selected) ? selected : "";
  };

  const effectiveBtStrategyId =
    btStrategyId && strategies.some((s) => s.id === btStrategyId)
      ? btStrategyId
      : (strategies[0]?.id ?? "");

  const brokers = useMemo(() => {
    const set = new Set<string>();
    nodes.forEach((n) => n.broker_adapter && set.add(n.broker_adapter));
    tradesQuery.data?.positions.forEach((r) => r.broker_adapter && set.add(r.broker_adapter));
    return [...set].sort();
  }, [nodes, tradesQuery.data]);

  const match = (row: { node_id: string; broker_adapter?: string }) => {
    if (filterNode && row.node_id !== filterNode) return false;
    if (filterBroker && row.broker_adapter !== filterBroker) return false;
    return true;
  };

  const filteredNodes = nodes.filter(match);
  const positions = (tradesQuery.data?.positions ?? []).filter(match);
  const orders = (tradesQuery.data?.orders ?? []).filter(match);
  const fills = (tradesQuery.data?.fills ?? []).filter(match);

  const totalPositions = tradesQuery.data?.total_positions ?? positions.length;
  const totalOrders = tradesQuery.data?.total_orders ?? orders.length;
  const totalFills = tradesQuery.data?.total_fills ?? fills.length;
  const tradesLimit = Math.max(1, tradesQuery.data?.limit ?? TRADES_PAGE_SIZE);
  const hasMoreTrades = Boolean(tradesQuery.data?.has_more);
  const showTradesPagination = tradesOffset > 0 || hasMoreTrades;
  const tradesPage = Math.floor(tradesOffset / tradesLimit) + 1;
  const pageRowCount = Math.max(positions.length, orders.length, fills.length);
  const hasServerTotals =
    tradesQuery.data?.total_positions != null ||
    tradesQuery.data?.total_orders != null ||
    tradesQuery.data?.total_fills != null;
  const maxTotalRows = Math.max(totalPositions, totalOrders, totalFills);
  const tradesRangeLabel = tradesQuery.isLoading
    ? `Page ${tradesPage} · Loading rows ${tradesOffset + 1}–${tradesOffset + tradesLimit}…`
    : pageRowCount > 0
      ? hasServerTotals
        ? `Page ${tradesPage} · Showing ${tradesOffset + 1}–${tradesOffset + pageRowCount} of ${maxTotalRows}`
        : `Page ${tradesPage} · Showing ${tradesOffset + 1}–${tradesOffset + pageRowCount}`
      : `Page ${tradesPage} · Offset ${tradesOffset}`;

  async function handleNodeAction(action: NodeAction, nodeId: string) {
    try {
      await nodeAction.mutateAsync({ action, node_id: nodeId });
    } catch (err) {
      if (err instanceof ApiError && (err.code === "node_gone" || err.status === 410)) {
        toast.error(err.message);
        void qc.invalidateQueries({ queryKey: ["nodes"] });
      }
    }
  }

  function handleCreateBroker(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const label = brokerLabel.trim();
    if (!label) {
      toast.error("Broker profile label is required");
      return;
    }

    if (brokerAdapter === "binance" || brokerAdapter === "bybit") {
      const apiKey = bybitApiKey.trim();
      const apiSecret = bybitApiSecret.trim();
      if (!apiKey || !apiSecret) {
        toast.error(`${adapterLabel(brokerAdapter)} API key and API secret are required`);
        return;
      }
      const instrumentIds = bybitInstrumentIds
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
      const metadata: Record<string, unknown> = {};
      if (brokerAdapter === "bybit" && bybitProductType) {
        metadata.product_types = [bybitProductType];
      }
      if (brokerAdapter === "binance" && binanceAccountType) {
        metadata.account_type = binanceAccountType;
      }
      if (instrumentIds.length > 0) metadata.instrument_ids = instrumentIds;

      createBrokerProfile.mutate({
        label,
        adapter: brokerAdapter,
        environment: brokerEnvironment,
        credentials: {
          api_key: apiKey,
          api_secret: apiSecret,
        },
        ...(Object.keys(metadata).length > 0 ? { metadata } : {}),
      });
      return;
    }

    const accountId = ibAccountId.trim();
    const host = ibHost.trim();
    const port = Number.parseInt(ibPort, 10);
    const clientId = Number.parseInt(ibClientId, 10);
    if (!accountId || !host) {
      toast.error("Interactive Brokers account ID and IBG host are required");
      return;
    }
    if (!Number.isFinite(port) || port < 1 || port > 65535) {
      toast.error("IBG port must be between 1 and 65535");
      return;
    }
    if (!Number.isFinite(clientId) || clientId < 0) {
      toast.error("IBG client ID must be a non-negative integer");
      return;
    }

    const symbol = ibSymbol.trim().toUpperCase();
    const metadata: Record<string, unknown> = {
      use_regular_trading_hours: ibUseRth,
    };
    if (symbol) {
      metadata.load_contracts = [
        {
          secType: ibSecType || "STK",
          symbol,
          exchange: ibExchange.trim().toUpperCase() || "SMART",
          currency: ibCurrency.trim().toUpperCase() || "USD",
        },
      ];
    }

    createBrokerProfile.mutate({
      label,
      adapter: "interactive_brokers",
      environment: brokerEnvironment,
      credentials: {
        account_id: accountId,
        ibg_host: host,
        ibg_port: port,
        ibg_client_id: clientId,
      },
      metadata,
    });
  }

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
    if (strictDates && (!Number.isFinite(parsedBalance) || parsedBalance <= 0)) {
      toast.error("Initial balance must be a positive number");
      return;
    }

    runBacktest.mutate({
      strategy_id: strategyId,
      symbol: btSymbol.trim().toUpperCase() || "BTCUSDT",
      timeframe: btTimeframe || "1h",
      start_date: isoRange.startIso,
      end_date: isoRange.endIso,
      initial_balance: Number.isFinite(parsedBalance) && parsedBalance > 0 ? parsedBalance : 10000,
    });
  }

  function handleRunBacktestForm(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    launchBacktestForStrategy(effectiveBtStrategyId, true);
  }

  const strategyCount = strategies.length;
  const strategyModeDescription =
    mode === "backtest"
      ? "Queue historical backtest jobs"
      : mode === "live"
        ? "Deploy a strategy to provision a live trading worker"
        : "Deploy a strategy to provision a paper trading worker";

  return (
    <AppShell username={user?.username} redisOk={statusQuery.data?.redis_ok} onLogout={logout}>
      <PageIntro
        title="Overview"
        description="Deploy strategies in Paper or Live mode, manage per-user broker credentials, run backtests, and monitor worker activity."
      />

      <div className="mb-8 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Node quota"
          value={`${quotaUsed} / ${quotaMax}`}
          hint={atLimit ? "Delete a node to free a slot" : "Stopped nodes still count"}
          tone={atLimit ? "warning" : "default"}
        />
        <StatCard
          label="Strategies"
          value={strategyCount}
          hint={`${brokerProfiles.length} broker profiles · ${backtestJobs.length} backtests`}
        />
        <StatCard
          label="Open positions"
          value={totalPositions}
          hint={`${totalOrders} orders · ${totalFills} fills`}
          tone="accent"
        />
        <StatCard
          label="Filtered nodes"
          value={filteredNodes.length}
          hint={filterNode || filterBroker ? "Filters active" : "All workers visible"}
        />
      </div>

      <div className="space-y-10">
        <SectionAnchor id="strategies">
          <Card>
            <CardHeader>
              <div>
                <div className="flex flex-wrap items-center gap-2.5">
                  <CardTitle>Strategy vault</CardTitle>
                  <Badge
                    variant={
                      mode === "live"
                        ? "destructive"
                        : mode === "paper"
                          ? "running"
                          : "pending"
                    }
                  >
                    <TradingModeLabel mode={mode} /> mode
                  </Badge>
                </div>
                <CardDescription>{strategyModeDescription}</CardDescription>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void qc.invalidateQueries({ queryKey: ["strategies"] })}
                disabled={strategiesQuery.isFetching}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", strategiesQuery.isFetching && "animate-spin")}
                  aria-hidden="true"
                />
                Refresh
              </Button>
            </CardHeader>
            <CardContent>
              {strategiesQuery.isLoading ? (
                <div className="flex h-24 items-center justify-center">
                  <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" aria-label="Loading strategies" />
                </div>
              ) : (
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {strategies.map((s) => {
                    const selectedProfileId = getSelectedBrokerId(s.id);
                    const selectedProfile = selectedProfileId
                      ? brokerProfileMap.get(selectedProfileId)
                      : undefined;
                    const isPaperLiveMismatch =
                      mode === "paper" &&
                      selectedProfile &&
                      (selectedProfile.environment === "mainnet" ||
                        selectedProfile.environment === "live");
                    const isLiveSandboxHint =
                      mode === "live" &&
                      selectedProfile &&
                      (selectedProfile.environment === "testnet" ||
                        selectedProfile.environment === "paper" ||
                        selectedProfile.environment === "demo");
                    const isDeployingThis =
                      deploy.isPending && deploy.variables?.strategy_id === s.id;
                    const isBacktestingThis =
                      runBacktest.isPending && runBacktest.variables?.strategy_id === s.id;

                    return (
                      <article
                        key={s.id}
                        className="group flex flex-col rounded-xl border border-white/[0.08] bg-white/[0.04] p-5 backdrop-blur-sm transition-all duration-300 hover:border-accent/25 hover:bg-white/[0.07] hover:shadow-glow-sm"
                      >
                        <div className="flex-1">
                          <div className="flex items-start justify-between gap-2">
                            <h4 className="font-heading text-base font-semibold group-hover:text-accent transition-colors">
                              {s.name}
                            </h4>
                            <TradingModeBadge mode={mode} />
                          </div>
                          <p className="mt-1.5 line-clamp-2 text-sm text-muted-foreground">{s.description}</p>
                          <p className="mt-3 font-mono text-[11px] text-muted-foreground/80">{s.module}</p>
                        </div>

                        <div className="mt-4 flex flex-col gap-1.5 border-t border-white/[0.06] pt-3">
                          <Label htmlFor={`broker-select-${s.id}`} className="mb-0">
                            Broker profile
                          </Label>
                          <Select
                            id={`broker-select-${s.id}`}
                            value={selectedProfileId}
                            disabled={mode === "backtest"}
                            onChange={(e) =>
                              setSelectedProfileByStrategy((prev) => ({
                                ...prev,
                                [s.id]: e.target.value,
                              }))
                            }
                            className="w-full min-w-0 px-3"
                            aria-label={`Broker profile for ${s.name}`}
                          >
                            <option value="">Server default (.env)</option>
                            {brokerProfiles.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.label} · {adapterLabel(p.adapter)} ({p.environment})
                              </option>
                            ))}
                          </Select>
                          {mode === "backtest" ? (
                            <p className="text-[11px] text-muted-foreground">
                              Backtest jobs are queued ({btSymbol.trim().toUpperCase() || "BTCUSDT"} · {btTimeframe}) — no live broker needed.
                            </p>
                          ) : isPaperLiveMismatch ? (
                            <p className="text-[11px] text-amber-300">
                              Mainnet/live profile selected while header is in Paper mode.
                            </p>
                          ) : isLiveSandboxHint ? (
                            <p className="text-[11px] text-muted-foreground">
                              Sandbox profile selected — orders route to {selectedProfile.environment}.
                            </p>
                          ) : brokerProfiles.length === 0 ? (
                            <p className="text-[11px] text-muted-foreground">
                              Using .env default. Add saved credentials in{" "}
                              <a href="#brokers" className="text-accent underline-offset-2 hover:underline">
                                Broker vault
                              </a>
                              .
                            </p>
                          ) : null}
                        </div>

                        {mode === "backtest" ? (
                          <Button
                            size="sm"
                            className="mt-4 w-full sm:w-auto"
                            disabled={runBacktest.isPending}
                            onClick={() => launchBacktestForStrategy(s.id)}
                          >
                            {isBacktestingThis ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                            ) : (
                              <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                            )}
                            Run backtest
                          </Button>
                        ) : (
                          <Button
                            size="sm"
                            className="mt-4 w-full sm:w-auto"
                            disabled={atLimit || deploy.isPending}
                            onClick={() => {
                              const profileId = selectedProfileId || null;
                              const intentKey = deployIntentKey(s.id, mode, profileId);
                              deploy.mutate({
                                strategy_id: s.id,
                                mode,
                                broker_profile_id: profileId,
                                intentKey,
                                idempotencyKey: getOrCreateDeployKey(intentKey),
                              });
                            }}
                            title={atLimit ? "Delete a node to free a slot" : undefined}
                          >
                            {isDeployingThis ? (
                              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                            ) : null}
                            {mode === "live" ? "Deploy live worker" : "Deploy paper worker"}
                          </Button>
                        )}
                      </article>
                    );
                  })}
                  {!strategies.length && (
                    <p className="text-sm text-muted-foreground md:col-span-2 xl:col-span-3">
                      No strategies in catalog
                    </p>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
        </SectionAnchor>

        <SectionAnchor id="nodes">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Trading nodes</CardTitle>
                <CardDescription>Run, halt, stop, restart, stream logs, or remove workers</CardDescription>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <Select
                  value={filterNode}
                  onChange={(e) => handleFilterNodeChange(e.target.value)}
                  aria-label="Filter by node"
                >
                  <option value="">All nodes</option>
                  {nodes.map((n) => (
                    <option key={n.node_id} value={n.node_id}>
                      {n.node_id}
                    </option>
                  ))}
                </Select>
                <Select
                  value={filterBroker}
                  onChange={(e) => handleFilterBrokerChange(e.target.value)}
                  aria-label="Filter by broker"
                >
                  <option value="">All brokers</option>
                  {brokers.map((b) => (
                    <option key={b} value={b}>
                      {b}
                    </option>
                  ))}
                </Select>
                <Button
                  variant="outline"
                  size="icon"
                  onClick={() => void qc.invalidateQueries({ queryKey: ["nodes"] })}
                  disabled={nodesQuery.isFetching}
                  aria-label="Refresh nodes"
                >
                  <RefreshCw className={cn("h-3.5 w-3.5", nodesQuery.isFetching && "animate-spin")} />
                </Button>
              </div>
            </CardHeader>
            <CardContent className="pt-0">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Node</TableHead>
                    <TableHead>Strategy</TableHead>
                    <TableHead>Mode</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Broker</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {nodesQuery.isLoading ? (
                    <LoadingRows cols={6} />
                  ) : filteredNodes.length === 0 ? (
                    <TableEmpty colSpan={6}>
                      No nodes{filterNode || filterBroker ? " match filters" : ""}
                    </TableEmpty>
                  ) : (
                    filteredNodes.map((n) => {
                      const linkedProfile = n.broker_profile_id
                        ? brokerProfileMap.get(n.broker_profile_id)
                        : undefined;
                      return (
                        <TableRow key={n.node_id}>
                          <TableCell>
                            <code className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-accent">
                              {n.node_id}
                            </code>
                          </TableCell>
                          <TableCell>{n.strategy_name || n.strategy_slug}</TableCell>
                          <TableCell>
                            <TradingModeBadge mode={n.trading_mode} />
                          </TableCell>
                          <TableCell>
                            <StatusBadge status={n.status || (n.alive ? "Ready" : "Stopped")} />
                          </TableCell>
                          <TableCell className="text-muted-foreground">
                            {linkedProfile ? (
                              <div className="flex flex-col">
                                <span className="text-foreground">{linkedProfile.label}</span>
                                <span className="text-xs text-muted-foreground">
                                  {n.broker_adapter || linkedProfile.adapter}
                                </span>
                              </div>
                            ) : (
                              n.broker_adapter || "—"
                            )}
                          </TableCell>
                          <TableCell>
                            <div className="flex flex-wrap justify-end gap-1">
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => void handleNodeAction("run", n.node_id)}
                                disabled={nodeAction.isPending}
                              >
                                <Play className="h-3 w-3" aria-hidden="true" /> Run
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleNodeAction("halt", n.node_id)}
                                disabled={nodeAction.isPending}
                              >
                                <Pause className="h-3 w-3" aria-hidden="true" /> Halt
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleNodeAction("stop", n.node_id)}
                                disabled={nodeAction.isPending}
                              >
                                <Square className="h-3 w-3" aria-hidden="true" /> Stop
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                onClick={() => void handleNodeAction("restart", n.node_id)}
                                disabled={nodeAction.isPending}
                              >
                                <RotateCw className="h-3 w-3" aria-hidden="true" /> Restart
                              </Button>
                              <Button size="sm" variant="outline" onClick={() => setLogNodeId(n.node_id)}>
                                <FileText className="h-3 w-3" aria-hidden="true" /> Logs
                              </Button>
                              <Button
                                size="sm"
                                variant="destructive"
                                onClick={() => void handleNodeAction("delete", n.node_id)}
                                disabled={nodeAction.isPending}
                              >
                                <Trash2 className="h-3 w-3" aria-hidden="true" /> Delete
                              </Button>
                            </div>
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

        <SectionAnchor id="brokers">
          <Card>
            <CardHeader>
              <div>
                <div className="flex items-center gap-2">
                  <KeyRound className="h-4 w-4 text-accent" aria-hidden="true" />
                  <CardTitle>Broker vault</CardTitle>
                </div>
                <CardDescription>
                  Save per-account Binance, Bybit, or Interactive Brokers credentials. Secrets are encrypted at rest and masked on read.
                </CardDescription>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void qc.invalidateQueries({ queryKey: ["brokers"] })}
                disabled={brokersQuery.isFetching}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", brokersQuery.isFetching && "animate-spin")}
                  aria-hidden="true"
                />
                Refresh
              </Button>
            </CardHeader>
            <CardContent className="space-y-6">
              <form
                onSubmit={handleCreateBroker}
                className="space-y-4 rounded-xl border border-white/[0.08] bg-white/[0.03] p-5"
              >
                <div className="grid gap-4 sm:grid-cols-3">
                  <div>
                    <Label htmlFor="broker-label">Profile label</Label>
                    <Input
                      id="broker-label"
                      value={brokerLabel}
                      onChange={(e) => setBrokerLabel(e.target.value)}
                      placeholder={
                        brokerAdapter === "binance"
                          ? "e.g. Binance Testnet"
                          : brokerAdapter === "bybit"
                            ? "e.g. Bybit Testnet"
                            : "e.g. IBKR Paper"
                      }
                      required
                    />
                  </div>
                  <div className="flex flex-col">
                    <Label htmlFor="broker-adapter">Adapter</Label>
                    <Select
                      id="broker-adapter"
                      value={brokerAdapter}
                      onChange={(e) => handleAdapterChange(e.target.value as BrokerAdapter)}
                      className="h-11 w-full min-w-0 px-3"
                    >
                      <option value="binance">Binance</option>
                      <option value="bybit">Bybit</option>
                      <option value="interactive_brokers">Interactive Brokers</option>
                    </Select>
                  </div>
                  <div className="flex flex-col">
                    <Label htmlFor="broker-environment">Environment</Label>
                    <Select
                      id="broker-environment"
                      value={brokerEnvironment}
                      onChange={(e) => handleBrokerEnvironmentChange(e.target.value)}
                      className="h-11 w-full min-w-0 px-3"
                    >
                      {(brokerAdapter === "binance"
                        ? BINANCE_ENVIRONMENTS
                        : brokerAdapter === "bybit"
                          ? BYBIT_ENVIRONMENTS
                          : IBKR_ENVIRONMENTS
                      ).map((env) => (
                        <option key={env} value={env}>
                          {env}
                        </option>
                      ))}
                    </Select>
                  </div>
                </div>

                {brokerAdapter === "binance" || brokerAdapter === "bybit" ? (
                  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                    <div>
                      <Label htmlFor="bybit-api-key">API key</Label>
                      <Input
                        id="bybit-api-key"
                        type="password"
                        autoComplete="off"
                        value={bybitApiKey}
                        onChange={(e) => setBybitApiKey(e.target.value)}
                        placeholder={`${adapterLabel(brokerAdapter)} API key`}
                        required
                      />
                    </div>
                    <div>
                      <Label htmlFor="bybit-api-secret">API secret</Label>
                      <Input
                        id="bybit-api-secret"
                        type="password"
                        autoComplete="off"
                        value={bybitApiSecret}
                        onChange={(e) => setBybitApiSecret(e.target.value)}
                        placeholder={`${adapterLabel(brokerAdapter)} API secret`}
                        required
                      />
                    </div>
                    {brokerAdapter === "binance" ? (
                      <div className="flex flex-col">
                        <Label htmlFor="binance-account-type">Account type (optional)</Label>
                        <Select
                          id="binance-account-type"
                          value={binanceAccountType}
                          onChange={(e) => setBinanceAccountType(e.target.value)}
                          className="h-11 w-full min-w-0 px-3"
                        >
                          <option value="">Default (USDT Futures)</option>
                          <option value="usdt_futures">USDT Futures</option>
                          <option value="spot">Spot</option>
                          <option value="coin_futures">COIN Futures</option>
                          <option value="margin">Margin</option>
                          <option value="isolated_margin">Isolated Margin</option>
                        </Select>
                      </div>
                    ) : (
                      <div className="flex flex-col">
                        <Label htmlFor="bybit-product-type">Product type (optional)</Label>
                        <Select
                          id="bybit-product-type"
                          value={bybitProductType}
                          onChange={(e) => setBybitProductType(e.target.value)}
                          className="h-11 w-full min-w-0 px-3"
                        >
                          <option value="">Default (LINEAR)</option>
                          <option value="LINEAR">LINEAR</option>
                          <option value="SPOT">SPOT</option>
                          <option value="INVERSE">INVERSE</option>
                          <option value="OPTION">OPTION</option>
                        </Select>
                      </div>
                    )}
                    <div>
                      <Label htmlFor="bybit-instrument-ids">Instrument IDs (optional)</Label>
                      <Input
                        id="bybit-instrument-ids"
                        value={bybitInstrumentIds}
                        onChange={(e) => setBybitInstrumentIds(e.target.value)}
                        placeholder={
                          brokerAdapter === "binance"
                            ? binanceAccountType === "spot"
                              ? "BTCUSDT.BINANCE"
                              : "BTCUSDT-PERP.BINANCE"
                            : "BTCUSDT-LINEAR.BYBIT"
                        }
                      />
                    </div>
                  </div>
                ) : (
                  <div className="space-y-4">
                    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                      <div>
                        <Label htmlFor="ib-account-id">Account ID</Label>
                        <Input
                          id="ib-account-id"
                          autoComplete="off"
                          value={ibAccountId}
                          onChange={(e) => setIbAccountId(e.target.value)}
                          placeholder="DU1234567"
                          required
                        />
                      </div>
                      <div>
                        <Label htmlFor="ib-host">IBG host</Label>
                        <Input
                          id="ib-host"
                          value={ibHost}
                          onChange={(e) => setIbHost(e.target.value)}
                          placeholder="127.0.0.1"
                          required
                        />
                      </div>
                      <div>
                        <Label htmlFor="ib-port">IBG port</Label>
                        <Input
                          id="ib-port"
                          type="number"
                          min={1}
                          max={65535}
                          value={ibPort}
                          onChange={(e) => setIbPort(e.target.value)}
                          placeholder="4002"
                          required
                        />
                      </div>
                      <div>
                        <Label htmlFor="ib-client-id">IBG client ID</Label>
                        <Input
                          id="ib-client-id"
                          type="number"
                          min={0}
                          value={ibClientId}
                          onChange={(e) => setIbClientId(e.target.value)}
                          placeholder="1"
                          required
                        />
                      </div>
                    </div>

                    <div className="grid items-end gap-4 sm:grid-cols-2 lg:grid-cols-5">
                      <div>
                        <Label htmlFor="ib-symbol">Contract symbol (optional)</Label>
                        <Input
                          id="ib-symbol"
                          value={ibSymbol}
                          onChange={(e) => setIbSymbol(e.target.value)}
                          placeholder="AAPL"
                        />
                      </div>
                      <div className="flex flex-col">
                        <Label htmlFor="ib-sec-type">SecType</Label>
                        <Select
                          id="ib-sec-type"
                          value={ibSecType}
                          onChange={(e) => setIbSecType(e.target.value)}
                          className="h-11 w-full min-w-0 px-3"
                        >
                          <option value="STK">STK</option>
                          <option value="FUT">FUT</option>
                          <option value="CASH">CASH</option>
                          <option value="OPT">OPT</option>
                          <option value="IND">IND</option>
                        </Select>
                      </div>
                      <div>
                        <Label htmlFor="ib-exchange">Exchange</Label>
                        <Input
                          id="ib-exchange"
                          value={ibExchange}
                          onChange={(e) => setIbExchange(e.target.value)}
                          placeholder="SMART"
                        />
                      </div>
                      <div>
                        <Label htmlFor="ib-currency">Currency</Label>
                        <Input
                          id="ib-currency"
                          value={ibCurrency}
                          onChange={(e) => setIbCurrency(e.target.value)}
                          placeholder="USD"
                        />
                      </div>
                      <label className="flex h-11 cursor-pointer items-center gap-2 rounded-lg border border-white/10 bg-white/[0.04] px-3 text-xs text-muted-foreground">
                        <input
                          type="checkbox"
                          checked={ibUseRth}
                          onChange={(e) => setIbUseRth(e.target.checked)}
                          className="h-4 w-4 accent-emerald-500"
                        />
                        Regular trading hours
                      </label>
                    </div>
                  </div>
                )}

                <div className="flex justify-end">
                  <Button type="submit" size="sm" disabled={createBrokerProfile.isPending}>
                    {createBrokerProfile.isPending ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    Save broker profile
                  </Button>
                </div>
              </form>

              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Label</TableHead>
                    <TableHead>Adapter</TableHead>
                    <TableHead>Environment</TableHead>
                    <TableHead>Masked credentials</TableHead>
                    <TableHead>Metadata</TableHead>
                    <TableHead className="text-right">Actions</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {brokersQuery.isLoading ? (
                    <LoadingRows cols={6} />
                  ) : brokerProfiles.length === 0 ? (
                    <TableEmpty colSpan={6}>
                      No saved broker profiles yet. Add one above or deploy using server .env defaults.
                    </TableEmpty>
                  ) : (
                    brokerProfiles.map((profile) => {
                      const maskedEntries = Object.entries(profile.masked_credentials ?? {});
                      const metaSummary = formatBrokerMetadataSummary(profile.metadata);
                      const isDeletingThis =
                        deleteBrokerProfile.isPending &&
                        deleteBrokerProfile.variables === profile.id;
                      return (
                        <TableRow key={profile.id}>
                          <TableCell>
                            <div className="font-medium text-foreground">{profile.label}</div>
                            <div className="text-[11px] text-muted-foreground">
                              Added {formatShortDate(profile.created_at)}
                            </div>
                          </TableCell>
                          <TableCell>{adapterLabel(profile.adapter)}</TableCell>
                          <TableCell>
                            <EnvironmentBadge environment={profile.environment} />
                          </TableCell>
                          <TableCell>
                            {maskedEntries.length === 0 ? (
                              <span className="text-muted-foreground">—</span>
                            ) : (
                              <div className="flex flex-wrap gap-1.5">
                                {maskedEntries.map(([k, v]) => (
                                  <code
                                    key={k}
                                    className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-foreground/90"
                                  >
                                    {k}: {String(v)}
                                  </code>
                                ))}
                              </div>
                            )}
                          </TableCell>
                          <TableCell>
                            {metaSummary.length === 0 ? (
                              <span className="text-muted-foreground">—</span>
                            ) : (
                              <div className="space-y-0.5 text-xs text-muted-foreground">
                                {metaSummary.map((line) => (
                                  <div key={line}>{line}</div>
                                ))}
                              </div>
                            )}
                          </TableCell>
                          <TableCell className="text-right">
                            <Button
                              size="sm"
                              variant="destructive"
                              disabled={deleteBrokerProfile.isPending}
                              onClick={() => deleteBrokerProfile.mutate(profile.id)}
                            >
                              {isDeletingThis ? (
                                <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                              ) : (
                                <Trash2 className="h-3 w-3" aria-hidden="true" />
                              )}
                              Delete
                            </Button>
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

        <SectionAnchor id="backtests">
          <Card>
            <CardHeader>
              <div>
                <div className="flex items-center gap-2">
                  <FlaskConical className="h-4 w-4 text-accent" aria-hidden="true" />
                  <CardTitle>Backtests</CardTitle>
                </div>
                <CardDescription>
                  Queue historical strategy runs. Execution and performance results require a backtest worker.
                </CardDescription>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void qc.invalidateQueries({ queryKey: ["backtests"] })}
                disabled={backtestsQuery.isFetching}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", backtestsQuery.isFetching && "animate-spin")}
                  aria-hidden="true"
                />
                Refresh
              </Button>
            </CardHeader>
            <CardContent className="space-y-6">
              <form
                onSubmit={handleRunBacktestForm}
                className="grid items-end gap-4 rounded-xl border border-white/[0.08] bg-white/[0.03] p-5 sm:grid-cols-2 lg:grid-cols-6"
              >
                <div className="flex flex-col">
                  <Label htmlFor="bt-strategy">Strategy</Label>
                  <Select
                    id="bt-strategy"
                    value={effectiveBtStrategyId}
                    onChange={(e) => setBtStrategyId(e.target.value)}
                    disabled={strategies.length === 0}
                    className="h-11 w-full min-w-0 px-3"
                  >
                    {strategies.length === 0 ? (
                      <option value="">No strategies</option>
                    ) : (
                      strategies.map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))
                    )}
                  </Select>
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
                  <Select
                    id="bt-timeframe"
                    value={btTimeframe}
                    onChange={(e) => setBtTimeframe(e.target.value)}
                    className="h-11 w-full min-w-0 px-3"
                  >
                    {TIMEFRAME_OPTIONS.map((tf) => (
                      <option key={tf} value={tf}>
                        {tf}
                      </option>
                    ))}
                  </Select>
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
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <Play className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    Run
                  </Button>
                </div>
              </form>

              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Strategy</TableHead>
                    <TableHead>Market</TableHead>
                    <TableHead>Date range</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Results</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {backtestsQuery.isLoading ? (
                    <LoadingRows cols={5} />
                  ) : backtestJobs.length === 0 ? (
                    <TableEmpty colSpan={5}>
                      No backtest jobs yet. Launch one above or switch header mode to Backtest.
                    </TableEmpty>
                  ) : (
                    backtestJobs.map((job) => {
                      const summaryEntries = job.result_summary
                        ? Object.entries(job.result_summary)
                        : [];
                      return (
                        <TableRow key={job.id}>
                          <TableCell>
                            <div className="font-medium text-foreground">
                              {job.strategy_name || job.strategy_slug || "—"}
                            </div>
                            {job.strategy_slug ? (
                              <code className="data-cell text-xs text-muted-foreground">
                                {job.strategy_slug}
                              </code>
                            ) : null}
                          </TableCell>
                          <TableCell>
                            <div className="flex items-center gap-2">
                              <code className="data-cell">{job.symbol || "—"}</code>
                              <Badge variant="secondary">{job.timeframe || "—"}</Badge>
                            </div>
                          </TableCell>
                          <TableCell>
                            <div className="tabular-nums text-foreground">
                              {formatShortDate(job.start_date)} → {formatShortDate(job.end_date)}
                            </div>
                            <div className="text-[11px] text-muted-foreground tabular-nums">
                              Initial: ${job.initial_balance}
                            </div>
                          </TableCell>
                          <TableCell>
                            <BacktestStatusBadge status={job.status} />
                          </TableCell>
                          <TableCell>
                            {job.error_message ? (
                              <p
                                className="max-w-md truncate text-xs text-destructive"
                                title={job.error_message}
                              >
                                {job.error_message}
                              </p>
                            ) : summaryEntries.length > 0 ? (
                              <div className="flex flex-wrap gap-1.5">
                                {summaryEntries.map(([key, val]) => (
                                  <span
                                    key={key}
                                    className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums"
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
                                Queued — backtest execution is not yet available
                              </span>
                            ) : (
                              <span className="text-muted-foreground">—</span>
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

        <SectionAnchor id="trades">
          <Card>
            <CardHeader>
              <div>
                <CardTitle>Live trades</CardTitle>
                <CardDescription>Positions, orders, and fills aggregated from node snapshots</CardDescription>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => void qc.invalidateQueries({ queryKey: ["trades"] })}
                disabled={tradesQuery.isFetching}
              >
                <RefreshCw
                  className={cn("h-3.5 w-3.5", tradesQuery.isFetching && "animate-spin")}
                  aria-hidden="true"
                />
                Refresh
              </Button>
            </CardHeader>
            <CardContent>
              <Tabs defaultValue="positions">
                <TabsList>
                  <TabsTrigger value="positions">Positions ({totalPositions})</TabsTrigger>
                  <TabsTrigger value="orders">Orders ({totalOrders})</TabsTrigger>
                  <TabsTrigger value="fills">Fills ({totalFills})</TabsTrigger>
                </TabsList>

                <TabsContent value="positions">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Node</TableHead>
                        <TableHead>Strategy</TableHead>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Avg open</TableHead>
                        <TableHead>Unreal. PnL</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tradesQuery.isLoading ? (
                        <LoadingRows cols={7} />
                      ) : positions.length === 0 ? (
                        <TableEmpty colSpan={7}>No open positions</TableEmpty>
                      ) : (
                        positions.map((p, i) => (
                          <TableRow key={`${p.node_id}-${p.instrument_id}-${i}`}>
                            <TableCell>
                              <code className="data-cell">{p.node_id}</code>
                            </TableCell>
                            <TableCell>{p.strategy_name || p.strategy_slug}</TableCell>
                            <TableCell>
                              <code className="data-cell">{p.instrument_id}</code>
                            </TableCell>
                            <TableCell>
                              <SideCell side={p.side} />
                            </TableCell>
                            <TableCell className="tabular-nums">{p.quantity ?? "—"}</TableCell>
                            <TableCell className="tabular-nums">{p.avg_px_open ?? "—"}</TableCell>
                            <TableCell className="tabular-nums">{p.unrealized_pnl ?? "—"}</TableCell>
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
                        <TableHead>Node</TableHead>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Type</TableHead>
                        <TableHead>Status</TableHead>
                        <TableHead>Qty</TableHead>
                        <TableHead>Price</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tradesQuery.isLoading ? (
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
                            <TableCell>{o.status ?? o.order_bucket ?? "—"}</TableCell>
                            <TableCell className="tabular-nums">{o.quantity ?? o.leaves_qty ?? "—"}</TableCell>
                            <TableCell className="tabular-nums">{o.price ?? o.avg_px ?? "—"}</TableCell>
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
                        <TableHead>Node</TableHead>
                        <TableHead>Instrument</TableHead>
                        <TableHead>Side</TableHead>
                        <TableHead>Filled</TableHead>
                        <TableHead>Avg px</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {tradesQuery.isLoading ? (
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
                            <TableCell className="tabular-nums">{f.filled_qty ?? "—"}</TableCell>
                            <TableCell className="tabular-nums">{f.avg_px ?? "—"}</TableCell>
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
                      onClick={() => setTradesOffset((o) => Math.max(0, o - TRADES_PAGE_SIZE))}
                      disabled={tradesOffset === 0}
                    >
                      <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                      Prev
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setTradesOffset((o) => o + TRADES_PAGE_SIZE)}
                      disabled={!hasMoreTrades || tradesQuery.isLoading}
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
      </div>

      <LogDialog nodeId={logNodeId} open={!!logNodeId} onOpenChange={(o) => !o && setLogNodeId(null)} />
    </AppShell>
  );
}
