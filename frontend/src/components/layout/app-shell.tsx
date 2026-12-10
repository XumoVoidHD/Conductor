import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import {
  Activity,
  AudioLines,
  ChevronRight,
  Code2,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  Server,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  UserRound,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";

export type DashboardSection =
  "overview" | "nodes" | "backtests" | "trades" | "builder";

export function getDashboardSection(pathname: string): DashboardSection | null {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  switch (normalized) {
    case "/":
    case "/overview":
      return "overview";
    case "/strategies":
    case "/nodes":
      return "nodes";
    case "/backtests":
      return "backtests";
    case "/trades":
      return "trades";
    case "/builder":
      return "builder";
    default:
      return null;
  }
}

const NAV_ITEMS = [
  { id: "overview", to: "/", label: "Overview", icon: LayoutDashboard },
  { id: "nodes", to: "/nodes", label: "Deployments", icon: Server },
  { id: "builder", to: "/builder", label: "Strategy builder", icon: Code2 },
  { id: "backtests", to: "/backtests", label: "Backtests", icon: History },
  { id: "trades", to: "/trades", label: "Trading activity", icon: Activity },
] as const;

const SETTINGS_ITEMS = [
  {
    to: "/settings/strategies",
    label: "Strategy presets",
    icon: SlidersHorizontal,
  },
  { to: "/settings/brokers", label: "Broker vault", icon: ShieldCheck },
  { to: "/settings/user", label: "Account settings", icon: Settings2 },
];

function Brand() {
  return (
    <Link
      to="/"
      className="flex w-fit items-center gap-2.5 rounded-md"
      aria-label="Conductor home"
    >
      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-accent text-accent-foreground">
        <AudioLines className="h-5 w-5" strokeWidth={2} aria-hidden="true" />
      </span>
      <span className="brand-mark">Conductor</span>
    </Link>
  );
}

interface AppShellProps {
  username?: string;
  redisOk?: boolean;
  children: ReactNode;
  actions?: ReactNode;
  onLogout: () => void;
}

export function AppShell({
  username,
  redisOk,
  children,
  actions,
  onLogout,
}: AppShellProps) {
  const { pathname } = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  const activeSection = pathname.startsWith("/backtests/")
    ? "backtests"
    : getDashboardSection(normalizedPath);
  const currentLabel =
    SETTINGS_ITEMS.find((item) => item.to === normalizedPath)?.label ??
    NAV_ITEMS.find((item) => item.id === activeSection)?.label ??
    "Workspace";
  const pingQuery = useQuery({
    queryKey: ["backend-ping"],
    queryFn: async () => {
      const start = performance.now();
      const res = await fetch("/api/v1/health/live", {
        method: "GET",
        cache: "no-store",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      await res.text();
      return Math.max(1, Math.round(performance.now() - start));
    },
    refetchInterval: 5000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const latency = pingQuery.data;
  const isOffline = pingQuery.isError;
  const isDegraded = !isOffline && redisOk === false;
  const pingVariant = isOffline
    ? "destructive"
    : isDegraded
      ? "pending"
      : latency == null
        ? "secondary"
        : latency < 150
          ? "running"
          : latency < 400
            ? "pending"
            : "destructive";
  const pingLabel = isOffline
    ? "Offline"
    : isDegraded
      ? "Degraded"
      : latency == null
        ? "Connecting"
        : "Connected";

  function navigation() {
    return (
      <>
        <div className="border-b border-border/50 px-5 py-6">
          <Brand />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-3 py-6">
          <p className="mb-3 px-3 text-xs font-medium text-muted-foreground">
            Workspace
          </p>
          <nav aria-label="Workspace" className="space-y-1">
            {NAV_ITEMS.map(({ id, to, label, icon: Icon }) => (
              <Link
                key={id}
                to={to}
                aria-current={activeSection === id ? "page" : undefined}
                className="workspace-link"
                onClick={() => setMobileOpen(false)}
              >
                <Icon aria-hidden="true" />
                <span>{label}</span>
              </Link>
            ))}
          </nav>
          <p className="mb-3 mt-9 px-3 text-xs font-medium text-muted-foreground">
            Manage
          </p>
          <nav aria-label="Management" className="space-y-1">
            {SETTINGS_ITEMS.map(({ to, label, icon: Icon }) => (
              <Link
                key={to}
                to={to}
                aria-current={normalizedPath === to ? "page" : undefined}
                className="workspace-link"
                onClick={() => setMobileOpen(false)}
              >
                <Icon aria-hidden="true" />
                <span>{label}</span>
              </Link>
            ))}
          </nav>
        </div>
        <div className="mx-3 mb-3 border-t border-border/60 pt-4">
          <div className="flex items-center gap-2.5 rounded-lg px-3 py-2">
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-border bg-muted/50 text-muted-foreground">
              <UserRound className="h-4 w-4" aria-hidden="true" />
            </span>
            <Link
              to="/settings/user"
              className="min-w-0 flex-1 rounded-sm"
              onClick={() => setMobileOpen(false)}
            >
              <span className="block truncate text-xs font-medium text-foreground">
                {username || "Your account"}
              </span>
              <span className="block text-[11px] text-muted-foreground">
                Account settings
              </span>
            </Link>
            <Button
              variant="ghost"
              size="icon"
              onClick={onLogout}
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </>
    );
  }

  return (
    <div className="min-h-screen">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 z-40 hidden w-[232px] flex-col border-r border-border/60 bg-surface lg:flex">
        {navigation()}
      </aside>
      <div className="min-w-0 lg:pl-[232px]">
        <header className="sticky top-0 z-30 border-b border-border/60 bg-background">
          <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-7 lg:px-8">
            <div className="flex min-w-0 items-center gap-3">
              <Dialog open={mobileOpen} onOpenChange={setMobileOpen}>
                <DialogTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon"
                    className="lg:hidden"
                    aria-label="Open navigation"
                  >
                    <Menu className="h-5 w-5" />
                  </Button>
                </DialogTrigger>
                <DialogContent className="left-0 top-0 h-dvh max-h-dvh w-[min(300px,calc(100%_-_3rem))] max-w-none translate-x-0 translate-y-0 rounded-none border-y-0 border-l-0 bg-surface data-[state=open]:animate-none">
                  <DialogTitle className="sr-only">Navigation</DialogTitle>
                  <DialogDescription className="sr-only">
                    Navigate your Conductor workspace and account.
                  </DialogDescription>
                  <div className="flex min-h-0 flex-1 flex-col">
                    {navigation()}
                  </div>
                </DialogContent>
              </Dialog>
              <span className="hidden text-xs text-muted-foreground sm:inline">
                Workspace
              </span>
              <ChevronRight
                className="hidden h-3.5 w-3.5 text-muted-foreground/60 sm:block"
                aria-hidden="true"
              />
              <span className="truncate text-[13px] font-medium">
                {currentLabel}
              </span>
              {pathname.startsWith("/backtests/") && (
                <>
                  <ChevronRight
                    className="h-3.5 w-3.5 shrink-0 text-muted-foreground/60"
                    aria-hidden="true"
                  />
                  <span className="truncate text-xs text-muted-foreground">
                    Results
                  </span>
                </>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-3">
              {actions}
              <button
                type="button"
                onClick={() => void pingQuery.refetch()}
                className="flex shrink-0 cursor-pointer items-center gap-2 rounded-md py-1"
                title={
                  isOffline
                    ? "Backend unreachable. Click to retry."
                    : `Backend latency: ${latency ?? "measuring"} ms${isDegraded ? "; Redis degraded" : ""}. Click to retry.`
                }
                aria-label={`Backend ${pingLabel.toLowerCase()}. Click to retry.`}
              >
                <Badge
                  variant={pingVariant}
                  className="gap-1.5 border-transparent bg-transparent px-1"
                >
                  <span
                    className="h-1.5 w-1.5 rounded-full bg-current"
                    aria-hidden="true"
                  />
                  {pingLabel}
                </Badge>
                {!isOffline && latency != null && (
                  <span className="hidden border-l border-border pl-2 text-xs tabular-nums text-muted-foreground sm:inline">
                    {latency} ms
                  </span>
                )}
              </button>
            </div>
          </div>
        </header>
        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto min-w-0 max-w-[1680px] px-4 py-6 outline-none sm:px-7 sm:py-8 lg:px-8 lg:py-9"
        >
          {children}
        </main>
      </div>
    </div>
  );
}

export function PageIntro({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="mb-7">
      <h1 className="page-heading">{title}</h1>
      <p className="page-description">{description}</p>
    </div>
  );
}
