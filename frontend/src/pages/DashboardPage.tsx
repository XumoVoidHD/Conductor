import { deleteWorker } from "@/lib/node-actions";
import {
  configError,
  effectiveConfig,
  configInstruments,
} from "@/lib/strategy-config";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DeploymentConfig } from "@/components/DeploymentConfig";
import { WorkerActionsMenu } from "@/components/WorkerActionsMenu";
import { fetchAllStrategies, fetchAllBrokers } from "@/lib/settings-data";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import {
  BarChart3,
  ChevronLeft,
  ChevronRight,
  FileText,
  FlaskConical,
  Loader2,
  Pause,
  Play,
  RefreshCw,
} from "lucide-react";
import { toast } from "sonner";
import {
  AppShell,
  getDashboardSection,
  type DashboardSection,
} from "@/components/layout/app-shell";
import { SectionAnchor } from "@/components/layout/metrics";
import { LogDialog } from "@/components/LogDialog";
import { NodeResultsDialog } from "@/components/NodeResultsDialog";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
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
  type BrokerProfile,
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
  return (
    <Badge variant={tone === "stopped" ? "stopped" : tone}>
      {status || "—"}
    </Badge>
  );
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

function BacktestStatusBadge({ status }: { status?: string }) {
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

function LoadingRows({ cols }: { cols: number }) {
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

type NodeAction = "run" | "stop" | "restart" | "halt" | "delete";

const TRADES_PAGE_SIZE = 50;
const BACKTESTS_PAGE_SIZE = 50;
const LIST_PAGE_SIZE = 200;
const MAX_LIST_PAGES = 50;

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
    return Number.isInteger(value)
      ? String(value)
      : value.toFixed(4).replace(/\.?0+$/, "");
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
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

async function fetchAllBacktests(): Promise<{
  jobs: BacktestJob[];
  total: number;
}> {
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
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.getRandomValues === "function"
  ) {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
  }
  return `${Date.now().toString(16)}${Math.random().toString(16).slice(2)}${Math.random().toString(16).slice(2)}`;
}

export function DashboardPage({ section }: { section?: DashboardSection }) {
  const { user, logout } = useAuth();
  const { mode: storedMode } = useTradingMode();
  const mode = storedMode === "live" ? "live" : "paper";
  const { pathname } = useLocation();
  const activeSection: DashboardSection =
    section ?? getDashboardSection(pathname) ?? "strategies";
  const qc = useQueryClient();
  const [filterNode, setFilterNode] = useState("");
  const [activeDeployment, setActiveDeployment] = useState<string | null>(null);
  useEffect(() => setActiveDeployment(null), [activeSection]);
  const [tradesOffset, setTradesOffset] = useState(0);
  const [logNodeId, setLogNodeId] = useState<string | null>(null);
  const [resultsNodeId, setResultsNodeId] = useState<string | null>(null);
  const [selectedProfileByStrategy, setSelectedProfileByStrategy] = useState<
    Record<string, string>
  >({});
  const [deploymentConfigs, setDeploymentConfigs] = useState<
    Record<string, Record<string, unknown>>
  >({});
  const pendingDeployKeysRef = useRef<Record<string, string>>({});

  // Backtest launcher state
  const [btStrategyId, setBtStrategyId] = useState("");
  const [btSymbol, setBtSymbol] = useState("BTCUSDT");
  const [btTimeframe, setBtTimeframe] = useState("1h");
  const [btStartDate, setBtStartDate] = useState(
    () => defaultBacktestDates().start,
  );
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

  const statusQuery = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () =>
      api<{ redis_ok: boolean; user_id: string }>("/api/v1/status"),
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
    enabled: activeDeployment !== null,
    refetchInterval: 30_000,
  });

  const backtestsQuery = useQuery({
    queryKey: ["backtests", user?.id],
    queryFn: fetchAllBacktests,
    refetchInterval: (query) => {
      const jobs = query.state.data?.jobs ?? [];
      const hasActive = jobs.some((j) =>
        ["queued", "pending", "running", "starting"].includes(
          (j.status || "").toLowerCase(),
        ),
      );
      return hasActive ? 3_000 : 15_000;
    },
  });

  const tradesQuery = useQuery({
    queryKey: ["trades", user?.id, tradesOffset, filterNode],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(TRADES_PAGE_SIZE),
        offset: String(tradesOffset),
      });
      if (filterNode) params.set("node_id", filterNode);
      return api<TradesResponse>(`/api/v1/trades?${params.toString()}`);
    },
    refetchInterval: 15_000,
  });

  const nodeAction = useMutation({
    mutationFn: ({
      action,
      node_id,
    }: {
      action: NodeAction;
      node_id: string;
    }) => {
      const encodedId = encodeURIComponent(node_id);
      if (action === "delete") {
        return deleteWorker(node_id);
      }
      return api(`/api/v1/nodes/${encodedId}/${action}`, {
        method: "POST",
      });
    },
    onSuccess: (_, { action }) => {
      toast.success(action.charAt(0).toUpperCase() + action.slice(1));
    },
    onSettled: () => {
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
      config,
    }: {
      strategy_id: string;
      mode: Exclude<TradingMode, "backtest">;
      broker_profile_id: string | null;
      intentKey: string;
      idempotencyKey: string;
      config: Record<string, unknown>;
    }) =>
      api<{ node_id?: string }>("/api/v1/nodes", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          strategy_id,
          mode: deployMode,
          broker_profile_id,
          config,
        }),
      }),
    onSuccess: (data, { intentKey }) => {
      setActiveDeployment(null);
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
  const quotaMax =
    nodesQuery.data?.max_trading_nodes ?? user?.trading_nodes ?? 2;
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

  const match = (row: { node_id: string }) => {
    if (filterNode && row.node_id !== filterNode) return false;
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
      if (
        err instanceof ApiError &&
        (err.code === "node_gone" || err.status === 410)
      ) {
        toast.error(err.message);
        void qc.invalidateQueries({ queryKey: ["nodes"] });
      }
    }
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
    const problem = configError(
      selectedStrategy,
      deploymentConfigs[strategyId] ?? {},
    );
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
      config: effectiveConfig(
        selectedStrategy,
        deploymentConfigs[strategyId] ?? {},
      ),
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
    <AppShell
      username={user?.username}
      redisOk={statusQuery.data?.redis_ok}
      onLogout={logout}
    >
      <div className="mb-4 flex items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          {" "}
          <p className="text-sm text-muted-foreground">
            {activeSection === "strategies" || activeSection === "nodes"
              ? `${quotaUsed} / ${quotaMax} worker slots used`
              : ""}
            {atLimit &&
            (activeSection === "strategies" || activeSection === "nodes")
              ? " · Delete a worker to free a slot"
              : ""}
          </p>
          {(activeSection === "nodes" || activeSection === "trades") && (
            <Select
              value={filterNode}
              onChange={(e) => handleFilterNodeChange(e.target.value)}
              aria-label="Filter by worker"
            >
              <option value="">All workers</option>
              {nodes.map((n) => (
                <option key={n.node_id} value={n.node_id}>
                  {n.node_id}
                </option>
              ))}
            </Select>
          )}
        </div>
        <Button
          size="sm"
          variant="ghost"
          aria-label="Refresh workspace"
          onClick={() => {
            for (const key of ["strategies", "nodes", "backtests", "trades"])
              void qc.invalidateQueries({ queryKey: [key] });
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      </div>

      <div className="space-y-10">
        {activeSection === "strategies" && (
          <SectionAnchor id="strategies">
            <Card>
              <CardHeader>
                <div>
                  <h1 className="font-heading text-xl font-semibold">
                    Deploy a strategy
                  </h1>
                  <CardDescription>
                    Choose a strategy, then review its configuration before
                    deploying.
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent>
                {strategiesQuery.isLoading ? (
                  <div className="flex h-24 items-center justify-center">
                    <Loader2
                      className="h-5 w-5 animate-spin text-muted-foreground"
                      aria-label="Loading strategies"
                    />
                  </div>
                ) : (
                  <div className="grid gap-3 md:grid-cols-2">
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
                      const deploymentConfig = effectiveConfig(
                        s,
                        deploymentConfigs[s.id] ?? {},
                      );
                      const instruments = configInstruments(
                        s,
                        deploymentConfig,
                      );
                      const venue =
                        selectedProfile?.adapter === "binance"
                          ? "BINANCE"
                          : selectedProfile?.adapter === "bybit"
                            ? "BYBIT"
                            : null;
                      const schemaProblem = configError(s, deploymentConfig);
                      const configProblem =
                        schemaProblem ||
                        (venue &&
                        instruments.some(
                          (instrument) => !instrument.endsWith(`.${venue}`),
                        )
                          ? `This connection requires a .${venue} instrument ID and matching bar type.`
                          : null);
                      const isDeployingThis =
                        deploy.isPending &&
                        deploy.variables?.strategy_id === s.id;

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
                            </div>
                            <p className="mt-1.5 line-clamp-2 text-sm text-muted-foreground">
                              {s.description}
                            </p>
                          </div>

                          <>
                            <Button
                              size="sm"
                              className="mt-4 w-full sm:w-auto"
                              disabled={atLimit || deploy.isPending}
                              onClick={() => setActiveDeployment(s.id)}
                              title={
                                atLimit
                                  ? "Delete a node to free a slot"
                                  : undefined
                              }
                            >
                              Configure & deploy
                            </Button>
                            <Dialog
                              open={activeDeployment === s.id}
                              onOpenChange={(open) =>
                                setActiveDeployment(open ? s.id : null)
                              }
                            >
                              <DialogContent className="max-w-xl grid-rows-[auto_minmax(0,1fr)]">
                                <DialogHeader>
                                  <DialogTitle>Deploy {s.name}</DialogTitle>
                                  <DialogDescription>
                                    Choose a saved connection and review this{" "}
                                    {mode} deployment.
                                  </DialogDescription>
                                </DialogHeader>
                                <div className="overflow-y-auto px-6 pb-6">
                                  <div className="mt-4 flex flex-col gap-1.5 border-t border-white/[0.06] pt-3">
                                    <Label
                                      htmlFor={`broker-select-${s.id}`}
                                      className="mb-0"
                                    >
                                      Broker profile
                                    </Label>
                                    <Select
                                      id={`broker-select-${s.id}`}
                                      value={selectedProfileId}
                                      onChange={(e) =>
                                        setSelectedProfileByStrategy(
                                          (prev) => ({
                                            ...prev,
                                            [s.id]: e.target.value,
                                          }),
                                        )
                                      }
                                      className="w-full min-w-0 px-3"
                                      aria-label={`Broker profile for ${s.name}`}
                                    >
                                      <option value="">
                                        Select a saved broker profile
                                      </option>
                                      {brokerProfiles
                                        .filter((p) =>
                                          mode === "live"
                                            ? ["mainnet", "live"].includes(
                                                p.environment,
                                              )
                                            : [
                                                "testnet",
                                                "paper",
                                                "demo",
                                              ].includes(p.environment),
                                        )
                                        .map((p) => (
                                          <option key={p.id} value={p.id}>
                                            {p.label} ·{" "}
                                            {adapterLabel(p.adapter)} (
                                            {p.environment})
                                          </option>
                                        ))}
                                    </Select>
                                    {brokersQuery.isLoading ? (
                                      <p className="text-sm text-muted-foreground">
                                        Loading saved connections…
                                      </p>
                                    ) : brokersQuery.isError ? (
                                      <p
                                        role="alert"
                                        className="text-sm text-destructive"
                                      >
                                        {brokersQuery.error.message}
                                      </p>
                                    ) : isPaperLiveMismatch ? (
                                      <p className="text-[11px] text-amber-300">
                                        Mainnet/live profile selected while
                                        header is in Paper mode.
                                      </p>
                                    ) : isLiveSandboxHint ? (
                                      <p className="text-[11px] text-muted-foreground">
                                        Sandbox profile is incompatible with
                                        Live mode. Choose a live profile.
                                      </p>
                                    ) : brokerProfiles.length === 0 ? (
                                      <p className="text-[11px] text-muted-foreground">
                                        Add saved credentials in{" "}
                                        <Link
                                          to="/settings/brokers"
                                          className="text-accent underline-offset-2 hover:underline"
                                        >
                                          Broker vault
                                        </Link>
                                        .
                                      </p>
                                    ) : null}
                                  </div>

                                  {configProblem && !schemaProblem && (
                                    <p
                                      role="alert"
                                      className="mt-3 text-xs text-amber-300"
                                    >
                                      {configProblem}
                                    </p>
                                  )}
                                  <DeploymentConfig
                                    strategy={s}
                                    value={
                                      deploymentConfigs[s.id] ??
                                      s.default_config ??
                                      {}
                                    }
                                    onChange={(config) =>
                                      setDeploymentConfigs((prev) => ({
                                        ...prev,
                                        [s.id]: config,
                                      }))
                                    }
                                  />
                                  <Button
                                    size="sm"
                                    className="mt-4 w-full sm:w-auto"
                                    disabled={
                                      atLimit ||
                                      deploy.isPending ||
                                      !selectedProfileId ||
                                      !!isPaperLiveMismatch ||
                                      !!isLiveSandboxHint ||
                                      !!configProblem
                                    }
                                    onClick={(event) => {
                                      const controls = event.currentTarget
                                        .closest("[role=dialog]")
                                        ?.querySelectorAll<
                                          | HTMLInputElement
                                          | HTMLTextAreaElement
                                          | HTMLSelectElement
                                        >("input, textarea, select");
                                      const invalid = controls && Array.from(controls).find(
                                        (control) => !control.checkValidity(),
                                      );
                                      if (invalid) {
                                        const details = invalid.closest("details");
                                        if (details) details.open = true;
                                        invalid.reportValidity();
                                        toast.error("Fix invalid configuration values before deploying.");
                                        return;
                                      }
                                      const profileId =
                                        selectedProfileId || null;
                                      const config = effectiveConfig(
                                        s,
                                        deploymentConfigs[s.id] ?? {},
                                      );
                                      const intentKey =
                                        deployIntentKey(s.id, mode, profileId) +
                                        JSON.stringify(config);
                                      deploy.mutate({
                                        strategy_id: s.id,
                                        mode,
                                        broker_profile_id: profileId,
                                        config,
                                        intentKey,
                                        idempotencyKey:
                                          getOrCreateDeployKey(intentKey),
                                      });
                                    }}
                                    title={
                                      atLimit
                                        ? "Delete a node to free a slot"
                                        : undefined
                                    }
                                  >
                                    {isDeployingThis ? (
                                      <Loader2
                                        className="h-3.5 w-3.5 animate-spin"
                                        aria-hidden="true"
                                      />
                                    ) : null}
                                    {mode === "live"
                                      ? "Deploy live worker"
                                      : "Deploy paper worker"}
                                  </Button>
                                </div>
                              </DialogContent>
                            </Dialog>
                          </>
                        </article>
                      );
                    })}
                    {!strategies.length && (
                      <p className="text-sm text-muted-foreground md:col-span-2">
                        No strategies in catalog
                      </p>
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </SectionAnchor>
        )}

        {activeSection === "nodes" && (
          <SectionAnchor id="nodes">
            <Card>
              <CardHeader>
                <div>
                  <h1 className="font-heading text-xl font-semibold">
                    Workers
                  </h1>
                  <CardDescription>
                    Manage running and stopped strategies.
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="pt-0">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Worker</TableHead>
                      <TableHead>Strategy</TableHead>
                      <TableHead>Mode</TableHead>
                      <TableHead>Status</TableHead>
                      <TableHead className="text-right">Actions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {nodesQuery.isLoading ? (
                      <LoadingRows cols={5} />
                    ) : filteredNodes.length === 0 ? (
                      <TableEmpty colSpan={5}>
                        No nodes
                        {filterNode ? " match filters" : ""}
                      </TableEmpty>
                    ) : (
                      filteredNodes.map((n) => {
                        return (
                          <TableRow key={n.node_id}>
                            <TableCell>
                              <code className="rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-accent">
                                {n.node_id}
                              </code>
                            </TableCell>
                            <TableCell>
                              {n.strategy_name || n.strategy_slug}
                            </TableCell>
                            <TableCell>
                              <TradingModeBadge mode={n.trading_mode} />
                            </TableCell>
                            <TableCell>
                              <StatusBadge
                                status={
                                  n.status || (n.alive ? "Ready" : "Stopped")
                                }
                              />
                            </TableCell>
                            <TableCell>
                              <div className="flex flex-wrap justify-end gap-1">
                                {String(n.status).toLowerCase() !==
                                  "running" && (
                                  <Button
                                    size="sm"
                                    variant="secondary"
                                    onClick={() =>
                                      void handleNodeAction("run", n.node_id)
                                    }
                                    disabled={nodeAction.isPending}
                                  >
                                    <Play className="h-3 w-3" />
                                    Run
                                  </Button>
                                )}
                                {String(n.status).toLowerCase() ===
                                  "running" && (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() =>
                                      void handleNodeAction("halt", n.node_id)
                                    }
                                    disabled={nodeAction.isPending}
                                  >
                                    <Pause className="h-3 w-3" />
                                    Halt
                                  </Button>
                                )}
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setResultsNodeId(n.node_id)}
                                >
                                  <BarChart3 className="h-3 w-3" />
                                  Results
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => setLogNodeId(n.node_id)}
                                >
                                  <FileText className="h-3 w-3" />
                                  Logs
                                </Button>
                                <WorkerActionsMenu
                                  disabled={nodeAction.isPending}
                                  onAction={(action) =>
                                    void handleNodeAction(action, n.node_id)
                                  }
                                />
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
        )}

        {activeSection === "backtests" && (
          <SectionAnchor id="backtests">
            <Card>
              <CardHeader>
                <div>
                  <div className="flex items-center gap-2">
                    <FlaskConical
                      className="h-4 w-4 text-accent"
                      aria-hidden="true"
                    />
                    <h1 className="font-heading text-xl font-semibold">
                      Backtests
                    </h1>
                  </div>
                  <CardDescription>
                    Queue historical strategy runs. Execution and performance
                    results use the historical data saved in your catalog.
                  </CardDescription>
                </div>
              </CardHeader>
              <CardContent className="space-y-6">
                <form
                  noValidate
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
                  <div className="sm:col-span-2 lg:col-span-6">
                    {strategies.find(
                      (strategy) => strategy.id === effectiveBtStrategyId,
                    ) && (
                      <DeploymentConfig
                        key={effectiveBtStrategyId}
                        strategy={strategies.find(
                          (strategy) => strategy.id === effectiveBtStrategyId,
                        )!}
                        value={
                          deploymentConfigs[effectiveBtStrategyId] ??
                          strategies.find(
                            (strategy) => strategy.id === effectiveBtStrategyId,
                          )?.default_config ??
                          {}
                        }
                        onChange={(config) =>
                          setDeploymentConfigs((prev) => ({
                            ...prev,
                            [effectiveBtStrategyId]: config,
                          }))
                        }
                      />
                    )}
                  </div>
                </form>

                <Table>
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
                    {backtestsQuery.isLoading ? (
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
                                  className="max-w-md whitespace-normal text-xs text-destructive"
                                  title={job.error_message}
                                >
                                  {job.error_message}
                                </p>
                              ) : hasStandardSummary ? (
                                <div className="flex flex-wrap gap-1.5">
                                  {(balanceChange != null ||
                                    returnPct != null) && (
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
                                      <span className="text-muted-foreground">
                                        PnL:
                                      </span>
                                      <span
                                        className={cn(
                                          "font-medium",
                                          (balanceChange ?? returnPct ?? 0) > 0
                                            ? "text-success"
                                            : (balanceChange ??
                                                  returnPct ??
                                                  0) < 0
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
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
                                      <span className="text-muted-foreground">
                                        Ending:
                                      </span>
                                      <span className="font-medium text-foreground">
                                        {endingVal.toFixed(2)} {currency}
                                      </span>
                                    </span>
                                  )}
                                  {tradesCount != null && (
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
                                      <span className="text-muted-foreground">
                                        Trades:
                                      </span>
                                      <span className="font-medium text-foreground">
                                        {tradesCount}
                                      </span>
                                    </span>
                                  )}
                                  {sharpe != null && (
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
                                      <span className="text-muted-foreground">
                                        Sharpe:
                                      </span>
                                      <span className="font-medium text-foreground">
                                        {sharpe.toFixed(2)}
                                      </span>
                                    </span>
                                  )}
                                  {maxDd != null && (
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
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
                                    <span className="inline-flex items-center gap-1 rounded-md border border-white/10 bg-white/[0.04] px-2 py-0.5 text-xs tabular-nums">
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
        )}

        {activeSection === "trades" && (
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
                    <TabsTrigger value="orders">
                      Orders ({totalOrders})
                    </TabsTrigger>
                    <TabsTrigger value="fills">
                      Fills ({totalFills})
                    </TabsTrigger>
                  </TabsList>

                  <TabsContent value="positions">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Worker</TableHead>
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
                            <TableRow
                              key={`${p.node_id}-${p.instrument_id}-${i}`}
                            >
                              <TableCell>
                                <code className="data-cell">{p.node_id}</code>
                              </TableCell>
                              <TableCell>
                                {p.strategy_name || p.strategy_slug}
                              </TableCell>
                              <TableCell>
                                <code className="data-cell">
                                  {p.instrument_id}
                                </code>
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
                          <TableHead>Worker</TableHead>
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
                            <TableRow
                              key={`${o.node_id}-${o.instrument_id}-${i}`}
                            >
                              <TableCell>
                                <code className="data-cell">{o.node_id}</code>
                              </TableCell>
                              <TableCell>
                                <code className="data-cell">
                                  {o.instrument_id}
                                </code>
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
                          <TableHead>Worker</TableHead>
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
                            <TableRow
                              key={`${f.node_id}-${f.instrument_id}-${i}`}
                            >
                              <TableCell>
                                <code className="data-cell">{f.node_id}</code>
                              </TableCell>
                              <TableCell>
                                <code className="data-cell">
                                  {f.instrument_id}
                                </code>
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
                          setTradesOffset((o) =>
                            Math.max(0, o - TRADES_PAGE_SIZE),
                          )
                        }
                        disabled={tradesOffset === 0}
                      >
                        <ChevronLeft
                          className="h-3.5 w-3.5"
                          aria-hidden="true"
                        />
                        Prev
                      </Button>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() =>
                          setTradesOffset((o) => o + TRADES_PAGE_SIZE)
                        }
                        disabled={!hasMoreTrades || tradesQuery.isLoading}
                      >
                        Next
                        <ChevronRight
                          className="h-3.5 w-3.5"
                          aria-hidden="true"
                        />
                      </Button>
                    </div>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </SectionAnchor>
        )}
      </div>

      <LogDialog
        nodeId={logNodeId}
        open={!!logNodeId}
        onOpenChange={(o) => !o && setLogNodeId(null)}
      />
      <NodeResultsDialog
        nodeId={resultsNodeId}
        open={!!resultsNodeId}
        onOpenChange={(o) => !o && setResultsNodeId(null)}
      />
    </AppShell>
  );
}
