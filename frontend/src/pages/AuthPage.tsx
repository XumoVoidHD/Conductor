import { useState } from "react";
import {
  Activity,
  AudioLines,
  Code2,
  FlaskConical,
  Loader2,
} from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "@/lib/auth-context";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export function AuthPage() {
  const { login, register } = useAuth();
  const [loading, setLoading] = useState(false);
  const [authTab, setAuthTab] = useState("login");
  const [loginUsername, setLoginUsername] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  async function onLogin(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setLoading(true);
    try {
      await login(loginUsername, loginPassword);
      toast.success("Welcome back");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Sign in failed");
    } finally {
      setLoading(false);
    }
  }

  async function onRegister(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    setLoading(true);
    try {
      await register(
        String(fd.get("username")),
        String(fd.get("email")),
        String(fd.get("password")),
      );
      toast.success("Account created — sign in with your credentials");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-2">
      <aside className="relative hidden flex-col justify-between border-r border-border/60 bg-surface p-12 lg:flex xl:p-16">
        <div className="flex items-center gap-3">
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent text-accent-foreground">
            <AudioLines className="h-5 w-5" aria-hidden="true" />
          </span>
          <span className="brand-mark text-xl">Conductor</span>
        </div>
        <div className="max-w-md py-16">
          <h1 className="text-[44px] font-medium leading-[1.15] tracking-[-0.035em] xl:text-[52px]">
            Your strategies.
            <br />
            One workspace.
          </h1>
          <p className="mt-6 max-w-sm text-base leading-relaxed text-muted-foreground">
            Build, test, and operate your trading strategies with a clear view
            of every deployment.
          </p>
          <div className="mt-12 space-y-6">
            {[
              {
                icon: Code2,
                title: "Build with precision",
                text: "Draft and validate Nautilus strategies.",
              },
              {
                icon: FlaskConical,
                title: "Test before you deploy",
                text: "Backtest against historical market data.",
              },
              {
                icon: Activity,
                title: "Stay in control",
                text: "Monitor your fleet, account equity, and trades.",
              },
            ].map(({ icon: Icon, title, text }) => (
              <div key={title} className="flex items-start gap-4">
                <Icon
                  className="mt-0.5 h-5 w-5 shrink-0 text-accent/80"
                  strokeWidth={1.5}
                  aria-hidden="true"
                />
                <div>
                  <p className="text-sm font-medium">{title}</p>
                  <p className="mt-1 text-sm text-muted-foreground">{text}</p>
                </div>
              </div>
            ))}
          </div>
        </div>
        <p className="text-xs text-muted-foreground">
          Strategy execution powered by Nautilus Trader
        </p>
      </aside>
      <main className="flex min-w-0 flex-col items-center justify-center px-5 py-12 sm:px-10">
        <div className="w-full max-w-[380px]">
          <div className="mb-12 flex items-center gap-2.5 lg:hidden">
            <AudioLines className="h-6 w-6 text-accent" aria-hidden="true" />
            <span className="brand-mark">Conductor</span>
          </div>
          <div className="mb-8">
            <h2 className="page-heading">
              {authTab === "login" ? "Welcome back" : "Create your account"}
            </h2>
            <p className="page-description">
              {authTab === "login"
                ? "Sign in to your trading workspace."
                : "Get started with your Conductor workspace."}
            </p>
          </div>
          <Tabs defaultValue="login" onValueChange={setAuthTab}>
            <TabsList className="mb-6 w-full">
              <TabsTrigger value="login" className="flex-1">
                Sign in
              </TabsTrigger>
              <TabsTrigger value="register" className="flex-1">
                Register
              </TabsTrigger>
            </TabsList>

            <TabsContent value="login">
              <form onSubmit={onLogin} className="space-y-5">
                <div>
                  <Label htmlFor="login-username">Username</Label>
                  <Input
                    id="login-username"
                    name="username"
                    autoComplete="username"
                    placeholder="Enter your username"
                    value={loginUsername}
                    onChange={(e) => setLoginUsername(e.target.value)}
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="login-password">Password</Label>
                  <Input
                    id="login-password"
                    name="password"
                    type="password"
                    autoComplete="current-password"
                    placeholder="••••••••"
                    value={loginPassword}
                    onChange={(e) => setLoginPassword(e.target.value)}
                    required
                  />
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  size="lg"
                  disabled={loading}
                >
                  {loading ? (
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  ) : null}
                  {loading ? "Signing in…" : "Sign in"}
                </Button>
                <div className="flex items-center justify-between gap-3 rounded-lg border border-border bg-muted/40 px-3.5 py-2.5 text-xs text-muted-foreground">
                  <div className="space-y-0.5">
                    <p className="font-medium text-foreground/90">
                      Demo credentials
                    </p>
                    <p>
                      Username:{" "}
                      <code className="font-mono text-accent">admin</code> ·
                      Password:{" "}
                      <code className="font-mono text-accent">admin</code>
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setLoginUsername("admin");
                      setLoginPassword("admin");
                    }}
                  >
                    Fill
                  </Button>
                </div>
              </form>
            </TabsContent>

            <TabsContent value="register">
              <form onSubmit={onRegister} className="space-y-5">
                <div>
                  <Label htmlFor="reg-username">Username</Label>
                  <Input
                    id="reg-username"
                    name="username"
                    autoComplete="username"
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="reg-email">Email</Label>
                  <Input
                    id="reg-email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    required
                  />
                </div>
                <div>
                  <Label htmlFor="reg-password">Password</Label>
                  <Input
                    id="reg-password"
                    name="password"
                    type="password"
                    autoComplete="new-password"
                    required
                  />
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  size="lg"
                  disabled={loading}
                >
                  {loading ? (
                    <Loader2
                      className="h-4 w-4 animate-spin"
                      aria-hidden="true"
                    />
                  ) : null}
                  {loading ? "Creating account…" : "Create account"}
                </Button>
              </form>
            </TabsContent>
          </Tabs>
        </div>
      </main>
    </div>
  );
}
