import { useState } from "react";
import { ExternalLink, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { AmbientBackground } from "@/components/layout/ambient-background";
import { useAuth } from "@/lib/auth-context";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export const PUBLIC_GITHUB_REPO_URL = "https://github.com/XumoVoidHD/Conductor";
export const PUBLIC_GITHUB_REPO_LABEL = "github.com/XumoVoidHD/Conductor";

export function AuthPage() {
  const { login, register } = useAuth();
  const [loading, setLoading] = useState(false);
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
      await register(String(fd.get("username")), String(fd.get("email")), String(fd.get("password")));
      toast.success("Account created — sign in with your credentials");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative flex min-h-screen flex-col px-4 py-6 sm:py-8">
      <AmbientBackground />

      <header className="relative z-10 flex w-full justify-center pt-1">
        <a
          href={PUBLIC_GITHUB_REPO_URL}
          target="_blank"
          rel="noopener noreferrer"
          className="nav-pill max-w-full"
          aria-label="Open public GitHub repository XumoVoidHD/Conductor in a new tab"
        >
          <svg
            viewBox="0 0 16 16"
            fill="currentColor"
            className="h-3.5 w-3.5 shrink-0 text-foreground/80"
            aria-hidden="true"
          >
            <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
          </svg>
          <span className="truncate">{PUBLIC_GITHUB_REPO_LABEL}</span>
          <ExternalLink className="h-3 w-3 shrink-0 opacity-60" aria-hidden="true" />
        </a>
      </header>

      <main className="relative z-10 flex flex-1 items-center justify-center py-8">
        <div className="w-full max-w-[420px] animate-slide-up">
          <div className="glass-strong p-8 sm:p-10">
          <p className="brand-mark mb-8 text-center text-3xl">
            Con<span>ductor</span>
          </p>

          <Tabs defaultValue="login">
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
                    placeholder="your username"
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
                <Button type="submit" className="w-full" size="lg" disabled={loading}>
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
                  Sign in
                </Button>
                <div className="flex items-center justify-between gap-3 rounded-lg border border-white/10 bg-white/[0.03] px-3.5 py-2.5 text-xs text-muted-foreground">
                  <div className="space-y-0.5">
                    <p className="font-medium text-foreground/90">Demo credentials</p>
                    <p>
                      Username: <code className="font-mono text-accent">admin</code> · Password:{" "}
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
                  <Input id="reg-username" name="username" autoComplete="username" required />
                </div>
                <div>
                  <Label htmlFor="reg-email">Email</Label>
                  <Input id="reg-email" name="email" type="email" autoComplete="email" required />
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
                <Button type="submit" className="w-full" size="lg" disabled={loading}>
                  {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
                  Create account
                </Button>
              </form>
            </TabsContent>
          </Tabs>
          </div>
        </div>
      </main>
    </div>
  );
}
