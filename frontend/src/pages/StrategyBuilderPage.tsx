import { useEffect, useState, type FormEvent } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import { oneDark } from "@codemirror/theme-one-dark";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  FlaskConical,
  Loader2,
  MessageSquare,
  Play,
  Plus,
  Rocket,
  Save,
  Send,
  ShieldAlert,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { StrategyConfigEditor } from "@/components/StrategyConfigEditor";
import { BacktestStatusBadge } from "@/components/dashboard/shared";
import { fetchAllBacktests } from "@/components/dashboard/shared";
import { AppShell, PageIntro } from "@/components/layout/app-shell";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input, Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  api,
  type BacktestCreateRequest,
  type BacktestJob,
  type Strategy,
  type StrategyDraft,
  type StrategyDraftListResponse,
  type StrategySourceResponse,
  type StrategyValidationResponse,
} from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import {
  buildPreviewStrategy,
  defaultBacktestRange,
  normalizeDraftSlug,
} from "@/lib/builder";
import { fetchAllStrategies } from "@/lib/settings-data";
import { configError, effectiveConfig } from "@/lib/strategy-config";

const TIMEFRAME_OPTIONS = ["1m", "5m", "15m", "30m", "1h", "4h", "1d"] as const;

export function StrategyBuilderPage() {
  const { user, logout } = useAuth();
  const qc = useQueryClient();
  const isAdmin = user?.role === "ADMIN";

  const [selectedDraftId, setSelectedDraftId] = useState("");
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [sourceCode, setSourceCode] = useState("");
  const [dirty, setDirty] = useState(false);
  const [validation, setValidation] =
    useState<StrategyValidationResponse | null>(null);
  const [previewConfig, setPreviewConfig] = useState<Record<string, unknown>>(
    {},
  );
  const [chatInput, setChatInput] = useState("");
  const [isPublic, setIsPublic] = useState(false);
  const [allowSourceView, setAllowSourceView] = useState(false);
  const [loadSlug, setLoadSlug] = useState("");

  const [btSymbol, setBtSymbol] = useState("BTCUSDT-LINEAR.BYBIT");
  const [btTimeframe, setBtTimeframe] = useState("1h");
  const [btStartDate, setBtStartDate] = useState(
    () => defaultBacktestRange().start,
  );
  const [btEndDate, setBtEndDate] = useState(() => defaultBacktestRange().end);
  const [btInitialBalance, setBtInitialBalance] = useState("10000");

  const statusQuery = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () =>
      api<{ redis_ok: boolean; user_id: string }>("/api/v1/status"),
    refetchInterval: 30_000,
  });

  const draftsQuery = useQuery({
    queryKey: ["strategy-drafts", user?.id],
    queryFn: () => api<StrategyDraftListResponse>("/api/v1/strategy-drafts"),
  });

  const strategiesQuery = useQuery({
    queryKey: ["strategies", user?.id],
    queryFn: fetchAllStrategies,
  });

  const backtestsQuery = useQuery({
    queryKey: ["backtests", user?.id],
    queryFn: fetchAllBacktests,
    refetchInterval: (query) => {
      const jobs = query.state.data?.jobs ?? [];
      const active = jobs.some((j) =>
        ["queued", "pending", "running", "starting"].includes(
          (j.status || "").toLowerCase(),
        ),
      );
      return active ? 3_000 : 15_000;
    },
  });

  const drafts = draftsQuery.data?.items ?? [];
  const activeDraftId =
    selectedDraftId && drafts.some((d) => d.id === selectedDraftId)
      ? selectedDraftId
      : (drafts[0]?.id ?? "");

  const activeDraftDetailQuery = useQuery({
    queryKey: ["strategy-draft", user?.id, activeDraftId],
    queryFn: () =>
      api<StrategyDraft>(
        `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}`,
      ),
    enabled: Boolean(activeDraftId),
  });

  const activeDraft =
    activeDraftDetailQuery.data ??
    drafts.find((d) => d.id === activeDraftId) ??
    null;

  useEffect(() => {
    if (!activeDraft || dirty) return;
    setName(activeDraft.name);
    setSlug(activeDraft.slug ?? "");
    setSourceCode(activeDraft.source_code);
    setValidation(activeDraft.validation ?? null);
    setPreviewConfig({});
  }, [activeDraft?.id, activeDraft?.updated_at]);

  const strategies = strategiesQuery.data?.strategies ?? [];
  const loadableStrategies = strategies.filter(
    (s) =>
      isAdmin ||
      s.created_by === user?.username ||
      Boolean(s.allow_source_view),
  );

  const publishedStrategy = activeDraft?.published_strategy_slug
    ? strategies.find((s) => s.slug === activeDraft.published_strategy_slug)
    : undefined;

  const previewStrategy = buildPreviewStrategy(
    slug || activeDraft?.published_strategy_slug || name,
    validation,
  );

  const createDraft = useMutation({
    mutationFn: () =>
      api<StrategyDraft>("/api/v1/strategy-drafts", {
        method: "POST",
        body: JSON.stringify({ name: "Untitled Strategy" }),
      }),
    onSuccess: (created) => {
      setSelectedDraftId(created.id);
      setName(created.name);
      setSlug(created.slug ?? "");
      setSourceCode(created.source_code);
      setValidation(created.validation ?? null);
      setPreviewConfig({});
      setDirty(false);
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
      toast.success("Created new strategy draft");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const saveDraft = useMutation({
    mutationFn: () =>
      api<StrategyDraft>(
        `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            name: name.trim() || "Untitled Strategy",
            slug: slug.trim() || null,
            source_code: sourceCode,
          }),
        },
      ),
    onSuccess: (updated) => {
      setDirty(false);
      setValidation(updated.validation ?? null);
      qc.setQueryData(["strategy-draft", user?.id, updated.id], updated);
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
      toast.success("Draft saved");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const deleteDraft = useMutation({
    mutationFn: (id: string) =>
      api(`/api/v1/strategy-drafts/${encodeURIComponent(id)}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      setSelectedDraftId("");
      setDirty(false);
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
      toast.success("Draft deleted");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const validateCode = useMutation({
    mutationFn: (code: string) =>
      api<StrategyValidationResponse>("/api/v1/strategies/validate", {
        method: "POST",
        body: JSON.stringify({
          source_code: code,
          slug: normalizeDraftSlug(slug || name) || undefined,
        }),
      }),
    onSuccess: (res) => {
      setValidation(res);
      if (res.valid) {
        toast.success(`Valid strategy (${res.class_name} / ${res.config_class})`);
      } else {
        toast.error(res.errors[0]?.message || "Validation failed");
      }
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const sendMessage = useMutation({
    mutationFn: (content: string) =>
      api<StrategyDraft>(
        `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}/messages`,
        {
          method: "POST",
          body: JSON.stringify({ content }),
        },
      ),
    onSuccess: (updated) => {
      setChatInput("");
      qc.setQueryData(["strategy-draft", user?.id, updated.id], updated);
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const publishDraft = useMutation({
    mutationFn: async () => {
      if (dirty && activeDraftId) {
        await api<StrategyDraft>(
          `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}`,
          {
            method: "PUT",
            body: JSON.stringify({
              name: name.trim() || "Untitled Strategy",
              slug: slug.trim() || null,
              source_code: sourceCode,
            }),
          },
        );
      }
      return api<Strategy>(
        `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}/publish`,
        {
          method: "POST",
          body: JSON.stringify({
            slug: normalizeDraftSlug(slug || name) || undefined,
            name: name.trim() || undefined,
            is_public: isAdmin ? isPublic : false,
            allow_source_view: isAdmin && isPublic ? allowSourceView : false,
          }),
        },
      );
    },
    onSuccess: (strat) => {
      setDirty(false);
      setSlug(strat.slug ?? slug);
      void qc.invalidateQueries({ queryKey: ["strategies"] });
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
      void qc.invalidateQueries({
        queryKey: ["strategy-draft", user?.id, activeDraftId],
      });
      toast.success(`Published to Vault → ${strat.slug ?? strat.name}`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const runBacktest = useMutation({
    mutationFn: async () => {
      let targetSlug = activeDraft?.published_strategy_slug ?? "";
      let targetStrat = targetSlug
        ? strategies.find((s) => s.slug === targetSlug)
        : undefined;
      if (!targetSlug || !targetStrat || dirty) {
        const pub = await publishDraft.mutateAsync();
        targetSlug = pub.slug ?? pub.id;
        targetStrat = pub;
      }
      const configTarget = targetStrat ?? previewStrategy;
      if (configTarget) {
        const problem = configError(configTarget, previewConfig);
        if (problem) {
          throw new Error(problem);
        }
      }
      const startDate = new Date(`${btStartDate}T00:00:00.000Z`);
      const endDate = new Date(`${btEndDate}T23:59:59.000Z`);
      if (
        Number.isNaN(startDate.getTime()) ||
        Number.isNaN(endDate.getTime()) ||
        startDate >= endDate
      ) {
        throw new Error("Start date must be earlier than end date.");
      }
      const balance = Number(btInitialBalance);
      if (!Number.isFinite(balance) || balance <= 0) {
        throw new Error("Initial balance must be a positive number.");
      }
      const payload: BacktestCreateRequest = {
        strategy_id: targetSlug,
        symbol: btSymbol.trim().toUpperCase() || "BTCUSDT-LINEAR.BYBIT",
        timeframe: btTimeframe,
        start_date: startDate.toISOString(),
        end_date: endDate.toISOString(),
        initial_balance: balance,
        config: configTarget
          ? effectiveConfig(configTarget, previewConfig)
          : previewConfig,
      };
      return api<BacktestJob>("/api/v1/backtests", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    },
    onSuccess: (job) => {
      void qc.invalidateQueries({ queryKey: ["backtests"] });
      toast.success(`Backtest queued → ${job.strategy_slug}`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  async function handleLoadFromStrategy(selectedSlug: string) {
    setLoadSlug(selectedSlug);
    if (!selectedSlug) return;
    try {
      const res = await api<StrategySourceResponse>(
        `/api/v1/strategies/${encodeURIComponent(selectedSlug)}/source`,
      );
      setSourceCode(res.source_code);
      setDirty(true);
      validateCode.mutate(res.source_code);
      toast.success(`Loaded source from ${res.name}`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  }

  function handleSendChat(e: FormEvent) {
    e.preventDefault();
    if (!activeDraftId || !chatInput.trim()) return;
    sendMessage.mutate(chatInput.trim());
  }

  const draftJobs = (backtestsQuery.data?.jobs ?? []).filter((j) =>
    activeDraft?.published_strategy_slug
      ? j.strategy_slug === activeDraft.published_strategy_slug
      : false,
  );
  const lineCount = sourceCode ? sourceCode.split("\n").length : 0;

  return (
    <AppShell
      username={user?.username}
      redisOk={statusQuery.data?.redis_ok}
      onLogout={logout}
    >
      <PageIntro
        title="Strategy Builder"
        description="Draft, validate, backtest, and publish custom Nautilus strategies directly into your local Strategy Vault."
      />

      {/* Top Draft & Action Bar */}
      <Card className="mb-5 overflow-visible">
        <CardContent className="space-y-4 pt-5">
          {/* Row 1: Draft switcher (left) + Save / Validate / Publish actions (right) */}
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div className="flex flex-wrap items-end gap-2.5">
              <div className="w-64">
                <Label htmlFor="draft-select">Draft</Label>
                <SelectMenu
                  id="draft-select"
                  value={activeDraftId}
                  disabled={drafts.length === 0}
                  placeholder="No drafts yet"
                  onValueChange={(nextId) => {
                    setDirty(false);
                    setSelectedDraftId(nextId);
                  }}
                  options={drafts.map((d) => ({
                    value: d.id,
                    label: d.name,
                    description: d.published_strategy_slug
                      ? `Published · ${d.published_strategy_slug}`
                      : undefined,
                  }))}
                />
              </div>
              <Button
                type="button"
                variant="outline"
                onClick={() => createDraft.mutate()}
                disabled={createDraft.isPending}
              >
                <Plus className="h-4 w-4" />
                New Draft
              </Button>
              {activeDraft && (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  className="h-10 w-10"
                  onClick={() => deleteDraft.mutate(activeDraft.id)}
                  disabled={deleteDraft.isPending}
                  aria-label="Delete draft"
                  title="Delete draft"
                >
                  <Trash2 className="h-4 w-4 text-destructive" />
                </Button>
              )}
            </div>

            {activeDraft && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => saveDraft.mutate()}
                  disabled={saveDraft.isPending || !dirty}
                >
                  <Save className="h-4 w-4" />
                  {dirty ? "Save*" : "Saved"}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => validateCode.mutate(sourceCode)}
                  disabled={validateCode.isPending}
                >
                  {validateCode.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-4 w-4" />
                  )}
                  Validate
                </Button>
                <Button
                  type="button"
                  onClick={() => publishDraft.mutate()}
                  disabled={publishDraft.isPending}
                >
                  <Rocket className="h-4 w-4" />
                  {publishedStrategy ? "Update Published" : "Publish"}
                </Button>
              </div>
            )}
          </div>

          {/* Row 2: Draft metadata (Name, Slug) + Visibility controls */}
          {activeDraft && (
            <div className="flex flex-wrap items-end justify-between gap-4 border-t border-white/[0.06] pt-4">
              <div className="flex flex-wrap items-end gap-3">
                <div className="w-64">
                  <Label htmlFor="draft-name">Name</Label>
                  <Input
                    id="draft-name"
                    className="h-10"
                    value={name}
                    onChange={(e) => {
                      setName(e.target.value);
                      setDirty(true);
                    }}
                  />
                </div>
                <div className="w-52">
                  <Label htmlFor="draft-slug">Slug</Label>
                  <Input
                    id="draft-slug"
                    className="h-10 font-mono text-xs"
                    placeholder="ema_scalper"
                    value={slug}
                    onChange={(e) => {
                      setSlug(e.target.value);
                      setDirty(true);
                    }}
                  />
                </div>
              </div>

              <div>
                <span className="field-label mb-2 block">Visibility</span>
                {isAdmin ? (
                  <div className="flex h-10 flex-wrap items-center gap-5">
                    <Checkbox
                      checked={isPublic}
                      onCheckedChange={(checked) => {
                        setIsPublic(checked);
                        if (!checked) setAllowSourceView(false);
                      }}
                      label="Public (all users)"
                      tooltip="Makes this published strategy visible to all users so they can backtest and deploy it. Leave unchecked to keep it private to your account."
                    />
                    <Checkbox
                      checked={isPublic && allowSourceView}
                      disabled={!isPublic}
                      onCheckedChange={setAllowSourceView}
                      label="Allow source view"
                      tooltip={
                        isPublic
                          ? "Lets other users inspect and load this strategy's Python source code as a template."
                          : "Lets other users inspect and load this strategy's Python source code as a template. Enable Public (all users) first."
                      }
                      className="text-muted-foreground"
                    />
                  </div>
                ) : (
                  <div className="flex h-10 items-center">
                    <Badge variant="secondary">Private</Badge>
                  </div>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {draftsQuery.isLoading ? (
        <div className="flex items-center justify-center py-20 text-sm text-muted-foreground">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading drafts…
        </div>
      ) : !activeDraft ? (
        <Card>
          <CardHeader>
            <CardTitle>Create your first strategy draft</CardTitle>
            <CardDescription>
              Start with a working Nautilus starter template, validate AST &
              config schema, backtest locally, and publish privately or
              publicly.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button
              type="button"
              onClick={() => createDraft.mutate()}
              disabled={createDraft.isPending}
            >
              <Plus className="h-4 w-4" />
              New Strategy Draft
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[360px_1fr]">
          {/* Left Pane: Stub Chat Window (No AI) */}
          <Card className="flex h-[680px] flex-col">
            <CardHeader className="border-b border-white/[0.06] pb-3">
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <MessageSquare className="h-4 w-4 text-accent" />
                  Strategy Chat
                </CardTitle>
                <Badge variant="secondary">Stub · No AI yet</Badge>
              </div>
              <CardDescription>
                Messages persist on this draft for the upcoming AI assistant.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex min-h-0 flex-1 flex-col gap-3 pt-4">
              <div className="flex-1 space-y-3 overflow-y-auto pr-1">
                {activeDraft.messages.length === 0 ? (
                  <p className="rounded-xl border border-dashed border-white/10 p-4 text-xs text-muted-foreground">
                    Write strategy notes or prompts here. In the next phase, an
                    AI assistant will read this thread and update the code on
                    the right.
                  </p>
                ) : (
                  activeDraft.messages.map((msg) => (
                    <div
                      key={msg.id}
                      className={
                        msg.role === "user"
                          ? "ml-6 rounded-xl border border-accent/25 bg-accent/10 p-3 text-xs"
                          : "mr-6 rounded-xl border border-white/10 bg-white/[0.04] p-3 text-xs text-muted-foreground"
                      }
                    >
                      <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider opacity-70">
                        {msg.role === "user" ? user?.username || "You" : "Assistant"}
                      </div>
                      <p className="whitespace-pre-wrap leading-relaxed">
                        {msg.content}
                      </p>
                    </div>
                  ))
                )}
              </div>
              <form onSubmit={handleSendChat} className="flex gap-2 pt-2">
                <Input
                  aria-label="Draft chat message"
                  placeholder="Add a strategy note or prompt…"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                />
                <Button
                  type="submit"
                  size="sm"
                  disabled={sendMessage.isPending || !chatInput.trim()}
                  aria-label="Send message"
                >
                  <Send className="h-4 w-4" />
                </Button>
              </form>
            </CardContent>
          </Card>

          {/* Right Pane: Code Editor | Config Preview | Backtest */}
          <Card className="min-h-[680px]">
            <CardContent className="pt-5">
              <Tabs defaultValue="code">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <TabsList>
                    <TabsTrigger value="code">Code Editor</TabsTrigger>
                    <TabsTrigger value="config">Config Preview</TabsTrigger>
                    <TabsTrigger value="backtest">Backtest</TabsTrigger>
                  </TabsList>
                  <div className="flex flex-wrap items-center gap-2">
                    {validation &&
                      (validation.valid ? (
                        <Badge
                          variant="running"
                          role="status"
                          className="gap-1.5"
                          title={
                            validation.class_name
                              ? `${validation.class_name} (${validation.config_class})`
                              : "Valid Nautilus strategy"
                          }
                        >
                          <CheckCircle2
                            className="h-3.5 w-3.5"
                            aria-hidden="true"
                          />
                          Valid
                        </Badge>
                      ) : (
                        <Badge
                          variant="destructive"
                          role="alert"
                          className="gap-1.5"
                        >
                          <ShieldAlert
                            className="h-3.5 w-3.5"
                            aria-hidden="true"
                          />
                          Invalid
                        </Badge>
                      ))}
                    {publishedStrategy && (
                      <Badge variant="running">
                        Published · {publishedStrategy.slug} v
                        {publishedStrategy.version ?? 1}
                      </Badge>
                    )}
                  </div>
                </div>

                <TabsContent value="code" className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <Label htmlFor="load-strategy-select" className="mb-0">
                        Load template
                      </Label>
                      <SelectMenu
                        id="load-strategy-select"
                        className="w-60"
                        value={loadSlug}
                        placeholder="Choose strategy…"
                        onValueChange={(next) => void handleLoadFromStrategy(next)}
                        options={loadableStrategies.map((s) => ({
                          value: s.slug ?? s.id,
                          label: s.name,
                          description: s.slug ?? s.id,
                        }))}
                      />
                    </div>
                    <span className="font-mono text-xs text-muted-foreground">
                      {lineCount} lines · {new Blob([sourceCode]).size} bytes
                    </span>
                  </div>

                  <div className="overflow-hidden rounded-xl border border-white/10">
                    <CodeMirror
                      id="strategy-source-editor"
                      aria-label="Strategy Python Source"
                      value={sourceCode}
                      height="460px"
                      theme={oneDark}
                      extensions={[python()]}
                      basicSetup={{
                        lineNumbers: true,
                        highlightActiveLineGutter: true,
                        foldGutter: true,
                        indentOnInput: true,
                        bracketMatching: true,
                        closeBrackets: true,
                        autocompletion: true,
                      }}
                      className="text-xs"
                      onChange={(value) => {
                        setSourceCode(value);
                        setDirty(true);
                      }}
                    />
                  </div>

                  {validation && !validation.valid && (
                    <div
                      role="alert"
                      className="rounded-xl border border-destructive/30 bg-destructive/10 p-3 text-xs"
                    >
                      <div className="space-y-1.5 text-destructive">
                        <div className="flex items-center gap-2 font-semibold">
                          <ShieldAlert className="h-4 w-4 shrink-0" />
                          Validation failed
                        </div>
                        <ul className="list-disc space-y-1 pl-5">
                          {validation.errors.map((err, idx) => (
                            <li key={`${err.code}-${idx}`}>
                              {err.line ? `Line ${err.line}: ` : ""}
                              {err.message}{" "}
                              <span className="opacity-70">({err.code})</span>
                            </li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  )}
                </TabsContent>

                <TabsContent value="config" className="space-y-4">
                  {previewStrategy ? (
                    <>
                      <p className="text-xs text-muted-foreground">
                        Auto-generated from{" "}
                        <code className="font-mono">
                          {validation?.config_class}
                        </code>{" "}
                        via AST discovery. Values edited here are used in the
                        Backtest tab.
                      </p>
                      <StrategyConfigEditor
                        strategy={previewStrategy}
                        value={previewConfig}
                        onChange={setPreviewConfig}
                      />
                    </>
                  ) : (
                    <div className="rounded-xl border border-dashed border-white/15 p-6 text-sm text-muted-foreground">
                      Click <strong>Validate</strong> on a valid strategy first
                      to preview its generated config parameters.
                    </div>
                  )}
                </TabsContent>

                <TabsContent value="backtest" className="space-y-5">
                  <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
                    <div className="lg:col-span-2">
                      <Label htmlFor="builder-bt-symbol">Symbol</Label>
                      <Input
                        id="builder-bt-symbol"
                        value={btSymbol}
                        onChange={(e) => setBtSymbol(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="builder-bt-timeframe">Timeframe</Label>
                      <SelectMenu
                        id="builder-bt-timeframe"
                        value={btTimeframe}
                        onValueChange={setBtTimeframe}
                        options={TIMEFRAME_OPTIONS.map((tf) => ({
                          value: tf,
                          label: tf,
                        }))}
                      />
                    </div>
                    <div>
                      <Label htmlFor="builder-bt-start">Start</Label>
                      <Input
                        id="builder-bt-start"
                        type="date"
                        value={btStartDate}
                        onChange={(e) => setBtStartDate(e.target.value)}
                      />
                    </div>
                    <div>
                      <Label htmlFor="builder-bt-end">End</Label>
                      <Input
                        id="builder-bt-end"
                        type="date"
                        value={btEndDate}
                        onChange={(e) => setBtEndDate(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap items-end justify-between gap-3">
                    <div>
                      <Label htmlFor="builder-bt-balance">Initial Balance</Label>
                      <Input
                        id="builder-bt-balance"
                        type="number"
                        min={1}
                        step="any"
                        className="w-40"
                        value={btInitialBalance}
                        onChange={(e) => setBtInitialBalance(e.target.value)}
                      />
                    </div>
                    <Button
                      type="button"
                      onClick={() => runBacktest.mutate()}
                      disabled={runBacktest.isPending || publishDraft.isPending}
                    >
                      {runBacktest.isPending ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Play className="h-4 w-4" />
                      )}
                      {!publishedStrategy || dirty
                        ? "Publish & Run Backtest"
                        : "Run Backtest"}
                    </Button>
                  </div>

                  <div className="space-y-2 border-t border-white/[0.06] pt-4">
                    <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                      <FlaskConical className="h-3.5 w-3.5" />
                      Recent Draft Backtests
                    </div>
                    {draftJobs.length === 0 ? (
                      <p className="text-xs text-muted-foreground">
                        No backtest runs for this published strategy yet.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {draftJobs.slice(0, 8).map((job) => (
                          <div
                            key={job.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.02] px-3 py-2 text-xs"
                          >
                            <div className="flex items-center gap-2">
                              <BacktestStatusBadge status={job.status} />
                              <span className="font-mono">{job.symbol}</span>
                              <span className="text-muted-foreground">
                                {job.timeframe}
                              </span>
                              {job.error_message && (
                                <span className="max-w-md truncate text-destructive">
                                  {job.error_message}
                                </span>
                              )}
                            </div>
                            <Link
                              to={`/backtests/${job.id}`}
                              className="text-accent hover:underline"
                            >
                              View report
                            </Link>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </TabsContent>
              </Tabs>
            </CardContent>
          </Card>
        </div>
      )}
    </AppShell>
  );
}
