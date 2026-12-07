import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Loader2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { SectionAnchor } from "@/components/layout/metrics";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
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
import {
  api,
  type BrokerAdapter,
  type BrokerProfile,
  type BrokerProfileCreateRequest,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import { fetchAllBrokers } from "@/lib/settings-data";
const BINANCE_ENVIRONMENTS = [
  "testnet",
  "paper",
  "demo",
  "mainnet",
  "live",
] as const;
const BYBIT_ENVIRONMENTS = ["testnet", "paper", "demo", "mainnet"] as const;
const IBKR_ENVIRONMENTS = ["paper", "live"] as const;
function adapterLabel(adapter: string): string {
  if (adapter === "binance") return "Binance";
  if (adapter === "bybit") return "Bybit";
  if (adapter === "interactive_brokers") return "Interactive Brokers";
  return adapter || "—";
}

function EnvironmentBadge({ environment }: { environment?: string }) {
  const normalized = String(environment || "").toLowerCase();
  if (!normalized) return <span className="text-muted-foreground">—</span>;
  const variant =
    normalized === "mainnet" || normalized === "live"
      ? "destructive"
      : normalized === "testnet" ||
          normalized === "paper" ||
          normalized === "demo"
        ? "running"
        : "secondary";
  return <Badge variant={variant}>{normalized}</Badge>;
}

function formatBrokerMetadataSummary(
  metadata: Record<string, unknown> | undefined,
): string[] {
  if (!metadata) return [];
  const items: string[] = [];
  if (typeof metadata.account_type === "string" && metadata.account_type) {
    items.push(`Account: ${metadata.account_type}`);
  }
  if (
    Array.isArray(metadata.product_types) &&
    metadata.product_types.length > 0
  ) {
    items.push(`Products: ${metadata.product_types.map(String).join(", ")}`);
  }
  if (
    Array.isArray(metadata.instrument_ids) &&
    metadata.instrument_ids.length > 0
  ) {
    items.push(
      `Instruments: ${metadata.instrument_ids.map(String).join(", ")}`,
    );
  }
  if (
    Array.isArray(metadata.load_contracts) &&
    metadata.load_contracts.length > 0
  ) {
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

function formatShortDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().slice(0, 10);
}

export function BrokerVault() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [advancedMetadata, setAdvancedMetadata] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const brokersQuery = useQuery({
    queryKey: ["brokers", user?.id],
    queryFn: fetchAllBrokers,
  });
  const brokerProfiles = brokersQuery.data?.profiles ?? [];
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

  function handleAdapterChange(nextAdapter: BrokerAdapter) {
    setBybitApiKey("");
    setBybitApiSecret("");
    setIbAccountId("");
    setAdvancedMetadata("");
    setBrokerAdapter(nextAdapter);
    setBrokerEnvironment(
      nextAdapter === "interactive_brokers" ? "paper" : "testnet",
    );
  }

  function handleBrokerEnvironmentChange(nextEnv: string) {
    setBrokerEnvironment(nextEnv);
    if (brokerAdapter === "interactive_brokers") {
      if (nextEnv === "live" && ibPort === "4002") setIbPort("4001");
      if (nextEnv === "paper" && ibPort === "4001") setIbPort("4002");
    }
  }

  const createBrokerProfile = useMutation({
    gcTime: 0,
    mutationFn: (payload: BrokerProfileCreateRequest) => {
      const extra: unknown = advancedMetadata.trim()
        ? JSON.parse(advancedMetadata)
        : {};
      if (!extra || typeof extra !== "object" || Array.isArray(extra))
        throw new Error("Advanced metadata must be a JSON object");
      payload.metadata = { ...payload.metadata, ...extra };
      return api<BrokerProfile>(
        editingId ? `/api/v1/brokers/${editingId}` : "/api/v1/brokers",
        {
          method: editingId ? "PUT" : "POST",
          body: JSON.stringify(payload),
        },
      );
    },
    onSettled: (): void => {
      createBrokerProfile.reset();
    },
    onSuccess: (profile) => {
      // Clear credentials immediately so raw secrets are never retained in UI state.
      setEditingId(null);
      setShowForm(false);
      setAdvancedMetadata("");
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
    onSuccess: () => {
      toast.success("Broker profile deleted");
      void qc.invalidateQueries({ queryKey: ["brokers"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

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
        toast.error(
          `${adapterLabel(brokerAdapter)} API key and API secret are required`,
        );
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
    const port = Number(ibPort);
    const clientId = Number(ibClientId);
    if (!accountId || !host) {
      toast.error("Interactive Brokers account ID and IBG host are required");
      return;
    }
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      toast.error("IBG port must be between 1 and 65535");
      return;
    }
    if (!Number.isInteger(clientId) || clientId < 0) {
      toast.error("IBG client ID must be a non-negative integer");
      return;
    }

    const symbol = ibSymbol.trim().toUpperCase();
    if (!symbol) {
      toast.error("A contract symbol is required for Interactive Brokers");
      return;
    }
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

  return (
    <SectionAnchor id="brokers">
      <Card>
        <CardHeader>
          <div>
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-accent" aria-hidden="true" />
              <CardTitle>Broker vault</CardTitle>
            </div>
            <CardDescription>
              Save per-account Binance, Bybit, or Interactive Brokers
              credentials. Secrets are encrypted at rest and masked on read.
            </CardDescription>
          </div>
          {!showForm && !editingId && (
            <Button size="sm" onClick={() => setShowForm(true)}>
              <Plus className="h-3.5 w-3.5" />
              Add profile
            </Button>
          )}
        </CardHeader>
        <CardContent className="space-y-6">
          {brokersQuery.isError && (
            <p role="alert" className="text-destructive">
              {brokersQuery.error.message}
            </p>
          )}
          {(showForm || editingId) && (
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
                    onChange={(e) =>
                      handleAdapterChange(e.target.value as BrokerAdapter)
                    }
                    className="h-11 w-full min-w-0 px-3"
                  >
                    <option value="binance">Binance</option>
                    <option value="bybit">Bybit</option>
                    <option value="interactive_brokers">
                      Interactive Brokers
                    </option>
                  </Select>
                </div>
                <div className="flex flex-col">
                  <Label htmlFor="broker-environment">Environment</Label>
                  <Select
                    id="broker-environment"
                    value={brokerEnvironment}
                    onChange={(e) =>
                      handleBrokerEnvironmentChange(e.target.value)
                    }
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
                      <Label htmlFor="binance-account-type">
                        Account type (optional)
                      </Label>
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
                      <Label htmlFor="bybit-product-type">
                        Product type (optional)
                      </Label>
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
                    <Label htmlFor="bybit-instrument-ids">
                      Instrument IDs (optional)
                    </Label>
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
                      <Label htmlFor="ib-symbol">Contract symbol</Label>
                      <Input
                        id="ib-symbol"
                        required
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

              <details>
                <summary className="cursor-pointer text-sm text-accent">
                  Advanced adapter configuration
                </summary>
                <Label htmlFor="broker-metadata">
                  Metadata overrides (JSON object)
                </Label>
                <textarea
                  id="broker-metadata"
                  rows={4}
                  className="w-full rounded-lg border border-white/10 bg-background p-3 font-mono text-xs"
                  value={advancedMetadata}
                  onChange={(e) => setAdvancedMetadata(e.target.value)}
                  placeholder={
                    brokerAdapter === "interactive_brokers"
                      ? '{"instrument_id":"AAPL.NASDAQ","load_contracts":[{"secType":"STK","symbol":"AAPL","exchange":"SMART","currency":"USD"}]}'
                      : '{"load_all_instruments":false}'
                  }
                />
                <p className="text-xs text-muted-foreground">
                  {brokerAdapter === "interactive_brokers"
                    ? "Optional instrument_id or multiple load_contracts. Overrides the single contract above."
                    : "Optional load_all_instruments; Binance also supports us. Instrument IDs can be comma-separated above."}{" "}
                  The server validates supported keys. Do not enter secrets
                  here.
                </p>
              </details>
              <p className="text-sm text-muted-foreground">
                {editingId
                  ? "Replacing this profile requires re-entering all credentials. Existing deployments keep their launch settings."
                  : "Credentials are encrypted and never returned. Use a sandbox environment for paper trading."}
              </p>
              <div className="flex justify-end gap-2">
                {!editingId && (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      setShowForm(false);
                      setBybitApiKey("");
                      setBybitApiSecret("");
                      setIbAccountId("");
                      setAdvancedMetadata("");
                    }}
                  >
                    Cancel
                  </Button>
                )}
                {editingId && (
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => {
                      setEditingId(null);
                      setShowForm(false);
                      setAdvancedMetadata("");
                      setBrokerLabel("");
                      setBybitApiKey("");
                      setBybitApiSecret("");
                      setIbAccountId("");
                    }}
                  >
                    Cancel edit
                  </Button>
                )}
                <Button
                  type="submit"
                  size="sm"
                  disabled={createBrokerProfile.isPending}
                >
                  {createBrokerProfile.isPending ? (
                    <Loader2
                      className="h-3.5 w-3.5 animate-spin"
                      aria-hidden="true"
                    />
                  ) : (
                    <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  {editingId ? "Replace broker profile" : "Save broker profile"}
                </Button>
              </div>
            </form>
          )}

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
                  No saved broker profiles yet. Create one to use when
                  deploying.
                </TableEmpty>
              ) : (
                brokerProfiles.map((profile) => {
                  const maskedEntries = Object.entries(
                    profile.masked_credentials ?? {},
                  );
                  const metaSummary = formatBrokerMetadataSummary(
                    profile.metadata,
                  );
                  const isDeletingThis =
                    deleteBrokerProfile.isPending &&
                    deleteBrokerProfile.variables === profile.id;
                  return (
                    <TableRow key={profile.id}>
                      <TableCell>
                        <div className="font-medium text-foreground">
                          {profile.label}
                        </div>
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
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            setEditingId(profile.id);
                            setBrokerLabel(profile.label);
                            handleAdapterChange(profile.adapter);
                            setBrokerEnvironment(profile.environment);
                            setBybitApiKey("");
                            setBybitApiSecret("");
                            setIbAccountId("");
                            setBinanceAccountType(
                              String(profile.metadata.account_type || ""),
                            );
                            setBybitProductType(
                              String(
                                (
                                  profile.metadata.product_types as
                                    string[] | undefined
                                )?.[0] || "",
                              ),
                            );
                            setBybitInstrumentIds(
                              (
                                profile.metadata.instrument_ids as
                                  string[] | undefined
                              )?.join(", ") || "",
                            );
                            const contract = (
                              profile.metadata.load_contracts as
                                Record<string, string>[] | undefined
                            )?.[0];
                            setIbHost(
                              String(
                                profile.masked_credentials.ibg_host ||
                                  "127.0.0.1",
                              ),
                            );
                            setIbPort(
                              String(
                                profile.masked_credentials.ibg_port ||
                                  (profile.environment === "live"
                                    ? 4001
                                    : 4002),
                              ),
                            );
                            setIbClientId(
                              String(
                                profile.masked_credentials.ibg_client_id ?? 1,
                              ),
                            );
                            setIbSymbol(contract?.symbol || "");
                            setIbSecType(contract?.secType || "STK");
                            setIbExchange(contract?.exchange || "SMART");
                            setIbCurrency(contract?.currency || "USD");
                            setIbUseRth(
                              profile.metadata.use_regular_trading_hours !==
                                false,
                            );
                            const extra = Object.fromEntries(
                              Object.entries(profile.metadata).filter(
                                ([key]) =>
                                  ![
                                    "account_type",
                                    "product_types",
                                    "instrument_ids",
                                    "load_contracts",
                                    "use_regular_trading_hours",
                                  ].includes(key),
                              ),
                            );
                            if (
                              (
                                profile.metadata.load_contracts as
                                  unknown[] | undefined
                              )?.length &&
                              (profile.metadata.load_contracts as unknown[])
                                .length > 1
                            )
                              extra.load_contracts =
                                profile.metadata.load_contracts;
                            if (
                              (
                                profile.metadata.product_types as
                                  unknown[] | undefined
                              )?.length &&
                              (profile.metadata.product_types as unknown[])
                                .length > 1
                            )
                              extra.product_types =
                                profile.metadata.product_types;
                            setAdvancedMetadata(
                              Object.keys(extra).length
                                ? JSON.stringify(extra, null, 2)
                                : "",
                            );
                            requestAnimationFrame(() =>
                              document.getElementById("broker-label")?.focus(),
                            );
                          }}
                        >
                          Edit / replace
                        </Button>
                        <Button
                          size="sm"
                          variant="destructive"
                          disabled={deleteBrokerProfile.isPending}
                          onClick={() => {
                            if (
                              window.confirm(
                                `Delete broker profile "${profile.label}"?`,
                              )
                            )
                              deleteBrokerProfile.mutate(profile.id);
                          }}
                        >
                          {isDeletingThis ? (
                            <Loader2
                              className="h-3 w-3 animate-spin"
                              aria-hidden="true"
                            />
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
  );
}
