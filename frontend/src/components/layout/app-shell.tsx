import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation } from "react-router-dom";
import {
  Activity,
  Code2,
  History,
  LayoutDashboard,
  LogOut,
  UserRound,
  Server,
} from "lucide-react";
import { AmbientBackground } from "@/components/layout/ambient-background";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type DashboardSection =
  | "overview"
  | "nodes"
  | "backtests"
  | "trades"
  | "builder";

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
  { id: "builder", to: "/builder", label: "Builder", icon: Code2 },
  { id: "backtests", to: "/backtests", label: "Backtests", icon: History },
] as const;

interface AppShellProps {
  username?: string;
  redisOk?: boolean;
  children: ReactNode;
  onLogout: () => void;
}

export function AppShell({
  username,
  redisOk,
  children,
  onLogout,
}: AppShellProps) {
  const { pathname } = useLocation();
  const normalizedPath = pathname.replace(/\/+$/, "") || "/";
  const activeSection = getDashboardSection(normalizedPath);

  const pingQuery = useQuery({
    queryKey: ["backend-ping"],
    queryFn: async ({ signal }) => {
      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 5_000);
      const onParentAbort = () => controller.abort();
      signal.addEventListener("abort", onParentAbort, { once: true });
      try {
        const start = performance.now();
        const res = await fetch("/api/v1/health/live", {
          method: "GET",
          cache: "no-store",
          signal: controller.signal,
        });
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        await res.text();
        return Math.max(1, Math.round(performance.now() - start));
      } finally {
        window.clearTimeout(timeoutId);
        signal.removeEventListener("abort", onParentAbort);
      }
    },
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
    staleTime: 0,
  });

  const latencyMs = pingQuery.data;
  const isDisconnected = pingQuery.isError;
  const isDegraded = !isDisconnected && redisOk === false;

  const pingVariant = isDisconnected
    ? "destructive"
    : isDegraded
      ? "pending"
      : latencyMs == null
        ? "secondary"
        : latencyMs < 150
          ? "running"
          : latencyMs < 400
            ? "pending"
            : "destructive";

  const pingLabel = isDisconnected
    ? "Disconnected"
    : latencyMs == null
      ? "— ms"
      : isDegraded
        ? `${latencyMs} ms · Degraded`
        : `${latencyMs} ms`;

  const pingTitle = isDisconnected
    ? "No reply from backend (auto-checks every 30s)"
    : isDegraded
      ? `Backend latency: ${latencyMs} ms (Redis degraded · auto-checks every 30s)`
      : latencyMs != null
        ? `Backend round-trip latency: ${latencyMs} ms (auto-checks every 30s)`
        : "Measuring backend latency…";
  return (
    <div className="relative min-h-screen">
      <AmbientBackground />

      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-background/40 backdrop-blur-xl">
        <div className="relative mx-auto max-w-[1400px] px-4 sm:px-6">
          <div className="flex h-14 items-center justify-between gap-4">
            <div className="flex items-center justify-start">
              <Link to="/" className="brand-mark shrink-0 text-xl sm:text-2xl">
                Con<span>ductor</span>
              </Link>
            </div>

            <div className="flex items-center justify-end gap-2 sm:gap-3">
              <Badge
                variant={pingVariant}
                title={pingTitle}
                className="hidden font-mono tabular-nums sm:inline-flex"
              >
                <Activity className="mr-1.5 h-3 w-3" aria-hidden="true" />
                {pingLabel}
              </Badge>
              <details
                className="relative"
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    e.currentTarget.removeAttribute("open");
                    e.currentTarget.querySelector("summary")?.focus();
                  }
                }}
                onBlur={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget))
                    e.currentTarget.removeAttribute("open");
                }}
              >
                <summary
                  aria-label="User menu"
                  className="flex h-9 w-9 cursor-pointer list-none items-center justify-center rounded-full border border-white/15 bg-white/5 text-foreground hover:bg-white/10"
                >
                  <UserRound className="h-5 w-5" />
                </summary>
                <div className="absolute right-0 top-12 min-w-52 rounded-xl border border-white/15 bg-background p-2 shadow-xl">
                  <p className="px-3 py-2 text-xs text-muted-foreground">
                    {username}
                  </p>
                  {[
                    ["/settings/user", "User settings"],
                    ["/settings/strategies", "Strategies"],
                    ["/settings/brokers", "Broker Vault"],
                    ["/trades", "Activity"],
                  ].map(([to, label]) => (
                    <Link
                      key={to}
                      to={to}
                      aria-current={normalizedPath === to ? "page" : undefined}
                      className={cn(
                        "block rounded-lg px-3 py-2 text-sm hover:bg-white/10",
                        normalizedPath === to && "bg-white/10 text-accent",
                      )}
                      onClick={(e) =>
                        e.currentTarget
                          .closest("details")
                          ?.removeAttribute("open")
                      }
                    >
                      {label}
                    </Link>
                  ))}
                  <Button variant="ghost" size="sm" onClick={onLogout}>
                    <LogOut className="h-4 w-4" />
                    Sign out
                  </Button>
                </div>
              </details>
            </div>
          </div>
        </div>
      </header>

      <main
        className={cn(
          "relative mx-auto max-w-[1400px] px-4 py-8 sm:px-6 sm:py-10",
          activeSection !== null && "pb-24 sm:pb-28",
        )}
      >
        {children}
      </main>

      {activeSection !== null && (
        <nav
          aria-label="Sections"
          className="fixed bottom-5 left-1/2 z-40 max-w-[calc(100vw-1.5rem)] -translate-x-1/2"
        >
          <div className="flex items-center gap-1 rounded-full border border-white/[0.12] bg-background/80 p-1.5 shadow-[0_12px_40px_hsl(222_47%_2%_/_0.75),inset_0_1px_0_hsl(0_0%_100%_/_0.08)] backdrop-blur-2xl">
            {NAV_ITEMS.map(({ id, to, label, icon: Icon }) => {
              const isActive = activeSection === id;
              return (
                <Link
                  key={id}
                  to={to}
                  aria-current={isActive ? "page" : undefined}
                  className={cn(
                    "group relative flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2.5 py-2 text-[11px] font-medium transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50 sm:gap-2 sm:px-4 sm:py-2 sm:text-xs",
                    isActive
                      ? "border-accent/35 bg-accent/15 text-accent shadow-glow-sm"
                      : "border-transparent text-muted-foreground hover:-translate-y-0.5 hover:bg-white/[0.08] hover:text-foreground",
                  )}
                >
                  <Icon
                    className={cn(
                      "h-3.5 w-3.5 shrink-0 transition-transform duration-200 sm:h-4 sm:w-4",
                      !isActive && "group-hover:scale-110",
                    )}
                    aria-hidden="true"
                  />
                  <span>{label}</span>
                </Link>
              );
            })}
          </div>
        </nav>
      )}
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
    <div className="mb-6 max-w-2xl animate-slide-up">
      <h1 className="font-heading text-2xl font-bold tracking-tight">
        <span className="gradient-text">{title}</span>
      </h1>
      <p className="mt-3 text-base leading-relaxed text-muted-foreground">
        {description}
      </p>
    </div>
  );
}
