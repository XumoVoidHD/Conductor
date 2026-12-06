import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AppShell, PageIntro } from "@/components/layout/app-shell";
import { BrokerVault } from "@/components/BrokerVault";
import { StrategyConfigEditor } from "@/components/StrategyConfigEditor";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input, Label, Select } from "@/components/ui/input";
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
            config: config ?? strategy?.default_config ?? {},
          }),
        },
      ),
    onSuccess: () => {
      toast.success("Strategy preset saved");
      setEditing(null);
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
    setEditing(duplicate ? null : preset.id);
    setName(preset.name + (duplicate ? " copy" : ""));
    setStrategyId(preset.strategy_id);
    setConfig(preset.config);
    document.getElementById("preset-name")?.focus();
  }
  function submit(e: FormEvent) {
    e.preventDefault();
    save.mutate();
  }
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>
            {editing ? "Edit preset" : "Create strategy preset"}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {strategies.isError && <p role="alert">{strategies.error.message}</p>}
          <form onSubmit={submit} className="space-y-4">
            <div>
              <Label htmlFor="strategy-choice">Strategy</Label>
              <Select
                id="strategy-choice"
                value={strategy?.id ?? ""}
                disabled={!!editing}
                onChange={(e) => {
                  setStrategyId(e.target.value);
                  setConfig(null);
                }}
              >
                {strategies.data?.strategies.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </Select>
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
              <Button disabled={!strategy || save.isPending} type="submit">
                Save preset
              </Button>
              {editing && (
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => {
                    setEditing(null);
                    setName("");
                    setConfig(null);
                  }}
                >
                  Cancel edit
                </Button>
              )}
            </div>
          </form>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Your saved presets</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            Presets are private to your account. Editing or deleting them does
            not change existing deployments.
          </p>
          {presets.isLoading && <p>Loading presets…</p>}
          {presets.isError && <p role="alert">{presets.error.message}</p>}
          {presets.data?.length === 0 && (
            <p>
              No presets yet. Choose a strategy and save your first
              configuration.
            </p>
          )}
          {presets.data?.map((p) => (
            <article
              className="space-y-3 rounded-xl border border-white/10 p-4"
              key={p.id}
            >
              <div className="font-medium">
                {p.name}{" "}
                <span className="text-xs text-muted-foreground">
                  · {p.strategy_id}
                </span>
              </div>
              <p className="break-all text-xs text-muted-foreground">
                {Object.entries(p.config)
                  .map(([key, value]) => `${key}: ${String(value)}`)
                  .join(" · ") || "No configuration required"}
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

export function SettingsPage({ section }: { section: string }) {
  const { user, logout, refreshMe } = useAuth();
  const status = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () => api<{ redis_ok: boolean }>("/api/v1/status"),
  });
  const nodes = useQuery({
    queryKey: ["account-quota", user?.id],
    queryFn: () =>
      api<{ node_count: number; max_trading_nodes: number }>(
        "/api/v1/nodes?limit=1",
      ),
  });
  return (
    <AppShell
      username={user?.username}
      redisOk={status.data?.redis_ok}
      onLogout={logout}
    >
      <PageIntro
        title="Settings"
        description="Manage your account, reusable strategy configurations and private broker connections."
      />
      <nav aria-label="Settings" className="mb-6 flex flex-wrap gap-2">
        {[
          ["user", "User settings"],
          ["strategies", "Strategies"],
          ["brokers", "Broker Vault"],
        ].map(([id, label]) => (
          <a
            key={id}
            href={`#/settings/${id}`}
            aria-current={section === id ? "page" : undefined}
            className={`nav-pill px-4 py-2 ${section === id ? "border-accent text-accent" : ""}`}
          >
            {label}
          </a>
        ))}
        <a href="#/" className="nav-pill px-4 py-2">
          ← Dashboard
        </a>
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
          <CardContent className="space-y-5">
            <dl className="grid gap-4 sm:grid-cols-2">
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
                <div key={label}>
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="mt-1 font-medium">{value}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-muted-foreground">
              Account details and access are managed by your administrator.
              Contact them for email or password changes.
            </p>
            <div className="flex gap-3">
              <Button
                variant="outline"
                onClick={() =>
                  void refreshMe()
                    .then(() => toast.success("Account refreshed"))
                    .catch((e: Error) => toast.error(e.message))
                }
              >
                Refresh account
              </Button>
              <Button variant="destructive" onClick={() => void logout()}>
                Sign out
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </AppShell>
  );
}
