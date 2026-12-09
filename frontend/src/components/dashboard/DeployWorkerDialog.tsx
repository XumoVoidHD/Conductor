import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Loader2, Play, Rocket } from "lucide-react";
import { toast } from "sonner";
import { DeploymentConfig } from "@/components/DeploymentConfig";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
import { cn } from "@/lib/utils";
import { api, ApiError, type BrokerProfile, type Strategy } from "@/lib/api";
import { fetchAllBrokers } from "@/lib/settings-data";
import {
  configError,
  configInstruments,
  effectiveConfig,
} from "@/lib/strategy-config";
import type { TradingMode } from "@/lib/trading-mode-context";

function adapterLabel(adapter: string): string {
  if (adapter === "binance") return "Binance";
  if (adapter === "bybit") return "Bybit";
  if (adapter === "interactive_brokers") return "Interactive Brokers";
  return adapter || "—";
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

export interface DeployWorkerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userId?: string;
  mode: Exclude<TradingMode, "backtest">;
  onChangeMode: (mode: Exclude<TradingMode, "backtest">) => void;
  strategies: Strategy[];
  strategiesLoading: boolean;
  atLimit: boolean;
  deploymentConfigs: Record<string, Record<string, unknown>>;
  onChangeDeploymentConfig: (
    strategyId: string,
    config: Record<string, unknown>,
  ) => void;
  selectedProfileByStrategy: Record<string, string>;
  onSelectProfile: (strategyId: string, profileId: string) => void;
}

interface DeployVariables {
  strategy_id: string;
  mode: Exclude<TradingMode, "backtest">;
  broker_profile_id: string | null;
  intentKey: string;
  idempotencyKey: string;
  config: Record<string, unknown>;
  autoRun: boolean;
}

export function DeployWorkerDialog({
  open,
  onOpenChange,
  userId,
  mode,
  onChangeMode,
  strategies,
  strategiesLoading,
  atLimit,
  deploymentConfigs,
  onChangeDeploymentConfig,
  selectedProfileByStrategy,
  onSelectProfile,
}: DeployWorkerDialogProps) {
  const qc = useQueryClient();
  const [selectedStrategyId, setSelectedStrategyId] = useState<string>("");
  const pendingDeployKeysRef = useRef<Record<string, string>>({});

  useEffect(() => {
    if (!open) return;
    if (
      strategies.length > 0 &&
      !strategies.some((s) => s.id === selectedStrategyId)
    ) {
      setSelectedStrategyId(strategies[0].id);
    }
  }, [open, strategies, selectedStrategyId]);

  const selectedStrategy = useMemo(
    () => strategies.find((s) => s.id === selectedStrategyId) ?? strategies[0],
    [strategies, selectedStrategyId],
  );

  function getOrCreateDeployKey(intentKey: string): string {
    const existing = pendingDeployKeysRef.current[intentKey];
    if (existing) return existing;
    const generated = newIdempotencyKey();
    pendingDeployKeysRef.current[intentKey] = generated;
    return generated;
  }

  const brokersQuery = useQuery({
    queryKey: ["brokers", userId],
    queryFn: fetchAllBrokers,
    enabled: open,
    refetchInterval: 30_000,
  });

  const deploy = useMutation({
    mutationFn: async ({
      strategy_id,
      mode: deployMode,
      broker_profile_id,
      idempotencyKey,
      config,
      autoRun,
    }: DeployVariables) => {
      const created = await api<{ node_id?: string }>("/api/v1/nodes", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({
          strategy_id,
          mode: deployMode,
          broker_profile_id,
          config,
        }),
      });
      if (autoRun && created.node_id) {
        try {
          await api(`/api/v1/nodes/${encodeURIComponent(created.node_id)}/run`, {
            method: "POST",
          });
        } catch (runErr) {
          return {
            node_id: created.node_id,
            started: false,
            runError:
              runErr instanceof Error
                ? runErr.message
                : "Created deployment, but failed to start strategy.",
          };
        }
      }
      return {
        node_id: created.node_id,
        started: autoRun && Boolean(created.node_id),
        runError: null as string | null,
      };
    },
    onSuccess: (data, { intentKey }) => {
      onOpenChange(false);
      delete pendingDeployKeysRef.current[intentKey];
      if (data.runError) {
        toast.warning(
          `Deployed → ${data.node_id || "ok"}, but run failed: ${data.runError}`,
        );
      } else if (data.started) {
        toast.success(`Deployed & running → ${data.node_id || "ok"}`);
      } else {
        toast.success(`Deployed → ${data.node_id || "ok"}`);
      }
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

  const brokerProfiles = brokersQuery.data?.profiles ?? [];
  const brokerProfileMap = useMemo(() => {
    const map = new Map<string, BrokerProfile>();
    brokerProfiles.forEach((p) => map.set(p.id, p));
    return map;
  }, [brokerProfiles]);

  const compatibleProfiles = useMemo(
    () =>
      brokerProfiles.filter((p) =>
        mode === "live"
          ? ["mainnet", "live"].includes(p.environment)
          : ["testnet", "paper", "demo"].includes(p.environment),
      ),
    [brokerProfiles, mode],
  );

  const selectedProfileId = useMemo(() => {
    if (!selectedStrategy) return "";
    const selected = selectedProfileByStrategy[selectedStrategy.id] ?? "";
    return selected && brokerProfileMap.has(selected) ? selected : "";
  }, [selectedStrategy, selectedProfileByStrategy, brokerProfileMap]);

  const selectedProfile = selectedProfileId
    ? brokerProfileMap.get(selectedProfileId)
    : undefined;

  const isPaperLiveMismatch = Boolean(
    mode === "paper" &&
      selectedProfile &&
      (selectedProfile.environment === "mainnet" ||
        selectedProfile.environment === "live"),
  );
  const isLiveSandboxHint = Boolean(
    mode === "live" &&
      selectedProfile &&
      (selectedProfile.environment === "testnet" ||
        selectedProfile.environment === "paper" ||
        selectedProfile.environment === "demo"),
  );

  const deploymentConfig = selectedStrategy
    ? effectiveConfig(
        selectedStrategy,
        deploymentConfigs[selectedStrategy.id] ?? {},
      )
    : {};
  const instruments = selectedStrategy
    ? configInstruments(selectedStrategy, deploymentConfig)
    : [];
  const venue =
    selectedProfile?.adapter === "binance"
      ? "BINANCE"
      : selectedProfile?.adapter === "bybit"
        ? "BYBIT"
        : null;
  const schemaProblem = selectedStrategy
    ? configError(selectedStrategy, deploymentConfig)
    : null;
  const configProblem =
    schemaProblem ||
    (venue &&
    instruments.some((instrument) => !instrument.endsWith(`.${venue}`))
      ? `This connection requires a .${venue} instrument ID and matching bar type.`
      : null);

  function submitDeploy(
    dialogRoot: HTMLElement | null,
    autoRun: boolean,
  ) {
    if (!selectedStrategy) return;
    const controls = dialogRoot?.querySelectorAll<
      HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement
    >("input, textarea, select");
    const invalid =
      controls &&
      Array.from(controls).find((control) => !control.checkValidity());
    if (invalid) {
      const details = invalid.closest("details");
      if (details) details.open = true;
      invalid.reportValidity();
      toast.error("Fix invalid configuration values before deploying.");
      return;
    }

    const profileId = selectedProfileId || null;
    const config = effectiveConfig(
      selectedStrategy,
      deploymentConfigs[selectedStrategy.id] ?? {},
    );
    const intentKey =
      deployIntentKey(selectedStrategy.id, mode, profileId) +
      JSON.stringify(config);
    deploy.mutate({
      strategy_id: selectedStrategy.id,
      mode,
      broker_profile_id: profileId,
      config,
      intentKey,
      idempotencyKey: getOrCreateDeployKey(intentKey),
      autoRun,
    });
  }

  const canDeploy =
    Boolean(selectedStrategy) &&
    !atLimit &&
    !deploy.isPending &&
    Boolean(selectedProfileId) &&
    !isPaperLiveMismatch &&
    !isLiveSandboxHint &&
    !configProblem;

  return (
    <Dialog open={open} onOpenChange={(next) => !deploy.isPending && onOpenChange(next)}>
      <DialogContent className="max-w-xl grid-rows-[auto_minmax(0,1fr)]">
        <DialogHeader>
          <DialogTitle>New deployment</DialogTitle>
          <DialogDescription>
            Select a strategy, review its configuration, and choose a {mode}{" "}
            broker profile.
          </DialogDescription>
        </DialogHeader>

        <div className="overflow-y-auto px-6 pb-6">
          {strategiesLoading ? (
            <div className="flex h-32 items-center justify-center">
              <Loader2
                className="h-5 w-5 animate-spin text-muted-foreground"
                aria-label="Loading strategies"
              />
            </div>
          ) : !selectedStrategy ? (
            <p className="py-6 text-sm text-muted-foreground">
              No strategies available in catalog.
            </p>
          ) : (
            <>
              {/* 0. Trading mode (Paper / Live) */}
              <div className="mt-3 flex items-center justify-between gap-3">
                <Label className="mb-0">Environment</Label>
                <div
                  className="inline-flex rounded-full border border-white/10 bg-white/[0.05] p-1 backdrop-blur-md"
                  role="tablist"
                  aria-label="Trading mode"
                >
                  {(
                    [
                      { id: "paper", label: "Paper" },
                      { id: "live", label: "Live" },
                    ] as const
                  ).map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      role="tab"
                      aria-selected={mode === item.id}
                      onClick={() => onChangeMode(item.id)}
                      className={cn(
                        "min-w-[5rem] rounded-full px-3.5 py-1.5 text-[11px] font-semibold uppercase tracking-wide transition-all duration-200 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
                        mode === item.id
                          ? item.id === "live"
                            ? "bg-amber-400 text-zinc-950 shadow-glow-sm"
                            : "bg-accent text-accent-foreground shadow-glow-sm"
                          : "text-muted-foreground hover:text-foreground",
                      )}
                    >
                      {item.label}
                    </button>
                  ))}
                </div>
              </div>

              {/* 1. Strategy selection */}
              <div className="mt-4 flex flex-col gap-1.5 border-t border-white/[0.06] pt-3">
                <Label htmlFor="deploy-strategy-select" className="mb-0">
                  Strategy
                </Label>
                <SelectMenu
                  id="deploy-strategy-select"
                  ariaLabel="Strategy"
                  value={selectedStrategy.id}
                  onValueChange={setSelectedStrategyId}
                  options={strategies.map((s) => ({
                    value: s.id,
                    label: s.name,
                    description: s.description || undefined,
                  }))}
                />
                {selectedStrategy.description && (
                  <p className="text-xs text-muted-foreground">
                    {selectedStrategy.description}
                  </p>
                )}
              </div>

              {/* 2. Strategy configuration */}
              <div className="mt-4 border-t border-white/[0.06] pt-3">
                <DeploymentConfig
                  strategy={selectedStrategy}
                  value={
                    deploymentConfigs[selectedStrategy.id] ??
                    selectedStrategy.default_config ??
                    {}
                  }
                  onChange={(config) =>
                    onChangeDeploymentConfig(selectedStrategy.id, config)
                  }
                />
              </div>

              {/* 3. Broker profile */}
              <div className="mt-4 flex flex-col gap-1.5 border-t border-white/[0.06] pt-3">
                <Label htmlFor="deploy-broker-select" className="mb-0">
                  Broker profile
                </Label>
                <SelectMenu
                  id="deploy-broker-select"
                  ariaLabel={`Broker profile for ${selectedStrategy.name}`}
                  value={selectedProfileId}
                  onValueChange={(nextProfileId) =>
                    onSelectProfile(selectedStrategy.id, nextProfileId)
                  }
                  placeholder="Select a saved broker profile"
                  options={compatibleProfiles.map((p) => ({
                    value: p.id,
                    label: `${p.label} · ${adapterLabel(p.adapter)} (${p.environment})`,
                  }))}
                />
                {brokersQuery.isLoading ? (
                  <p className="text-sm text-muted-foreground">
                    Loading saved connections…
                  </p>
                ) : brokersQuery.isError ? (
                  <p role="alert" className="text-sm text-destructive">
                    {brokersQuery.error.message}
                  </p>
                ) : isPaperLiveMismatch ? (
                  <p className="text-[11px] text-amber-300">
                    Mainnet/live profile selected while header is in Paper mode.
                  </p>
                ) : isLiveSandboxHint ? (
                  <p className="text-[11px] text-muted-foreground">
                    Sandbox profile is incompatible with Live mode. Choose a live
                    profile.
                  </p>
                ) : compatibleProfiles.length === 0 ? (
                  <p className="text-[11px] text-muted-foreground">
                    No {mode} broker profiles found. Add saved credentials in{" "}
                    <Link
                      to="/settings/brokers"
                      onClick={() => onOpenChange(false)}
                      className="text-accent underline-offset-2 hover:underline"
                    >
                      Broker vault
                    </Link>
                    .
                  </p>
                ) : null}
              </div>

              {configProblem && !schemaProblem && (
                <p role="alert" className="mt-3 text-xs text-amber-300">
                  {configProblem}
                </p>
              )}

              {/* 4. Actions: Cancel, Deploy, Deploy & Run */}
              <div className="mt-5 flex flex-wrap items-center justify-end gap-2 border-t border-white/[0.06] pt-4">
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={deploy.isPending}
                  onClick={() => onOpenChange(false)}
                >
                  Cancel
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={!canDeploy}
                  title={
                    atLimit ? "Delete a deployment to free a slot" : undefined
                  }
                  onClick={(e) =>
                    submitDeploy(e.currentTarget.closest("[role=dialog]"), false)
                  }
                >
                  {deploy.isPending && !deploy.variables?.autoRun ? (
                    <Loader2
                      className="h-3.5 w-3.5 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <Rocket className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  {mode === "live" ? "Deploy live" : "Deploy paper"}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={!canDeploy}
                  title={
                    atLimit ? "Delete a deployment to free a slot" : undefined
                  }
                  onClick={(e) =>
                    submitDeploy(e.currentTarget.closest("[role=dialog]"), true)
                  }
                >
                  {deploy.isPending && deploy.variables?.autoRun ? (
                    <Loader2
                      className="h-3.5 w-3.5 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <Play className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  Deploy & Run
                </Button>
              </div>
            </>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
