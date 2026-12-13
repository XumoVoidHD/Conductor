export const API_BASE = import.meta.env.DEV
  ? ""
  : (import.meta.env.VITE_API_BASE ?? "http://127.0.0.1:8000");

let accessToken: string | null = null;
let authGeneration = 0;
let lastCrossTabRefreshAt = 0;
let lastRefreshUser: User | null = null;
let authFailureHandler: (() => void) | null = null;
let sessionSyncHandler:
  ((session: { access_token: string; user: User }) => void) | null = null;
let refreshInFlight: Promise<{
  access_token: string;
  user: User;
} | null> | null = null;

const RECENT_REFRESH_WINDOW_MS = 5000;
const AUTH_CHANNEL_NAME = "conductor_auth";

const AUTH_ENDPOINTS = new Set([
  "/api/v1/auth/login",
  "/api/v1/auth/register",
  "/api/v1/auth/refresh",
  "/api/v1/auth/logout",
]);

type AuthChannelMessage =
  | { type: "refreshed"; access_token: string; user: User; ts: number }
  | { type: "logout" };

let authChannel: BroadcastChannel | null = null;

function getAuthChannel(): BroadcastChannel | null {
  if (authChannel) return authChannel;
  if (typeof BroadcastChannel === "undefined") return null;
  try {
    authChannel = new BroadcastChannel(AUTH_CHANNEL_NAME);
    (authChannel as unknown as { unref?: () => void }).unref?.();
    authChannel.onmessage = (event: MessageEvent<AuthChannelMessage>) => {
      const msg = event.data;
      if (!msg || typeof msg !== "object") return;
      if (msg.type === "logout") {
        invalidateSession(false);
        authFailureHandler?.();
      } else if (msg.type === "refreshed" && msg.access_token && msg.user) {
        if (msg.ts >= lastCrossTabRefreshAt) {
          accessToken = msg.access_token;
          lastCrossTabRefreshAt = msg.ts;
          lastRefreshUser = msg.user;
          sessionSyncHandler?.({
            access_token: msg.access_token,
            user: msg.user,
          });
        }
      }
    };
  } catch {
    authChannel = null;
  }
  return authChannel;
}

function postAuthChannel(msg: AuthChannelMessage): void {
  try {
    getAuthChannel()?.postMessage(msg);
  } catch {
    /* ignore */
  }
}

// Initialize cross-tab listener eagerly in browser contexts.
getAuthChannel();

export function getAuthGeneration(): number {
  return authGeneration;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function establishSession(token: string, user?: User | null): void {
  authGeneration += 1;
  refreshInFlight = null;
  accessToken = token;
  lastCrossTabRefreshAt = 0;
  lastRefreshUser = user ?? null;
}

export function invalidateSession(broadcast = false): void {
  authGeneration += 1;
  refreshInFlight = null;
  accessToken = null;
  lastCrossTabRefreshAt = 0;
  lastRefreshUser = null;
  if (broadcast) {
    postAuthChannel({ type: "logout" });
  }
}

export function setAuthFailureHandler(handler: (() => void) | null): void {
  authFailureHandler = handler;
}

export function setSessionSyncHandler(
  handler: ((session: { access_token: string; user: User }) => void) | null,
): void {
  sessionSyncHandler = handler;
}

async function withCrossTabRefreshLock<T>(fn: () => Promise<T>): Promise<T> {
  if (typeof navigator !== "undefined" && navigator.locks?.request) {
    return navigator.locks.request("conductor_auth_refresh", fn);
  }
  return fn();
}

export async function refreshSession(): Promise<{
  access_token: string;
  user: User;
} | null> {
  if (refreshInFlight) {
    return refreshInFlight;
  }

  const startGen = authGeneration;
  const inFlight = withCrossTabRefreshLock(async () => {
    if (authGeneration !== startGen) {
      return null;
    }
    if (
      accessToken &&
      lastRefreshUser &&
      Date.now() - lastCrossTabRefreshAt < RECENT_REFRESH_WINDOW_MS
    ) {
      return { access_token: accessToken, user: lastRefreshUser };
    }

    try {
      const res = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
      });
      if (authGeneration !== startGen) {
        return null;
      }
      if (!res.ok) {
        if (authGeneration === startGen) {
          accessToken = null;
          lastCrossTabRefreshAt = 0;
          lastRefreshUser = null;
        }
        return null;
      }
      const data = (await res.json()) as { access_token?: string; user?: User };
      if (authGeneration !== startGen) {
        return null;
      }
      if (!data?.access_token || !data?.user) {
        if (authGeneration === startGen) {
          accessToken = null;
          lastCrossTabRefreshAt = 0;
          lastRefreshUser = null;
        }
        return null;
      }
      const ts = Date.now();
      accessToken = data.access_token;
      lastRefreshUser = data.user;
      postAuthChannel({
        type: "refreshed",
        access_token: data.access_token,
        user: data.user,
        ts,
      });
      return { access_token: data.access_token, user: data.user };
    } catch {
      if (authGeneration === startGen) {
        accessToken = null;
        lastCrossTabRefreshAt = 0;
        lastRefreshUser = null;
      }
      return null;
    } finally {
      if (refreshInFlight === inFlight) {
        refreshInFlight = null;
      }
    }
  });

  refreshInFlight = inFlight;
  return inFlight;
}

export interface User {
  id: string;
  username: string;
  email: string;
  trading_nodes: number;
  role?: string;
  is_active?: boolean;
}

export interface ConfigFieldSchema {
  type?:
    "string" | "integer" | "number" | "boolean" | "array" | "object" | "null";
  format?: "decimal" | "instrument-id" | "bar-type";
  default?: unknown;
  runtimeDefault?: boolean;
  description?: string;
  enum?: (string | number | boolean | null)[];
  anyOf?: ConfigFieldSchema[];
  items?: ConfigFieldSchema;
  properties?: Record<string, ConfigFieldSchema>;
  required?: string[];
  additionalProperties?: boolean | ConfigFieldSchema;
  minimum?: number;
  maximum?: number;
  exclusiveMinimum?: number;
  exclusiveMaximum?: number;
  minLength?: number;
  maxLength?: number;
  minItems?: number;
  maxItems?: number;
  minProperties?: number;
  maxProperties?: number;
  pattern?: string;
}
export interface StrategyConfigSchema extends ConfigFieldSchema {
  version: 1;
  type: "object";
  properties: Record<string, ConfigFieldSchema>;
  required: string[];
}

export interface Strategy {
  id: string;
  name: string;
  description: string;
  module: string;
  slug?: string;
  default_config?: Record<string, unknown>;
  requires_market_data?: boolean;
  config_schema?: StrategyConfigSchema | null;
  is_global?: boolean;
  created_by?: string;
  source_url?: string;
  version?: number;
  allow_source_view?: boolean;
  is_readonly?: boolean;
  has_source_code?: boolean;
}

export interface StrategyValidationIssue {
  code: string;
  message: string;
  line: number | null;
}

export interface StrategyValidationResponse {
  valid: boolean;
  errors: StrategyValidationIssue[];
  name: string | null;
  description: string | null;
  class_name: string | null;
  config_class: string | null;
  default_config: Record<string, unknown>;
  config_schema: StrategyConfigSchema | null;
  requires_market_data: boolean;
}

export interface StrategySourceResponse {
  slug: string;
  name: string;
  version: number;
  is_global: boolean;
  allow_source_view: boolean;
  source_url: string;
  is_readonly?: boolean;
  can_edit: boolean;
  source_code: string;
}

export interface DraftMessage {
  id: string;
  role: "user" | "assistant" | string;
  content: string;
  created_at: string;
}

export interface StrategyDraft {
  id: string;
  name: string;
  slug: string | null;
  source_code: string;
  messages: DraftMessage[];
  published_strategy_id: string | null;
  published_strategy_slug: string | null;
  created_at: string;
  updated_at: string;
  validation?: StrategyValidationResponse | null;
}

export interface StrategyDraftListResponse {
  items: StrategyDraft[];
  total: number;
}

export interface TradingNode {
  node_id: string;
  status: string;
  alive: boolean;
  ready: boolean;
  strategy_slug: string;
  strategy_name: string;
  broker_adapter: string;
  trading_mode?: string;
  broker_profile_id?: string | null;
}

export interface NodeResourceMetrics {
  node_id: string;
  cpu_percent: number;
  memory_usage_bytes: number;
  memory_limit_bytes: number;
  memory_percent: number;
  network_rx_bytes: number;
  network_tx_bytes: number;
  network_rx_bps: number | null;
  network_tx_bps: number | null;
  network_bps: number | null;
  captured_at: string;
}

export interface NodeMetricsMapResponse {
  metrics: Record<string, NodeResourceMetrics>;
  captured_at: string;
}

export type BrokerAdapter = "binance" | "bybit" | "interactive_brokers";
export type BrokerEnvironment =
  "testnet" | "mainnet" | "paper" | "live" | "demo";

export interface BrokerProfile {
  id: string;
  label: string;
  adapter: BrokerAdapter;
  environment: BrokerEnvironment;
  masked_credentials: Record<string, string>;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface BrokerProfileCreateRequest {
  label: string;
  adapter: BrokerAdapter;
  environment: string;
  credentials: Record<string, unknown>;
  metadata?: Record<string, unknown>;
}

export interface BrokerProfileListResponse {
  status?: string;
  message?: string;
  profiles: BrokerProfile[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export interface BacktestJob {
  id: string;
  strategy_id: string | null;
  strategy_slug: string;
  strategy_name: string;
  symbol: string;
  timeframe: string;
  start_date: string;
  end_date: string;
  initial_balance: number;
  config: Record<string, unknown>;
  status: string;
  result_summary: Record<string, unknown> | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  has_report?: boolean;
}

export interface BacktestEquityPoint {
  timestamp: string | null;
  balance: number;
  unrealized_pnl: number;
  equity: number;
  return_pct: number;
  drawdown_pct: number;
}

export interface BacktestTrade {
  position_id: string | null;
  instrument_id: string | null;
  side: string;
  status: string;
  entry: string | null;
  quantity: number | null;
  avg_px_open: number | null;
  avg_px_close: number | null;
  opened_at: string | null;
  closed_at: string | null;
  duration_seconds: number | null;
  commissions: number;
  realized_pnl: number | null;
  realized_return: number | null;
  opening_order_id: string | null;
  closing_order_id: string | null;
}

export interface BacktestFill {
  client_order_id: string | null;
  venue_order_id: string | null;
  position_id: string | null;
  instrument_id: string | null;
  side: string | null;
  order_type: string | null;
  quantity: number | null;
  filled_qty: number | null;
  avg_px: number | null;
  slippage: number | null;
  commissions: number;
  liquidity_side: string | null;
  status: string | null;
  timestamp: string | null;
}

export interface BacktestReportResponse {
  job: BacktestJob;
  has_report: boolean;
  quantstats_html: string | null;
  metrics: Record<string, unknown>;
  equity_curve: BacktestEquityPoint[];
  trades: BacktestTrade[];
  fills: BacktestFill[];
  report_error: string | null;
  created_at: string | null;
}

export interface BacktestCreateRequest {
  strategy_id: string;
  symbol?: string;
  timeframe?: string;
  start_date: string;
  end_date: string;
  initial_balance?: number;
  config?: Record<string, unknown>;
}

export interface BacktestListResponse {
  status?: string;
  message?: string;
  backtests: BacktestJob[];
  items?: BacktestJob[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
  next_cursor?: string | null;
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
  avg_px_close?: string;
  unrealized_pnl?: string;
  realized_pnl?: string;
  order_type?: string;
  status?: string;
  order_bucket?: string;
  price?: string;
  leaves_qty?: string;
  avg_px?: string;
  filled_qty?: string;
  reachable?: boolean;
}

export interface TradesResponse {
  positions: TradeRow[];
  closed_positions?: TradeRow[];
  orders: TradeRow[];
  past_orders?: TradeRow[];
  fills: TradeRow[];
  position_count?: number;
  closed_position_count?: number;
  order_count?: number;
  past_order_count?: number;
  fill_count?: number;
  total_positions?: number;
  total_closed_positions?: number;
  total_orders?: number;
  total_past_orders?: number;
  total_fills?: number;
  node_count?: number;
  limit?: number;
  offset?: number;
  has_more?: boolean;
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
  if (
    detail &&
    typeof detail === "object" &&
    !Array.isArray(detail) &&
    "message" in detail
  ) {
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
      detailOrEnvelope &&
      typeof detailOrEnvelope === "object" &&
      !Array.isArray(detailOrEnvelope)
        ? (detailOrEnvelope as ApiErrorDetail)
        : undefined;

    const nestedDetail =
      envelope?.detail &&
      typeof envelope.detail === "object" &&
      !Array.isArray(envelope.detail)
        ? (envelope.detail as ApiErrorDetail)
        : envelope;

    const resolvedMeta =
      meta && typeof meta === "object" && !Array.isArray(meta)
        ? (meta as ApiErrorMeta)
        : envelope?.meta &&
            typeof envelope.meta === "object" &&
            !Array.isArray(envelope.meta)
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
  const reqGen = authGeneration;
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
  if (
    res.status === 401 &&
    retryOnAuth !== false &&
    !AUTH_ENDPOINTS.has(normalizedPath) &&
    authGeneration === reqGen
  ) {
    const refreshed = await refreshSession();
    if (authGeneration !== reqGen) {
      throw new ApiError("Session changed.", 401);
    }
    if (refreshed) {
      return api<T>(path, {
        ...options,
        token: refreshed.access_token,
        retryOnAuth: false,
      });
    }
    if (authGeneration === reqGen) {
      invalidateSession(false);
      authFailureHandler?.();
    }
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

export interface StrategyPreset {
  id: string;
  strategy_id: string;
  name: string;
  config: Record<string, unknown>;
  created_at: string;
}

export interface NodeResultsMetrics {
  currency: string;
  total_trades: number;
  open_trades: number;
  closed_trades: number;
  placed_orders: number;
  open_orders: number;
  filled_orders: number;
  canceled_orders: number;
  rejected_orders: number;
  buy_orders: number;
  sell_orders: number;
  total_fills: number;
  winning_trades: number;
  losing_trades: number;
  breakeven_trades: number;
  win_rate_pct: number | null;
  loss_rate_pct: number | null;
  realized_pnl: number;
  unrealized_pnl: number;
  total_pnl: number;
  gross_profit: number;
  gross_loss: number;
  profit_factor: number | null;
  avg_trade_pnl: number | null;
  avg_win: number | null;
  avg_loss: number | null;
  largest_win: number | null;
  largest_loss: number | null;
  payoff_ratio: number | null;
  max_win_streak: number;
  max_loss_streak: number;
  total_commissions: number;
  avg_duration_seconds: number | null;
}

export interface NodeResultPosition {
  id: string | null;
  instrument_id: string | null;
  side: string;
  entry: string | null;
  status: string;
  outcome: string | null;
  quantity: string | null;
  avg_px_open: number | null;
  avg_px_close: number | null;
  realized_pnl: string | null;
  realized_pnl_num: number | null;
  unrealized_pnl: string | null;
  unrealized_pnl_num: number | null;
  realized_return: number | null;
  commissions: number;
  duration_seconds: number | null;
  opened_at: string | null;
  closed_at: string | null;
}

export interface NodeResultOrder {
  client_order_id: string | null;
  venue_order_id: string | null;
  position_id: string | null;
  instrument_id: string | null;
  side: string | null;
  order_type: string | null;
  status: string | null;
  bucket: string;
  quantity: string | null;
  filled_qty: string | null;
  leaves_qty: string | null;
  price: string | null;
  avg_px: number | null;
  commissions: number;
  timestamp: string | null;
}

export interface NodeResultFill {
  client_order_id: string | null;
  instrument_id: string | null;
  side: string | null;
  filled_qty: string | null;
  avg_px: number | null;
  status: string | null;
  timestamp: string | null;
}

export interface NodeResultBalance {
  account_id: string | null;
  account_type: string | null;
  currency: string | null;
  total: string | null;
  free: string | null;
  locked: string | null;
  total_num: number | null;
}

export interface NodeResultsResponse {
  node_id: string;
  strategy_slug: string;
  strategy_name: string;
  broker_adapter: string;
  trading_mode: string;
  status: string;
  reachable: boolean;
  snapshot_source: "live" | "cached" | "offline";
  captured_at: string;
  offline_reason: string | null;
  metrics: NodeResultsMetrics;
  open_positions: NodeResultPosition[];
  closed_positions: NodeResultPosition[];
  placed_orders: NodeResultOrder[];
  fills: NodeResultFill[];
  balances: NodeResultBalance[];
}

export interface NodeResourceLimits {
  min_cpu_cores: number;
  max_cpu_cores: number;
  step_cpu_cores: number;
  min_memory_mb: number;
  max_memory_mb: number;
  step_memory_mb: number;
  min_pids_limit: number;
  max_pids_limit: number;
  step_pids_limit: number;
}

export interface NodeResourcesResponse {
  node_id: string;
  cpu_cores: number;
  memory_mb: number;
  pids_limit: number;
  limits: NodeResourceLimits;
}

export type OverviewMode = "all" | "paper" | "live";
export type OverviewRange = "1h" | "24h" | "7d" | "30d" | "all";

export interface AccountEquityPoint {
  timestamp: string;
  equity: number;
  balance: number;
  realized_pnl: number;
  unrealized_pnl: number;
  return_pct: number;
  drawdown_pct: number;
  open_positions: number;
  running_nodes: number;
}

export interface AccountBrokerBalance {
  currency: string;
  total: number;
  free: number;
  locked: number;
}

export interface AccountBrokerBreakdown {
  account_key: string;
  label: string;
  broker_adapter: string;
  trading_mode: string;
  account_id: string | null;
  currency: string;
  balance: number;
  unrealized_pnl: number;
  equity: number;
  open_positions: number;
  node_count: number;
  balances: AccountBrokerBalance[];
}

export interface OverviewNodeSummary {
  node_id: string;
  strategy_slug: string;
  strategy_name: string;
  broker_adapter: string;
  trading_mode: string;
  status: string;
  reachable: boolean;
  snapshot_source: string;
  instrument_id: string | null;
  currency: string;
  open_positions: number;
  open_orders: number;
  total_fills: number;
  realized_pnl: number;
  unrealized_pnl: number;
  total_pnl: number;
  win_rate_pct: number | null;
  created_at: string | null;
}

export interface AccountOverviewSummary {
  currency: string;
  equity: number;
  balance: number;
  realized_pnl: number;
  unrealized_pnl: number;
  total_pnl: number;
  total_commissions: number;
  equity_change: number;
  equity_change_pct: number;
  max_drawdown_pct: number;
  open_positions: number;
  open_orders: number;
  closed_trades: number;
  winning_trades: number;
  losing_trades: number;
  win_rate_pct: number | null;
  profit_factor: number | null;
  total_fills: number;
  total_nodes: number;
  running_nodes: number;
  ready_nodes: number;
  stopped_nodes: number;
  reachable_nodes: number;
  max_trading_nodes: number;
}

export interface AccountOverviewResponse {
  mode: OverviewMode;
  range: OverviewRange;
  summary: AccountOverviewSummary;
  equity_curve: AccountEquityPoint[];
  accounts: AccountBrokerBreakdown[];
  nodes: OverviewNodeSummary[];
  captured_at: string;
}

export interface KillSwitchRequest {
  mode: OverviewMode;
  close_positions: boolean;
  stop_containers: boolean;
}

export interface KillSwitchNodeResult {
  node_id: string;
  strategy_name: string;
  trading_mode: string;
  previous_status: string;
  new_status: string;
  ok: boolean;
  message: string;
}

export interface KillSwitchResponse {
  status: string;
  message: string;
  mode: string;
  close_positions: boolean;
  stop_containers: boolean;
  targeted_count: number;
  succeeded_count: number;
  failed_count: number;
  results: KillSwitchNodeResult[];
  executed_at: string;
}
