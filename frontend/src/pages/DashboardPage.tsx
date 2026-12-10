import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { AlertCircle, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { KillSwitchDialog } from "@/components/KillSwitchDialog";
import { LogDialog } from "@/components/LogDialog";
import { NodeResultsDialog } from "@/components/NodeResultsDialog";
import { ResizeNodeDialog } from "@/components/ResizeNodeDialog";
import { BacktestsSection } from "@/components/dashboard/BacktestsSection";
import { DeployWorkerDialog } from "@/components/dashboard/DeployWorkerDialog";
import { NodesSection } from "@/components/dashboard/NodesSection";
import { OverviewSection } from "@/components/dashboard/OverviewSection";
import { TradesSection } from "@/components/dashboard/TradesSection";
import {
  fetchAllBacktests,
  fetchAllNodes,
  TRADES_PAGE_SIZE,
  type NodeAction,
} from "@/components/dashboard/shared";
import {
  AppShell,
  getDashboardSection,
  type DashboardSection,
} from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { SelectMenu } from "@/components/ui/select-menu";
import {
  api,
  ApiError,
  type AccountOverviewResponse,
  type NodeMetricsMapResponse,
  type OverviewMode,
  type OverviewRange,
  type TradesResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { deleteWorker } from "@/lib/node-actions";
import { fetchAllStrategies } from "@/lib/settings-data";
import { useTradingMode } from "@/lib/trading-mode-context";

export function DashboardPage({ section }: { section?: DashboardSection }) {
  const { user, logout } = useAuth();
  const { mode: storedMode, setMode } = useTradingMode();
  const mode = storedMode === "live" ? "live" : "paper";
  const { pathname } = useLocation();
  const activeSection: DashboardSection =
    section ?? getDashboardSection(pathname) ?? "nodes";
  const qc = useQueryClient();
  const [filterNode, setFilterNode] = useState("");
  const [filterExchange, setFilterExchange] = useState("");
  const [filterInstrument, setFilterInstrument] = useState("");
  const [tradesOffset, setTradesOffset] = useState(0);
  const [deployOpen, setDeployOpen] = useState(false);
  const [logNodeId, setLogNodeId] = useState<string | null>(null);
  const [resultsNodeId, setResultsNodeId] = useState<string | null>(null);
  const [resizeNodeId, setResizeNodeId] = useState<string | null>(null);
  const [killSwitchOpen, setKillSwitchOpen] = useState(false);
  const [overviewMode, setOverviewMode] = useState<OverviewMode>("all");
  const [overviewRange, setOverviewRange] = useState<OverviewRange>("24h");
  const [pendingNodeActions, setPendingNodeActions] = useState<
    Record<string, NodeAction>
  >({});
  const [selectedProfileByStrategy, setSelectedProfileByStrategy] = useState<
    Record<string, string>
  >({});
  const [deploymentConfigs, setDeploymentConfigs] = useState<
    Record<string, Record<string, unknown>>
  >({});

  function handleFilterNodeChange(value: string) {
    setFilterNode(value);
    setTradesOffset(0);
  }

  function handleFilterExchangeChange(value: string) {
    setFilterExchange(value);
    setTradesOffset(0);
  }

  function handleFilterInstrumentChange(value: string) {
    setFilterInstrument(value);
    setTradesOffset(0);
  }

  function handleChangeDeploymentConfig(
    strategyId: string,
    config: Record<string, unknown>,
  ) {
    setDeploymentConfigs((prev) => ({ ...prev, [strategyId]: config }));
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

  const nodeMetricsQuery = useQuery({
    queryKey: ["node-metrics", user?.id],
    queryFn: () => api<NodeMetricsMapResponse>("/api/v1/nodes/metrics"),
    enabled: activeSection === "nodes" || activeSection === "overview",
    refetchInterval: 5_000,
  });

  const overviewQuery = useQuery({
    queryKey: ["overview", user?.id, overviewMode, overviewRange],
    queryFn: () =>
      api<AccountOverviewResponse>(
        `/api/v1/overview?mode=${encodeURIComponent(overviewMode)}&range=${encodeURIComponent(overviewRange)}`,
      ),
    enabled: activeSection === "overview",
    refetchInterval: 15_000,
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
    queryKey: ["trades", user?.id, tradesOffset, filterNode, filterExchange],
    queryFn: () => {
      const params = new URLSearchParams({
        limit: String(TRADES_PAGE_SIZE),
        offset: String(tradesOffset),
      });
      if (filterNode) params.set("node_id", filterNode);
      if (filterExchange) params.set("broker", filterExchange);
      return api<TradesResponse>(`/api/v1/trades?${params.toString()}`);
    },
    refetchInterval: 10_000,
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
    onSettled: async () => {
      await qc.invalidateQueries({ queryKey: ["nodes"] });
      void qc.invalidateQueries({ queryKey: ["overview"] });
      void qc.invalidateQueries({ queryKey: ["node-metrics"] });
      void qc.invalidateQueries({ queryKey: ["trades"] });
      void qc.invalidateQueries({ queryKey: ["strategies"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const strategies = strategiesQuery.data?.strategies ?? [];
  const backtestJobs = backtestsQuery.data?.jobs ?? [];
  const nodes = nodesQuery.data?.nodes ?? [];
  const quotaUsed = nodesQuery.data?.node_count ?? nodes.length;
  const quotaMax =
    nodesQuery.data?.max_trading_nodes ?? user?.trading_nodes ?? 2;
  const atLimit = quotaUsed >= quotaMax;
  const filteredNodes = filterNode
    ? nodes.filter((row) => row.node_id === filterNode)
    : nodes;

  async function handleNodeAction(action: NodeAction, nodeId: string) {
    if (pendingNodeActions[nodeId]) return;
    setPendingNodeActions((prev) => ({ ...prev, [nodeId]: action }));
    try {
      await nodeAction.mutateAsync({ action, node_id: nodeId });
    } catch (err) {
      if (
        err instanceof ApiError &&
        (err.code === "node_gone" || err.status === 410)
      ) {
        void qc.invalidateQueries({ queryKey: ["nodes"] });
      }
    } finally {
      setPendingNodeActions((prev) => {
        const next = { ...prev };
        delete next[nodeId];
        return next;
      });
    }
  }

  const visibleQuery =
    activeSection === "overview"
      ? overviewQuery
      : activeSection === "backtests"
        ? backtestsQuery
        : activeSection === "trades"
          ? tradesQuery
          : nodesQuery;

  return (
    <AppShell
      username={user?.username}
      redisOk={statusQuery.data?.redis_ok}
      onLogout={logout}
      actions={
        <Button
          size="sm"
          variant="ghost"
          aria-label="Refresh workspace"
          onClick={() => {
            for (const key of [
              "overview",
              "strategies",
              "nodes",
              "node-metrics",
              "backtests",
              "trades",
            ])
              void qc.invalidateQueries({ queryKey: [key] });
          }}
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh
        </Button>
      }
    >
      {activeSection === "nodes" && (
        <div className="page-toolbar">
          <p className="text-xs text-muted-foreground">
            {quotaUsed} / {quotaMax} deployment slots used
            {atLimit ? " · Delete a deployment to free a slot" : ""}
          </p>
          <div className="w-full sm:w-56">
            <SelectMenu
              value={filterNode}
              onValueChange={handleFilterNodeChange}
              ariaLabel="Filter by deployment"
              options={[
                { value: "", label: "All deployments" },
                ...nodes.map((n) => ({ value: n.node_id, label: n.node_id })),
              ]}
            />
          </div>
        </div>
      )}

      {visibleQuery.isError && (
        <div
          role="alert"
          className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/25 bg-destructive/5 p-4"
        >
          <div className="flex min-w-0 items-start gap-3">
            <AlertCircle
              className="mt-0.5 h-4 w-4 shrink-0 text-destructive"
              aria-hidden="true"
            />
            <div>
              <p className="text-sm font-medium">
                Workspace data could not be refreshed
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {visibleQuery.error.message}
              </p>
            </div>
          </div>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void visibleQuery.refetch()}
          >
            Try again
          </Button>
        </div>
      )}

      <div className="space-y-7">
        {activeSection === "overview" && overviewQuery.isLoading && (
          <div
            role="status"
            aria-label="Loading account overview"
            className="space-y-6"
          >
            <span className="sr-only">Loading account overview…</span>
            <div className="h-16 w-2/3 animate-pulse rounded-lg bg-muted/40" />
            <div className="metric-strip">
              {Array.from({ length: 4 }, (_, i) => (
                <div key={i} className="h-32 animate-pulse">
                  <div className="h-3 w-24 rounded bg-muted" />
                  <div className="mt-5 h-7 w-32 rounded bg-muted" />
                </div>
              ))}
            </div>
            <div className="h-80 animate-pulse rounded-xl border border-border bg-card" />
          </div>
        )}
        {activeSection === "overview" && !overviewQuery.isLoading && (
          <OverviewSection
            overview={overviewQuery.data}
            mode={overviewMode}
            range={overviewRange}
            onChangeMode={setOverviewMode}
            onChangeRange={setOverviewRange}
            atLimit={atLimit}
            onOpenDeploy={() => setDeployOpen(true)}
            onOpenKillSwitch={() => setKillSwitchOpen(true)}
          />
        )}

        {activeSection === "nodes" && (
          <>
            <NodesSection
              nodes={filteredNodes}
              nodeMetrics={nodeMetricsQuery.data?.metrics ?? {}}
              isLoading={nodesQuery.isLoading}
              filterNode={filterNode}
              pendingActions={pendingNodeActions}
              atLimit={atLimit}
              onOpenDeploy={() => setDeployOpen(true)}
              onNodeAction={(action, nodeId) =>
                void handleNodeAction(action, nodeId)
              }
              onOpenResults={setResultsNodeId}
              onOpenLogs={setLogNodeId}
              onOpenResize={setResizeNodeId}
            />
            <TradesSection
              tradesData={tradesQuery.data}
              nodes={nodes}
              isLoading={tradesQuery.isLoading}
              filterNode={filterNode}
              filterExchange={filterExchange}
              filterInstrument={filterInstrument}
              onChangeFilterNode={handleFilterNodeChange}
              onChangeFilterExchange={handleFilterExchangeChange}
              onChangeFilterInstrument={handleFilterInstrumentChange}
              tradesOffset={tradesOffset}
              onChangeTradesOffset={setTradesOffset}
              headingLevel="h2"
              title="Live positions & orders"
              description="Current open positions, open orders, past orders, closed positions, and fills across all running trading nodes."
            />
          </>
        )}

        {activeSection === "backtests" && (
          <BacktestsSection
            strategies={strategies}
            backtestJobs={backtestJobs}
            isLoading={backtestsQuery.isLoading}
            deploymentConfigs={deploymentConfigs}
            onChangeDeploymentConfig={handleChangeDeploymentConfig}
          />
        )}

        {activeSection === "trades" && (
          <TradesSection
            tradesData={tradesQuery.data}
            nodes={nodes}
            isLoading={tradesQuery.isLoading}
            filterNode={filterNode}
            filterExchange={filterExchange}
            filterInstrument={filterInstrument}
            onChangeFilterNode={handleFilterNodeChange}
            onChangeFilterExchange={handleFilterExchangeChange}
            onChangeFilterInstrument={handleFilterInstrumentChange}
            tradesOffset={tradesOffset}
            onChangeTradesOffset={setTradesOffset}
          />
        )}
      </div>

      <DeployWorkerDialog
        open={deployOpen}
        onOpenChange={setDeployOpen}
        userId={user?.id}
        mode={mode}
        onChangeMode={setMode}
        strategies={strategies}
        strategiesLoading={strategiesQuery.isLoading}
        atLimit={atLimit}
        deploymentConfigs={deploymentConfigs}
        onChangeDeploymentConfig={handleChangeDeploymentConfig}
        selectedProfileByStrategy={selectedProfileByStrategy}
        onSelectProfile={(strategyId, profileId) =>
          setSelectedProfileByStrategy((prev) => ({
            ...prev,
            [strategyId]: profileId,
          }))
        }
      />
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
      <ResizeNodeDialog
        nodeId={resizeNodeId}
        open={!!resizeNodeId}
        onOpenChange={(o) => !o && setResizeNodeId(null)}
      />
      <KillSwitchDialog
        open={killSwitchOpen}
        onOpenChange={setKillSwitchOpen}
        mode={overviewMode}
        nodes={overviewQuery.data?.nodes ?? []}
      />
    </AppShell>
  );
}
