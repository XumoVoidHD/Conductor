import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { DeploymentConfig } from "@/components/DeploymentConfig";
import { SectionAnchor } from "@/components/layout/metrics";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label, Select } from "@/components/ui/input";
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

export interface StrategiesSectionProps {
  userId?: string;
  mode: Exclude<TradingMode, "backtest">;
  strategies: Strategy[];
  isLoading: boolean;
  atLimit: boolean;
  deploymentConfigs: Record<string, Record<string, unknown>>;
  onChangeDeploymentConfig: (
    strategyId: string,
    config: Record<string, unknown>,
  ) => void;
  selectedProfileByStrategy: Record<string, string>;
  onSelectProfile: (strategyId: string, profileId: string) => void;
}

export function StrategiesSection({
  userId,
  mode,
  strategies,
  isLoading,
  atLimit,
  deploymentConfigs,
  onChangeDeploymentConfig,
  selectedProfileByStrategy,
  onSelectProfile,
}: StrategiesSectionProps) {
  const qc = useQueryClient();
  const [activeDeployment, setActiveDeployment] = useState<string | null>(null);
  const pendingDeployKeysRef = useRef<Record<string, string>>({});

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
    enabled: activeDeployment !== null,
    refetchInterval: 30_000,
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

  const brokerProfiles = brokersQuery.data?.profiles ?? [];
  const brokerProfileMap = useMemo(() => {
    const map = new Map<string, BrokerProfile>();
    brokerProfiles.forEach((p) => map.set(p.id, p));
    return map;
  }, [brokerProfiles]);

  const getSelectedBrokerId = (strategyId: string): string => {
    const selected = selectedProfileByStrategy[strategyId] ?? "";
    return selected && brokerProfileMap.has(selected) ? selected : "";
  };

  return (
    <SectionAnchor id="strategies">
      <Card>
        <CardHeader>
          <div>
            <h1 className="font-heading text-xl font-semibold">
              Deploy a strategy
            </h1>
            <CardDescription>
              Choose a strategy, then review its configuration before deploying.
            </CardDescription>
          </div>
        </CardHeader>
        <CardContent>
          {isLoading ? (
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
                const instruments = configInstruments(s, deploymentConfig);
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
                  deploy.isPending && deploy.variables?.strategy_id === s.id;

                return (
                  <article
                    key={s.id}
                    className="group flex flex-col rounded-xl border border-white/[0.08] bg-white/[0.04] p-5 backdrop-blur-sm transition-all duration-300 hover:border-accent/25 hover:bg-white/[0.07] hover:shadow-glow-sm"
                  >
                    <div className="flex-1">
                      <div className="flex items-start justify-between gap-2">
                        <h4 className="font-heading text-base font-semibold transition-colors group-hover:text-accent">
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
                          atLimit ? "Delete a node to free a slot" : undefined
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
                              Choose a saved connection and review this {mode}{" "}
                              deployment.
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
                                  onSelectProfile(s.id, e.target.value)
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
                                      : ["testnet", "paper", "demo"].includes(
                                          p.environment,
                                        ),
                                  )
                                  .map((p) => (
                                    <option key={p.id} value={p.id}>
                                      {p.label} · {adapterLabel(p.adapter)} (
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
                                  Mainnet/live profile selected while header is
                                  in Paper mode.
                                </p>
                              ) : isLiveSandboxHint ? (
                                <p className="text-[11px] text-muted-foreground">
                                  Sandbox profile is incompatible with Live
                                  mode. Choose a live profile.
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
                                onChangeDeploymentConfig(s.id, config)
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
                                const invalid =
                                  controls &&
                                  Array.from(controls).find(
                                    (control) => !control.checkValidity(),
                                  );
                                if (invalid) {
                                  const details = invalid.closest("details");
                                  if (details) details.open = true;
                                  invalid.reportValidity();
                                  toast.error(
                                    "Fix invalid configuration values before deploying.",
                                  );
                                  return;
                                }
                                const profileId = selectedProfileId || null;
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
  );
}
