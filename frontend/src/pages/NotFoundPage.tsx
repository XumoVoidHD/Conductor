import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { AppShell } from "@/components/layout/app-shell";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export function NotFoundPage() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const status = useQuery({
    queryKey: ["status", user?.id],
    queryFn: () => api<{ redis_ok: boolean }>("/api/v1/status"),
  });

  return (
    <AppShell
      username={user?.username}
      redisOk={status.data?.redis_ok}
      onLogout={logout}
    >
      <Card>
        <CardContent className="flex flex-col items-center justify-center gap-4 py-16 text-center">
          <AlertTriangle
            className="h-9 w-9 text-amber-400"
            aria-hidden="true"
          />
          <div className="space-y-1.5">
            <h1 className="font-heading text-2xl font-bold tracking-tight text-foreground">
              Page not found
            </h1>
            <p className="text-sm text-muted-foreground">
              No route matches{" "}
              <code className="rounded bg-white/[0.06] px-1.5 py-0.5 font-mono text-xs text-foreground">
                {location.pathname}
              </code>
              .
            </p>
          </div>
          <div className="flex flex-wrap items-center justify-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() =>
                window.history.length > 1 ? navigate(-1) : navigate("/")
              }
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              Go back
            </Button>
            <Link to="/" className={buttonVariants({ variant: "default", size: "sm" })}>
              Back to Dashboard
            </Link>
          </div>
        </CardContent>
      </Card>
    </AppShell>
  );
}
