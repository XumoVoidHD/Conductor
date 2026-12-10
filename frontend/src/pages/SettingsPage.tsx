import {
  configError,
  effectiveConfig,
  presetSummary,
} from "@/lib/strategy-config";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, Navigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { AppShell, PageIntro } from "@/components/layout/app-shell";
import { BrokerVault } from "@/components/BrokerVault";
import { StrategyConfigEditor } from "@/components/StrategyConfigEditor";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
import { api, type StrategyPreset } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { fetchAllStrategies, fetchAllPresets } from "@/lib/settings-data";

function StrategySettings() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const strategies = useQuery({
    queryKey: ["strategies", user?.id],
    queryFn: fetchAllStrategies,
  });
  const presets = useQuery({
    queryKey: ["strategy-presets", user?.id],
    queryFn: fetchAllPresets,
  });
  const [showForm, setShowForm] = useState(false);
  const [strategyId, setStrategyId] = useState("");
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [config, setConfig] = useState<Record<string, unknown> | null>(null);
  const strategy =
    strategies.data?.strategies.find((s) => s.id === strategyId) ??
    strategies.data?.strategies[0];
  const save = useMutation({
    mutationFn: () =>
      api(
        editing
          ? `/api/v1/strategy-presets/${editing}`
          : "/api/v1/strategy-presets",
        {
          method: editing ? "PUT" : "POST",
          body: JSON.stringify({
            strategy_id: strategy?.id,
            name,
            config: strategy ? effectiveConfig(strategy, config ?? {}) : {},
          }),
        },
      ),
    onSuccess: () => {
      toast.success("Strategy preset saved");
      setEditing(null);
      setShowForm(false);
      setName("");
      setConfig(null);
      void qc.invalidateQueries({ queryKey: ["strategy-presets"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const remove = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/strategy-presets/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      toast.success("Preset deleted");
      void qc.invalidateQueries({ queryKey: ["strategy-presets"] });
    },
    onError: (e: Error) => toast.error(e.message),
  });
  function edit(preset: StrategyPreset, duplicate = false) {
    setShowForm(true);
    setEditing(duplicate ? null : preset.id);
    setName(preset.name + (duplicate ? " copy" : ""));
    setStrategyId(preset.strategy_id);
    setConfig(preset.config);
    requestAnimationFrame(() =>
      document.getElementById("preset-name")?.focus(),
    );
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!strategy) return;
    const problem = configError(strategy, config ?? {});
    if (problem) {
      toast.error(problem);
      return;
    }
    save.mutate();
  }
  return (
    <div className={showForm ? "grid gap-6 lg:grid-cols-2" : "space-y-6"}>
      {showForm && (
        <Card>
          <CardHeader>
            <CardTitle>
              {editing ? "Edit preset" : "Create strategy preset"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {strategies.isError && (
              <p role="alert">{strategies.error.message}</p>
            )}
            <form onSubmit={submit} className="space-y-4">
              <div>
                <Label htmlFor="strategy-choice">Strategy</Label>
                <SelectMenu
                  id="strategy-choice"
                  value={strategy?.id ?? ""}
                  disabled={!!editing}
                  placeholder="Select strategy"
                  onValueChange={(next) => {
                    setStrategyId(next);
                    setConfig(null);
                  }}
                  options={(strategies.data?.strategies ?? []).map((s) => ({
                    value: s.id,
                    label: s.name,
                  }))}
                />
              </div>
              <p className="text-sm text-muted-foreground">
                {strategy?.description}
              </p>
              <div>
                <Label htmlFor="preset-name">Preset name</Label>
                <Input
                  id="preset-name"
                  required
                  maxLength={128}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. BTC one-minute paper"
                />
              </div>
              {strategy && (
                <StrategyConfigEditor
                  strategy={strategy}
                  value={config ?? strategy.default_config ?? {}}
                  onChange={setConfig}
                />
              )}
              <div className="flex gap-2">
                <Button
                  disabled={
                    !strategy || !strategy.config_schema || save.isPending
                  }
                  type="submit"
                >
                  Save preset
                </Button>
                {showForm && (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      setEditing(null);
                      setShowForm(false);
                      setName("");
                      setConfig(null);
                    }}
                  >
                    Cancel
                  </Button>
                )}
              </div>
            </form>
          </CardContent>
        </Card>
      )}
      <Card>
        <CardHeader>
          <CardTitle>Saved presets</CardTitle>
          {!showForm && (
            <Button
              size="sm"
              onClick={() => {
                setEditing(null);
                setName("");
                setConfig(null);
                setShowForm(true);
              }}
            >
              Create preset
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Presets are private to your account. Editing or deleting them does
            not change existing deployments.
          </p>
          {presets.isLoading && <p>Loading presets…</p>}
          {presets.isError && <p role="alert">{presets.error.message}</p>}
          {presets.data?.length === 0 && (
            <p>No presets yet. Create one to reuse a strategy configuration.</p>
          )}
          {presets.data?.map((p) => (
            <article
              className="space-y-3 rounded-xl border border-border p-4"
              key={p.id}
            >
              <div className="font-medium">
                {p.name}{" "}
                <span className="text-xs text-muted-foreground">
                  · {p.strategy_id}
                </span>
              </div>
              <p className="break-all text-xs text-muted-foreground">
                {presetSummary(
                  strategies.data?.strategies.find(
                    (strategy) => strategy.id === p.strategy_id,
                  ),
                  p.config,
                )}
              </p>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => edit(p)}>
                  Edit
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => edit(p, true)}
                >
                  Duplicate
                </Button>
                <Button
                  size="sm"
                  variant="destructive"
                  disabled={remove.isPending}
                  onClick={() => {
                    if (window.confirm(`Delete preset "${p.name}"?`))
                      remove.mutate(p.id);
                  }}
                >
                  Delete
                </Button>
              </div>
            </article>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

export function SettingsPage() {
  const { section } = useParams<{ section?: string }>();
  const isValidSection =
    section === "user" || section === "strategies" || section === "brokers";
  const { user, logout } = useAuth();
  const status = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () => api<{ redis_ok: boolean }>("/api/v1/status"),
    enabled: isValidSection,
  });
  const nodes = useQuery({
    queryKey: ["account-quota", user?.id],
    queryFn: () =>
      api<{ node_count: number; max_trading_nodes: number }>(
        "/api/v1/nodes?limit=1",
      ),
    enabled: isValidSection,
  });

  if (!isValidSection) {
    return <Navigate to="/settings/user" replace />;
  }

  return (
    <AppShell
      username={user?.username}
      redisOk={status.data?.redis_ok}
      onLogout={logout}
    >
      <PageIntro
        title={section === "brokers" ? "Broker vault" : section === "strategies" ? "Strategy presets" : "Account settings"}
        description="Manage your account, reusable strategy configurations and private broker connections."
      />
      <nav aria-label="Settings" className="mb-7 flex flex-wrap gap-1 border-b border-border/60 pb-4">
        {[
          ["user", "User settings"],
          ["strategies", "Strategies"],
          ["brokers", "Broker Vault"],
        ].map(([id, label]) => (
          <Link
            key={id}
            to={`/settings/${id}`}
            aria-current={section === id ? "page" : undefined}
            className="nav-pill"
          >
            {label}
          </Link>
        ))}
      </nav>
      {section === "brokers" ? (
        <BrokerVault />
      ) : section === "strategies" ? (
        <StrategySettings />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>User settings</CardTitle>
          </CardHeader>
          <CardContent className="space-y-6">
            <dl className="grid gap-px overflow-hidden rounded-lg border border-border/70 bg-border/60 sm:grid-cols-2">
              {[
                ["Username", user?.username],
                ["Email", user?.email],
                ["Role", user?.role],
                ["Account status", user?.is_active ? "Active" : "Inactive"],
                [
                  "Trading node quota",
                  nodes.data
                    ? `${nodes.data.node_count} / ${nodes.data.max_trading_nodes}`
                    : `Up to ${user?.trading_nodes}`,
                ],
              ].map(([label, value]) => (
                <div key={label} className="min-w-0 bg-card px-5 py-4">
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="mt-1.5 break-words text-sm font-medium">{value}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-muted-foreground">
              Account details and access are managed by your administrator.
              Contact them for email or password changes.
            </p>
          </CardContent>
        </Card>
      )}
    </AppShell>
  );
}
