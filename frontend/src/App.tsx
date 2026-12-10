import { useEffect } from "react";
import { Loader2 } from "lucide-react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AmbientBackground } from "@/components/layout/ambient-background";
import { useAuth } from "@/lib/auth-context";
import { TradingModeProvider } from "@/lib/trading-mode-context";
import { AuthPage } from "@/pages/AuthPage";
import { BacktestResultsPage } from "@/pages/BacktestResultsPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { SettingsPage } from "@/pages/SettingsPage";
import { StrategyBuilderPage } from "@/pages/StrategyBuilderPage";

function resolveLegacyHashRedirect(pathname: string, hash: string): string | null {
  if (pathname !== "/" || !hash) return null;

  if (hash === "#" || hash === "#/") return "/";

  if (hash === "#/settings" || hash === "#/settings/") {
    return "/settings/user";
  }
  if (hash.startsWith("#/settings/")) {
    const section = hash.slice("#/settings/".length).split(/[/?#]/)[0];
    return section ? `/settings/${encodeURIComponent(section)}` : "/settings/user";
  }
  if (hash.startsWith("#/backtests/")) {
    const id = hash.slice("#/backtests/".length).split(/[/?#]/)[0];
    return id ? `/backtests/${id}` : "/backtests";
  }

  const normalized = hash.replace(/^#\/?(?:\?section=)?/, "").split(/[/?#]/)[0];
  switch (normalized) {
    case "overview":
      return "/";
    case "nodes":
    case "strategies":
      return "/nodes";
    case "backtests":
      return "/backtests";
    case "trades":
      return "/trades";
    case "builder":
      return "/builder";
    default:
      return null;
  }
}

export function AppShell() {
  const { user, loading } = useAuth();
  const location = useLocation();

  useEffect(() => {
    window.scrollTo({ top: 0 });
  }, [location.pathname, location.search, user]);

  if (loading) {
    return (
      <div className="relative flex min-h-screen flex-col items-center justify-center gap-4">
        <AmbientBackground />
        <div className="glass-strong flex flex-col items-center gap-4 px-10 py-8">
          <Loader2
            className="h-8 w-8 animate-spin text-accent"
            aria-label="Loading"
          />
          <p className="text-sm text-muted-foreground">Loading session…</p>
        </div>
      </div>
    );
  }

  const legacyTarget = resolveLegacyHashRedirect(location.pathname, location.hash);
  if (legacyTarget) {
    return <Navigate to={legacyTarget} replace />;
  }

  return user ? (
    <TradingModeProvider key={user.id}>
      <Routes>
        <Route path="/" element={<DashboardPage section="overview" />} />
        <Route path="/overview" element={<DashboardPage section="overview" />} />
        <Route path="/strategies" element={<DashboardPage section="nodes" />} />
        <Route path="/nodes" element={<DashboardPage section="nodes" />} />
        <Route path="/backtests" element={<DashboardPage section="backtests" />} />
        <Route path="/trades" element={<DashboardPage section="trades" />} />
        <Route path="/builder" element={<StrategyBuilderPage />} />
        <Route path="/backtests/:id" element={<BacktestResultsPage />} />
        <Route path="/settings" element={<Navigate to="/settings/user" replace />} />
        <Route path="/settings/:section" element={<SettingsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </TradingModeProvider>
  ) : (
    <AuthPage />
  );
}
