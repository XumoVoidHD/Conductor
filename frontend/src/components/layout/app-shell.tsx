import type { ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  Activity,
  History,
  LayoutGrid,
  LogOut,
  UserRound,
  Server,
  TrendingUp,
} from "lucide-react";
import { AmbientBackground } from "@/components/layout/ambient-background";
import { TradingModeSwitcher } from "@/components/layout/trading-mode-switcher";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type DashboardSection = "strategies" | "nodes" | "backtests" | "trades";

export function getDashboardSection(pathname: string): DashboardSection | null {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  switch (normalized) {
    case "/":
    case "/strategies":
    case "/overview":
      return "strategies";
    case "/nodes":
      return "nodes";
    case "/backtests":
      return "backtests";
    case "/trades":
      return "trades";
    default:
      return null;
  }
}

const NAV_ITEMS = [
  { id: "strategies", to: "/", label: "Deploy", icon: LayoutGrid },
  { id: "nodes", to: "/nodes", label: "Workers", icon: Server },
  { id: "backtests", to: "/backtests", label: "Backtests", icon: History },
  { id: "trades", to: "/trades", label: "Activity", icon: TrendingUp },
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
  const showMode = activeSection === "strategies";
  return (
    <div className="relative min-h-screen">
      <AmbientBackground />

      <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-background/40 backdrop-blur-xl">
        <div className="relative mx-auto max-w-[1400px] px-4 sm:px-6">
          <div className="flex h-14 items-center justify-between gap-4 md:grid md:grid-cols-[1fr_auto_1fr]">
            <div className="flex items-center justify-start">
              <Link to="/" className="brand-mark shrink-0 text-xl sm:text-2xl">
                Con<span>ductor</span>
              </Link>
            </div>

            <div className="hidden justify-center md:flex">
              {showMode && <TradingModeSwitcher />}
            </div>

            <div className="flex items-center justify-end gap-2 sm:gap-3">
              <Badge
                variant={redisOk ? "running" : "destructive"}
                className="hidden sm:inline-flex"
              >
                <Activity className="mr-1.5 h-3 w-3" aria-hidden="true" />
                {redisOk ? "Online" : "Offline"}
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
                    ["user", "User settings"],
                    ["strategies", "Strategies"],
                    ["brokers", "Broker Vault"],
                  ].map(([id, label]) => (
                    <Link
                      key={id}
                      to={`/settings/${id}`}
                      aria-current={
                        normalizedPath === `/settings/${id}`
                          ? "page"
                          : undefined
                      }
                      className={cn(
                        "block rounded-lg px-3 py-2 text-sm hover:bg-white/10",
                        normalizedPath === `/settings/${id}` &&
                          "bg-white/10 text-accent",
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

          <div
            className={cn(
              "justify-center pb-3 md:hidden",
              showMode ? "flex" : "hidden",
            )}
          >
            {showMode && <TradingModeSwitcher />}
          </div>

          {activeSection !== null && (
            <nav
              className="grid grid-cols-4 items-center gap-1 border-t border-white/[0.06] py-1.5 sm:flex sm:gap-2"
              aria-label="Sections"
            >
              {NAV_ITEMS.map(({ id, to, label, icon: Icon }) => (
                <Link
                  key={id}
                  to={to}
                  aria-current={activeSection === id ? "page" : undefined}
                  className={cn(
                    "nav-pill h-8 justify-center px-1 text-[11px] sm:shrink-0 sm:px-3.5 sm:text-xs",
                    activeSection === id &&
                      "bg-accent/10 text-accent border-accent/30",
                  )}
                >
                  <Icon
                    className="hidden h-3.5 w-3.5 sm:block"
                    aria-hidden="true"
                  />
                  {label}
                </Link>
              ))}
            </nav>
          )}
        </div>
      </header>

      <main
        className={cn(
          "relative mx-auto max-w-[1400px] px-4 py-8 sm:px-6 sm:py-10",
        )}
      >
        {children}
      </main>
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
