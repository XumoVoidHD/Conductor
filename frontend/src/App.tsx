import { useEffect, useState } from "react";
import { SettingsPage } from "@/pages/SettingsPage";
import { Loader2 } from "lucide-react";
import { AmbientBackground } from "@/components/layout/ambient-background";
import { useAuth } from "@/lib/auth-context";
import { TradingModeProvider } from "@/lib/trading-mode-context";
import { AuthPage } from "@/pages/AuthPage";
import { DashboardPage } from "@/pages/DashboardPage";

export function AppShell() {
  const { user, loading } = useAuth();
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const update = () => setHash(window.location.hash);
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);

  useEffect(() => {
    if (hash.startsWith("#/settings/")) window.scrollTo({ top: 0 });
    const section = hash.startsWith("#/?section=") ? hash.split("=")[1] : null;
    if (section && user)
      requestAnimationFrame(() =>
        document.getElementById(section)?.scrollIntoView(),
      );
  }, [hash, user]);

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

  return user ? (
    <TradingModeProvider>
      {hash.startsWith("#/settings/") ? (
        <SettingsPage key={user.id + hash} section={hash.split("/")[2]} />
      ) : (
        <DashboardPage key={user.id} />
      )}
    </TradingModeProvider>
  ) : (
    <AuthPage />
  );
}
