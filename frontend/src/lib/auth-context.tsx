import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  api,
  establishSession,
  getAccessToken,
  getAuthGeneration,
  invalidateSession,
  refreshSession,
  setAuthFailureHandler,
  setSessionSyncHandler,
  type User,
} from "@/lib/api";

interface AuthContextValue {
  user: User | null;
  token: string | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  refreshMe: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const activeUserIdRef = useRef<string | null>(null);

  useEffect(() => {
    activeUserIdRef.current = user?.id ?? null;
  }, [user]);

  useEffect(() => {
    setAuthFailureHandler(() => {
      activeUserIdRef.current = null;
      queryClient.clear();
      setToken(null);
      setUser(null);
    });
    setSessionSyncHandler((session) => {
      if (activeUserIdRef.current && activeUserIdRef.current !== session.user.id) {
        queryClient.clear();
      }
      activeUserIdRef.current = session.user.id;
      setToken(session.access_token);
      setUser(session.user);
    });
    return () => {
      setAuthFailureHandler(null);
      setSessionSyncHandler(null);
    };
  }, [queryClient]);

  useEffect(() => {
    let cancelled = false;
    const startGen = getAuthGeneration();
    (async () => {
      try {
        const session = await refreshSession();
        if (cancelled || getAuthGeneration() !== startGen) return;
        if (session) {
          if (activeUserIdRef.current && activeUserIdRef.current !== session.user.id) {
            queryClient.clear();
          }
          activeUserIdRef.current = session.user.id;
          setToken(session.access_token);
          setUser(session.user);
        } else {
          activeUserIdRef.current = null;
          queryClient.clear();
          setToken(null);
          setUser(null);
        }
      } finally {
        if (!cancelled) {
          setLoading(false);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [queryClient]);

  const logout = useCallback(async () => {
    invalidateSession(true);
    activeUserIdRef.current = null;
    queryClient.clear();
    setToken(null);
    setUser(null);
    await api("/api/v1/auth/logout", {
      method: "POST",
      retryOnAuth: false,
    }).catch(() => undefined);
  }, [queryClient]);

  const refreshMe = useCallback(async () => {
    const startGen = getAuthGeneration();
    const me = await api<User>("/api/v1/auth/me");
    if (getAuthGeneration() !== startGen) return;
    setUser(me);
    setToken(getAccessToken());
  }, []);

  const login = useCallback(
    async (username: string, password: string) => {
      const result = await api<{ access_token: string; user: User }>("/api/v1/auth/login", {
        method: "POST",
        credentials: "include",
        body: JSON.stringify({ username, password }),
      });
      queryClient.clear();
      activeUserIdRef.current = result.user.id;
      establishSession(result.access_token, result.user);
      setToken(result.access_token);
      setUser(result.user);
    },
    [queryClient],
  );

  const register = useCallback(async (username: string, email: string, password: string) => {
    await api("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify({ username, email, password }),
    });
  }, []);

  const value = useMemo(
    () => ({ user, token, loading, login, register, logout, refreshMe }),
    [user, token, loading, login, register, logout, refreshMe],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
