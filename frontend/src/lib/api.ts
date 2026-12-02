export const API_BASE = import.meta.env.DEV
  ? ""
  : (import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000");

let accessToken: string | null = null;
let authFailureHandler: (() => void) | null = null;
let refreshInFlight: Promise<{ access_token: string; user: User } | null> | null = null;

const AUTH_ENDPOINTS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function clearAccessToken(): void {
  accessToken = null;
}

export function setAuthFailureHandler(handler: (() => void) | null): void {
  authFailureHandler = handler;
}

export async function refreshSession(): Promise<{ access_token: string; user: User } | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }

  refreshInFlight = (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (!res.ok) {
        clearAccessToken();
        return null;
      }
      const data = (await res.json()) as { access_token?: string; user?: User };
      if (!data?.access_token || !data?.user) {
        clearAccessToken();
        return null;
      }
      setAccessToken(data.access_token);
      return { access_token: data.access_token, user: data.user };
    } catch {
      clearAccessToken();
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export interface User {
  id: string;
  username: string;
  email: string;
  trading_nodes: number;
  role?: string;
}

export interface Strategy {
  id: string;
  name: string;
  description: string;
  module: string;
  slug?: string;
}

export interface TradingNode {
  node_id: string;
  status: string;
  alive: boolean;
  ready: boolean;
  strategy_slug: string;
  strategy_name: string;
  broker_adapter: string;
}

export interface TradeRow {
  node_id: string;
  strategy_name?: string;
  strategy_slug?: string;
  broker_adapter?: string;
  instrument_id?: string;
  side?: string;
  quantity?: string;
  avg_px_open?: string;
  unrealized_pnl?: string;
  order_type?: string;
  status?: string;
  order_bucket?: string;
  price?: string;
  leaves_qty?: string;
  avg_px?: string;
  filled_qty?: string;
  reachable?: boolean;
}

export interface ValidationErrorItem {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export interface ApiErrorMeta {
  node_id?: string;
  node_count?: number;
  max_trading_nodes?: number;
  errors?: ValidationErrorItem[];
  [key: string]: unknown;
}

export interface ApiErrorDetail {
  detail?: string | ApiErrorDetail | ValidationErrorItem[];
  message?: string;
  code?: string;
  meta?: ApiErrorMeta;
  node_id?: string;
  node_count?: number;
  max_trading_nodes?: number;
}

function formatValidationErrors(errors: unknown[]): string {
  const formatted = errors
    .map((item) => {
      if (!item || typeof item !== "object") return String(item ?? "");
      const { loc, msg } = item as ValidationErrorItem;
      const path = Array.isArray(loc) ? loc.slice(1).join(".") : "";
      const message = msg ?? "Invalid value";
      return path ? `${path}: ${message}` : message;
    })
    .filter(Boolean)
    .join(" · ");
  return formatted || "Request failed";
}

function formatDetail(detail: unknown, meta?: unknown): string {
  const metaErrors =
    meta && typeof meta === "object" && !Array.isArray(meta)
      ? (meta as ApiErrorMeta).errors
      : undefined;

  if (
    Array.isArray(metaErrors) &&
    metaErrors.length > 0 &&
    (detail == null || detail === "" || detail === "Validation failed.")
  ) {
    return formatValidationErrors(metaErrors);
  }
  if (typeof detail === "string" && detail.length > 0) return detail;
  if (detail && typeof detail === "object" && !Array.isArray(detail) && "message" in detail) {
    const msg = (detail as ApiErrorDetail).message;
    if (msg != null && String(msg).length > 0) return String(msg);
  }
  if (Array.isArray(detail) && detail.length > 0) {
    return formatValidationErrors(detail);
  }
  if (Array.isArray(metaErrors) && metaErrors.length > 0) {
    return formatValidationErrors(metaErrors);
  }
  return "Request failed";
}

export class ApiError extends Error {
  status: number;
  code?: string;
  meta?: ApiErrorMeta;
  quota?: { used: number; max: number };

  constructor(
    message: string,
    status: number,
    detailOrEnvelope?: ApiErrorDetail | unknown,
    meta?: ApiErrorMeta | unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;

    const envelope =
      detailOrEnvelope && typeof detailOrEnvelope === "object" && !Array.isArray(detailOrEnvelope)
        ? (detailOrEnvelope as ApiErrorDetail)
        : undefined;

    const nestedDetail =
      envelope?.detail && typeof envelope.detail === "object" && !Array.isArray(envelope.detail)
        ? (envelope.detail as ApiErrorDetail)
        : envelope;

    const resolvedMeta =
      meta && typeof meta === "object" && !Array.isArray(meta)
        ? (meta as ApiErrorMeta)
        : envelope?.meta && typeof envelope.meta === "object" && !Array.isArray(envelope.meta)
          ? envelope.meta
          : undefined;

    this.meta = resolvedMeta;

    if (typeof envelope?.code === "string") {
      this.code = envelope.code;
    } else if (typeof nestedDetail?.code === "string") {
      this.code = nestedDetail.code;
    }

    const quotaSource =
      resolvedMeta?.node_count != null
        ? resolvedMeta
        : nestedDetail?.node_count != null
          ? nestedDetail
          : undefined;

    if (quotaSource && quotaSource.node_count != null) {
      this.quota = {
        used: Number(quotaSource.node_count),
        max: Number(quotaSource.max_trading_nodes ?? 2),
      };
    }
  }
}

export async function api<T>(
  path: string,
  options: RequestInit & { token?: string | null; retryOnAuth?: boolean } = {},
): Promise<T> {
  const { token, retryOnAuth, ...init } = options;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
  };
  const auth = token ?? getAccessToken();
  if (auth) headers.Authorization = `Bearer ${auth}`;

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...init,
      credentials: "include",
      headers,
    });
  } catch {
    throw new ApiError(
      "Cannot reach the API. Start the backend (port 8000) or check VITE_API_BASE.",
      0,
    );
  }

  const normalizedPath = path.split("?")[0];
  if (res.status === 401 && retryOnAuth !== false && !AUTH_ENDPOINTS.has(normalizedPath)) {
    const refreshed = await refreshSession();
    if (refreshed) {
      return api<T>(path, { ...options, token: refreshed.access_token, retryOnAuth: false });
    }
    clearAccessToken();
    authFailureHandler?.();
  }

  let body: unknown = {};
  try {
    body = await res.json();
  } catch {
    body = {};
  }

  if (!res.ok) {
    const errBody =
      body && typeof body === "object" && !Array.isArray(body)
        ? (body as Record<string, unknown>)
        : {};
    throw new ApiError(
      formatDetail(errBody.detail, errBody.meta),
      res.status,
      errBody,
      errBody.meta,
    );
  }
  return body as T;
}
