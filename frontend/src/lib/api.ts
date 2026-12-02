export const API_BASE = import.meta.env.DEV
  ? ""
  : (import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000");
export const TOKEN_KEY = "conductor_access_token";
export const USER_KEY = "conductor_user";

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
  options: RequestInit & { token?: string | null } = {},
): Promise<T> {
  const { token, ...init } = options;
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init.headers as Record<string, string>),
  };
  const auth = token ?? localStorage.getItem(TOKEN_KEY);
  if (auth) headers.Authorization = `Bearer ${auth}`;

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      "Cannot reach the API. Start the backend (port 8000) or check VITE_API_BASE.",
      0,
    );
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
