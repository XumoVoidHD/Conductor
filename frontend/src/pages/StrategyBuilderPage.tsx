import { useEffect, useState, type FormEvent } from "react";
import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import CodeMirror from "@uiw/react-codemirror";
import { python } from "@codemirror/lang-python";
import { oneDark } from "@codemirror/theme-one-dark";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  FlaskConical,
  Globe,
  Loader2,
  Lock,
  MessageSquare,
  MoreHorizontal,
  Pencil,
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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
  buildStrategyScaffold,
  defaultBacktestRange,
  normalizeDraftSlug,
  withBacktestMarketDefaults,
} from "@/lib/builder";
import { fetchAllStrategies } from "@/lib/settings-data";
import { configError, effectiveConfig } from "@/lib/strategy-config";
import { cn } from "@/lib/utils";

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

  const [newDialogOpen, setNewDialogOpen] = useState(false);
  const [newStrategyName, setNewStrategyName] = useState("");
  const [publishDialogOpen, setPublishDialogOpen] = useState(false);
  const [renameDialogOpen, setRenameDialogOpen] = useState(false);
  const [renameValue, setRenameValue] = useState("");
  const [loadingExisting, setLoadingExisting] = useState(false);
  const [readonlyView, setReadonlyView] = useState<{
    slug: string;
    name: string;
    version: number;
    sourceCode: string;
    strategy: Strategy | null;
  } | null>(null);

  const [btSymbol, setBtSymbol] = useState("BTCUSDT.EXTERNAL");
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
      Boolean(s.allow_source_view) ||
      Boolean(s.is_readonly),
  );

  const publishedStrategy = activeDraft?.published_strategy_slug
    ? strategies.find((s) => s.slug === activeDraft.published_strategy_slug)
    : undefined;

  const previewStrategy = buildPreviewStrategy(
    slug || activeDraft?.published_strategy_slug || name,
    validation,
  );

  const createDraft = useMutation({
    mutationFn: (payload: {
      name: string;
      slug?: string | null;
      source_code?: string;
    }) =>
      api<StrategyDraft>("/api/v1/strategy-drafts", {
        method: "POST",
        body: JSON.stringify(payload),
      }),
    onSuccess: (created) => {
      setSelectedDraftId(created.id);
      setName(created.name);
      setSlug(created.slug ?? "");
      setSourceCode(created.source_code);
      setValidation(created.validation ?? null);
      setPreviewConfig({});
      setDirty(false);
      setReadonlyView(null);
      setNewDialogOpen(false);
      setNewStrategyName("");
      void qc.invalidateQueries({ queryKey: ["strategy-drafts"] });
      toast.success(`Opened "${created.name}"`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const saveDraft = useMutation({
    mutationFn: (override?: { name?: string; slug?: string | null }) =>
      api<StrategyDraft>(
        `/api/v1/strategy-drafts/${encodeURIComponent(activeDraftId)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            name: (override?.name ?? name).trim() || "Untitled Strategy",
            slug: (override?.slug ?? slug).trim() || null,
            source_code: sourceCode,
          }),
        },
      ),
    onSuccess: (updated) => {
      setName(updated.name);
      setSlug(updated.slug ?? "");
      setDirty(false);
      setRenameDialogOpen(false);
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
      setPublishDialogOpen(false);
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
      const resolvedPreviewConfig = configTarget
        ? withBacktestMarketDefaults(
            configTarget,
            previewConfig,
            btSymbol,
            btTimeframe,
          )
        : previewConfig;
      if (configTarget) {
        const problem = configError(configTarget, resolvedPreviewConfig);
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
        symbol: btSymbol.trim().toUpperCase() || "BTCUSDT.EXTERNAL",
        timeframe: btTimeframe,
        start_date: startDate.toISOString(),
        end_date: endDate.toISOString(),
        initial_balance: balance,
        config: configTarget
          ? effectiveConfig(configTarget, resolvedPreviewConfig)
          : resolvedPreviewConfig,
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

  const newScaffold = buildStrategyScaffold(newStrategyName);

  function handleCreateNewStrategy(e: FormEvent) {
    e.preventDefault();
    if (!newScaffold) return;
    createDraft.mutate({
      name: newScaffold.name,
      slug: newScaffold.slug,
      source_code: newScaffold.sourceCode,
    });
  }

  function handleRenameSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = renameValue.trim();
    if (!trimmed || !activeDraftId) return;
    saveDraft.mutate({
      name: trimmed,
      slug: slug || normalizeDraftSlug(trimmed),
    });
  }

  function handleOpenPublishDialog() {
    if (!slug.trim() && name.trim()) {
      setSlug(normalizeDraftSlug(name));
    }
    setPublishDialogOpen(true);
  }

  async function handleSelectExisting(selectionValue: string) {
    if (selectionValue.startsWith("draft:")) {
      const id = selectionValue.slice("draft:".length);
      setReadonlyView(null);
      setDirty(false);
      setSelectedDraftId(id);
      return;
    }
    if (selectionValue.startsWith("strategy:")) {
      const targetSlug = selectionValue.slice("strategy:".length);
      const matchedStrategy =
        loadableStrategies.find((s) => (s.slug ?? s.id) === targetSlug) ?? null;
      const isReadonlyStrategy = Boolean(
        matchedStrategy?.is_readonly ||
          matchedStrategy?.source_url === "local://strategies",
      );

      if (!isReadonlyStrategy) {
        const existingDraft = drafts.find(
          (d) =>
            d.published_strategy_slug === targetSlug || d.slug === targetSlug,
        );
        if (existingDraft) {
          setReadonlyView(null);
          setDirty(false);
          setSelectedDraftId(existingDraft.id);
          return;
        }
      }

      setLoadingExisting(true);
      try {
        const res = await api<StrategySourceResponse>(
          `/api/v1/strategies/${encodeURIComponent(targetSlug)}/source`,
        );
        if (res.is_readonly || !res.can_edit || isReadonlyStrategy) {
          setReadonlyView({
            slug: res.slug,
            name: res.name,
            version: res.version,
            sourceCode: res.source_code,
            strategy: matchedStrategy,
          });
          setDirty(false);
          return;
        }
        createDraft.mutate({
          name: res.name,
          slug: res.slug,
          source_code: res.source_code,
        });
      } catch (err) {
        toast.error((err as Error).message);
      } finally {
        setLoadingExisting(false);
      }
    }
  }

  const existingOptions = [
    ...drafts.map((d) => ({
      value: `draft:${d.id}`,
      label: d.name,
      description: d.published_strategy_slug
        ? `Draft · Published as ${d.published_strategy_slug}`
        : "Draft",
    })),
    ...loadableStrategies
      .filter(
        (s) =>
          Boolean(s.is_readonly || s.source_url === "local://strategies") ||
          !drafts.some(
            (d) =>
              d.published_strategy_slug === (s.slug ?? s.id) ||
              d.slug === (s.slug ?? s.id),
          ),
      )
      .map((s) => {
        const ro = Boolean(
          s.is_readonly || s.source_url === "local://strategies",
        );
        return {
          value: `strategy:${s.slug ?? s.id}`,
          label: s.name,
          description: ro
            ? `Default · Read-only`
            : `Pre-existing · ${s.slug ?? s.id}`,
        };
      }),
  ];

  const isViewingReadonly = readonlyView !== null;
  const displayedCode = isViewingReadonly ? readonlyView.sourceCode : sourceCode;
  const displayedFilename =
    (isViewingReadonly
      ? readonlyView.slug
      : slug || normalizeDraftSlug(name) || "strategy") + ".py";
  const displayedLineCount = displayedCode
    ? displayedCode.split("\n").length
    : 0;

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

  return (
    <AppShell
      username={user?.username}
      redisOk={statusQuery.data?.redis_ok}
      onLogout={logout}
    >
      <PageIntro
        title="Strategy Builder"
        description="Draft, validate, backtest, and publish custom Nautilus strategies into your Strategy Vault."
      />

      {/* Single-Row Workspace Bar */}
      <Card className="mb-5">
        <CardContent className="flex flex-wrap items-center justify-between gap-3 py-3.5">
          {/* Left: Select / edit pre-existing strategy + Create new strategy */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-full min-w-0 sm:w-72">
              <SelectMenu
                id="strategy-selector"
                ariaLabel="Select or edit existing strategy"
                value={
                  isViewingReadonly
                    ? `strategy:${readonlyView.slug}`
                    : activeDraftId
                      ? `draft:${activeDraftId}`
                      : ""
                }
                disabled={existingOptions.length === 0 || loadingExisting}
                placeholder={
                  loadingExisting
                    ? "Loading strategy…"
                    : "Select existing strategy…"
                }
                onValueChange={(next) => void handleSelectExisting(next)}
                options={existingOptions}
              />
            </div>

            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setNewStrategyName("");
                setNewDialogOpen(true);
              }}
              disabled={createDraft.isPending}
            >
              <Plus className="h-4 w-4" />
              New Strategy
            </Button>

            {activeDraft && !isViewingReadonly && (
              <DropdownMenu.Root modal={false}>
                <DropdownMenu.Trigger asChild>
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    className="h-10 w-10"
                    aria-label="Draft options"
                    title="Draft options"
                  >
                    <MoreHorizontal className="h-4 w-4" />
                  </Button>
                </DropdownMenu.Trigger>
                <DropdownMenu.Portal>
                  <DropdownMenu.Content
                    align="start"
                    sideOffset={6}
                    className="z-50 min-w-44 rounded-xl border border-border bg-surface-elevated p-1.5 text-foreground shadow-2xl"
                  >
                    <DropdownMenu.Item
                      onSelect={() => {
                        setRenameValue(name);
                        requestAnimationFrame(() => setRenameDialogOpen(true));
                      }}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium outline-none transition-colors hover:bg-muted/40 focus:bg-muted/40"
                    >
                      <Pencil className="h-3.5 w-3.5 text-muted-foreground" />
                      Rename draft
                    </DropdownMenu.Item>
                    <DropdownMenu.Separator className="my-1 h-px bg-muted/40" />
                    <DropdownMenu.Item
                      disabled={deleteDraft.isPending}
                      onSelect={() => deleteDraft.mutate(activeDraft.id)}
                      className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-xs font-medium text-destructive outline-none transition-colors hover:bg-destructive/15 focus:bg-destructive/15"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                      Delete draft
                    </DropdownMenu.Item>
                  </DropdownMenu.Content>
                </DropdownMenu.Portal>
              </DropdownMenu.Root>
            )}
          </div>

          {/* Right: Read-only badge OR Save / Validate / Publish */}
          {isViewingReadonly ? (
            <Badge variant="secondary" className="gap-1.5 px-3 py-1.5">
              <Lock className="h-3.5 w-3.5 text-muted-foreground" />
              Default · Read-only
            </Badge>
          ) : (
            activeDraft && (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant={dirty ? "secondary" : "ghost"}
                  onClick={() => saveDraft.mutate(undefined)}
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
                  onClick={handleOpenPublishDialog}
                  disabled={publishDraft.isPending}
                >
                  <Rocket className="h-4 w-4" />
                  {publishedStrategy ? "Update Published" : "Publish"}
                </Button>
              </div>
            )
          )}
        </CardContent>
      </Card>

      {draftsQuery.isLoading ? (
        <div className="flex items-center justify-center py-20 text-sm text-muted-foreground">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          Loading drafts…
        </div>
      ) : !activeDraft && !isViewingReadonly ? (
        <Card>
          <CardHeader>
            <CardTitle>Start building a strategy</CardTitle>
            <CardDescription>
              Create a fresh Nautilus strategy scaffold from a name, or pick a
              pre-existing strategy to edit.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-3">
            <Button
              type="button"
              onClick={() => {
                setNewStrategyName("");
                setNewDialogOpen(true);
              }}
              disabled={createDraft.isPending}
            >
              <Plus className="h-4 w-4" />
              New Strategy
            </Button>
            {existingOptions.length > 0 && (
              <div className="w-full min-w-0 sm:w-72">
                <SelectMenu
                  value=""
                  placeholder="Or edit pre-existing strategy…"
                  onValueChange={(next) => void handleSelectExisting(next)}
                  options={existingOptions}
                />
              </div>
            )}
          </CardContent>
        </Card>
      ) : (
        <div className="grid items-start gap-5 xl:grid-cols-[280px_minmax(0,1fr)] 2xl:grid-cols-[320px_minmax(0,1fr)]">
          {/* Left Pane: Stub Chat Window (No AI) */}
          <Card className="order-2 flex h-[360px] min-w-0 flex-col xl:sticky xl:top-24 xl:order-1 xl:h-[680px]">
            <CardHeader className="border-b border-border pb-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <CardTitle className="flex items-center gap-2 text-base">
                  <MessageSquare className="h-4 w-4 text-accent" />
                  Strategy chat
                </CardTitle>
                <Badge variant="secondary">Stub · No AI yet</Badge>
              </div>
              <CardDescription>
                Messages persist on this draft for the upcoming AI assistant.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex min-h-0 flex-1 flex-col gap-3 pt-4">
              {isViewingReadonly ? (
                <div className="flex flex-1 flex-col items-center justify-center rounded-xl border border-dashed border-border p-6 text-center text-xs text-muted-foreground">
                  <Lock className="mb-2 h-5 w-5 text-muted-foreground/70" />
                  <p className="font-medium text-foreground">
                    Default strategy (read-only)
                  </p>
                  <p className="mt-1.5 leading-relaxed">
                    You can inspect the Python source code on the right, but
                    built-in strategies cannot be edited or re-published.
                  </p>
                </div>
              ) : (
                <>
                  <div className="flex-1 space-y-3 overflow-y-auto pr-1">
                    {!activeDraft || activeDraft.messages.length === 0 ? (
                      <p className="rounded-xl border border-dashed border-border p-4 text-xs text-muted-foreground">
                        Write strategy notes or prompts here. In the next phase,
                        an AI assistant will read this thread and update the
                        code on the right.
                      </p>
                    ) : (
                      activeDraft.messages.map((msg) => (
                        <div
                          key={msg.id}
                          className={
                            msg.role === "user"
                              ? "ml-6 rounded-xl border border-accent/25 bg-accent/10 p-3 text-xs"
                              : "mr-6 rounded-xl border border-border bg-muted/40 p-3 text-xs text-muted-foreground"
                          }
                        >
                          <div className="mb-1 text-[11px] font-medium opacity-70">
                            {msg.role === "user"
                              ? user?.username || "You"
                              : "Assistant"}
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
                      size="icon"
                      className="h-11 w-11 shrink-0"
                      disabled={sendMessage.isPending || !chatInput.trim()}
                      aria-label="Send message"
                    >
                      <Send className="h-4 w-4" />
                    </Button>
                  </form>
                </>
              )}
            </CardContent>
          </Card>

          {/* Right Pane: Code Editor | Config Preview | Backtest */}
          <Card className="code-workspace order-1 min-w-0 xl:order-2 xl:min-h-[680px]">
            <CardContent className="pt-5">
              <Tabs defaultValue="code">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <TabsList>
                    <TabsTrigger value="code">Code Editor</TabsTrigger>
                    <TabsTrigger value="config">Config Preview</TabsTrigger>
                    <TabsTrigger value="backtest">Backtest</TabsTrigger>
                  </TabsList>
                  <div className="flex flex-wrap items-center gap-2">
                    {isViewingReadonly ? (
                      <Badge variant="secondary" className="gap-1.5">
                        <Lock className="h-3 w-3" aria-hidden="true" />
                        Read-only
                      </Badge>
                    ) : (
                      <>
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
                      </>
                    )}
                  </div>
                </div>

                <TabsContent value="code" className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <span className="font-mono text-xs text-muted-foreground">
                      {displayedFilename}
                    </span>
                    <span className="font-mono text-xs text-muted-foreground">
                      {displayedLineCount} lines ·{" "}
                      {new Blob([displayedCode]).size} bytes
                    </span>
                  </div>

                  <div className="overflow-hidden rounded-xl border border-border">
                    <CodeMirror
                      onCreateEditor={(view) => {
                        view.contentDOM.setAttribute("aria-label", "Strategy Python source code");
                        view.scrollDOM.tabIndex = 0;
                        view.scrollDOM.setAttribute("role", "region");
                        view.scrollDOM.setAttribute("aria-label", "Scrollable strategy source");
                      }}
                      id="strategy-source-editor"
                      value={displayedCode}
                      height="460px"
                      theme={oneDark}
                      readOnly={isViewingReadonly}
                      editable={!isViewingReadonly}
                      extensions={[python()]}
                      basicSetup={{
                        lineNumbers: true,
                        highlightActiveLineGutter: !isViewingReadonly,
                        foldGutter: true,
                        indentOnInput: !isViewingReadonly,
                        bracketMatching: true,
                        closeBrackets: !isViewingReadonly,
                        autocompletion: !isViewingReadonly,
                      }}
                      className="text-xs"
                      onChange={(value) => {
                        if (isViewingReadonly) return;
                        setSourceCode(value);
                        setDirty(true);
                      }}
                    />
                  </div>

                  {!isViewingReadonly && validation && !validation.valid && (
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
                  {isViewingReadonly && readonlyView.strategy ? (
                    <>
                      <p className="text-xs text-muted-foreground">
                        Configuration schema for built-in strategy{" "}
                        <code className="font-mono">{readonlyView.slug}</code>{" "}
                        (read-only preview).
                      </p>
                      <StrategyConfigEditor
                        strategy={readonlyView.strategy}
                        value={previewConfig}
                        onChange={setPreviewConfig}
                      />
                    </>
                  ) : previewStrategy ? (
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
                        value={withBacktestMarketDefaults(
                          previewStrategy,
                          previewConfig,
                          btSymbol,
                          btTimeframe,
                        )}
                        onChange={setPreviewConfig}
                      />
                    </>
                  ) : (
                    <div className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">
                      Click <strong>Validate</strong> on a valid strategy first
                      to preview its generated config parameters.
                    </div>
                  )}
                </TabsContent>

                <TabsContent value="backtest" className="space-y-5">
                  {isViewingReadonly ? (
                    <div className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">
                      Built-in default strategies cannot be published from the
                      Builder. Run backtests for{" "}
                      <code className="font-mono text-foreground">
                        {readonlyView.slug}
                      </code>{" "}
                      directly from the{" "}
                      <Link
                        to="/backtests"
                        className="font-medium text-accent hover:underline"
                      >
                        Backtests
                      </Link>{" "}
                      page.
                    </div>
                  ) : (
                    <>
                      <div className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-5">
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

                  <div className="space-y-2 border-t border-border pt-4">
                    <div className="flex items-center gap-2 text-xs font-mediumr text-muted-foreground">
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
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs"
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
                    </>
                  )}
                </TabsContent>
              </Tabs>
            </CardContent>
          </Card>
        </div>
      )}

      {/* New Strategy Dialog */}
      <Dialog open={newDialogOpen} onOpenChange={setNewDialogOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>New Strategy</DialogTitle>
            <DialogDescription>
              Name your strategy first. Conductor will generate a clean config
              and strategy class scaffold with an empty{" "}
              <code className="font-mono text-xs">on_start</code> hook.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleCreateNewStrategy} className="space-y-5 p-6">
            <div>
              <Label htmlFor="new-strategy-name">Strategy Name</Label>
              <Input
                id="new-strategy-name"
                autoFocus
                required
                maxLength={128}
                placeholder="e.g. EMA Scalper"
                value={newStrategyName}
                onChange={(e) => setNewStrategyName(e.target.value)}
              />
            </div>

            {newScaffold && (
              <div className="rounded-xl border border-border bg-muted/40 p-4 text-xs">
                <p className="field-label mb-2.5">Generated scaffold</p>
                <dl className="grid grid-cols-2 gap-y-2 font-mono text-[11px]">
                  <dt className="text-muted-foreground">Config class</dt>
                  <dd className="text-foreground">
                    {newScaffold.configClassName}
                  </dd>
                  <dt className="text-muted-foreground">Strategy class</dt>
                  <dd className="text-foreground">
                    {newScaffold.strategyClassName}
                  </dd>
                  <dt className="text-muted-foreground">Slug</dt>
                  <dd className="text-accent">{newScaffold.slug}</dd>
                </dl>
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-border pt-4">
              <Button
                type="button"
                variant="outline"
                onClick={() => setNewDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={!newScaffold || createDraft.isPending}
              >
                {createDraft.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Plus className="h-4 w-4" />
                )}
                Create Strategy
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Publish Strategy Dialog */}
      <Dialog open={publishDialogOpen} onOpenChange={setPublishDialogOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>
              {publishedStrategy
                ? "Update Published Strategy"
                : "Publish to Strategy Vault"}
            </DialogTitle>
            <DialogDescription>
              Confirm strategy identity and visibility before publishing.
            </DialogDescription>
          </DialogHeader>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              publishDraft.mutate();
            }}
            className="space-y-5 p-6"
          >
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <Label htmlFor="publish-name">Strategy Name</Label>
                <Input
                  id="publish-name"
                  required
                  value={name}
                  onChange={(e) => {
                    setName(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>
              <div>
                <Label htmlFor="publish-slug">Slug</Label>
                <Input
                  id="publish-slug"
                  className="font-mono text-xs"
                  placeholder="ema_scalper"
                  value={slug}
                  onChange={(e) => {
                    setSlug(e.target.value);
                    setDirty(true);
                  }}
                />
              </div>
            </div>

            {isAdmin ? (
              <div className="space-y-3">
                <span className="field-label block">Visibility</span>
                <div className="grid gap-3 sm:grid-cols-2">
                  <button
                    type="button"
                    onClick={() => {
                      setIsPublic(false);
                      setAllowSourceView(false);
                    }}
                    className={cn(
                      "rounded-xl border p-3.5 text-left transition-all cursor-pointer",
                      !isPublic
                        ? "border-accent/50 bg-accent/10"
                        : "border-border bg-muted/40 hover:border-border",
                    )}
                  >
                    <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                      <Lock className="h-3.5 w-3.5 text-accent" />
                      Private
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Only visible to your account for backtests and
                      deployments.
                    </p>
                  </button>
                  <button
                    type="button"
                    onClick={() => setIsPublic(true)}
                    className={cn(
                      "rounded-xl border p-3.5 text-left transition-all cursor-pointer",
                      isPublic
                        ? "border-accent/50 bg-accent/10"
                        : "border-border bg-muted/40 hover:border-border",
                    )}
                  >
                    <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                      <Globe className="h-3.5 w-3.5 text-accent" />
                      Public (all users)
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Anyone can backtest and deploy this strategy from the
                      Vault.
                    </p>
                  </button>
                </div>

                <div className="rounded-xl border border-border bg-muted/40 p-3.5">
                  <Checkbox
                    checked={isPublic && allowSourceView}
                    disabled={!isPublic}
                    onCheckedChange={setAllowSourceView}
                    label="Allow source code view"
                    tooltip={
                      isPublic
                        ? "Lets other users inspect and load this Python file as a template."
                        : "Enable Public (all users) first to let others view the source code."
                    }
                  />
                  <p className="mt-1 pl-7 text-xs text-muted-foreground">
                    Lets other users inspect and load this Python file into
                    their Builder.
                  </p>
                </div>
              </div>
            ) : (
              <div className="flex items-center gap-2 rounded-xl border border-border bg-muted/40 px-3.5 py-3 text-xs text-muted-foreground">
                <Lock className="h-3.5 w-3.5 shrink-0 text-accent" />
                This strategy will be published privately to your account.
              </div>
            )}

            <div className="flex justify-end gap-2 border-t border-border pt-4">
              <Button
                type="button"
                variant="outline"
                onClick={() => setPublishDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button type="submit" disabled={publishDraft.isPending}>
                {publishDraft.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Rocket className="h-4 w-4" />
                )}
                {publishedStrategy ? "Update Published" : "Publish Strategy"}
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>

      {/* Rename Draft Dialog */}
      <Dialog open={renameDialogOpen} onOpenChange={setRenameDialogOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Rename Draft</DialogTitle>
            <DialogDescription>
              Update the display name for this strategy draft.
            </DialogDescription>
          </DialogHeader>
          <form onSubmit={handleRenameSubmit} className="space-y-4 p-6">
            <div>
              <Label htmlFor="rename-draft-input">Strategy Name</Label>
              <Input
                id="rename-draft-input"
                autoFocus
                required
                maxLength={128}
                value={renameValue}
                onChange={(e) => setRenameValue(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2 border-t border-border pt-4">
              <Button
                type="button"
                variant="outline"
                onClick={() => setRenameDialogOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={!renameValue.trim() || saveDraft.isPending}
              >
                Save Name
              </Button>
            </div>
          </form>
        </DialogContent>
      </Dialog>
    </AppShell>
  );
}
