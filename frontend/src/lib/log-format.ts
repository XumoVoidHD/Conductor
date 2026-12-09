export type LogKind = "error" | "warning" | "buy" | "sell" | "info" | "system";

export interface LogLine {
  text: string;
  kind: LogKind;
}

const ANSI_ESCAPE_RE = /\u001b\[[0-9;]*[A-Za-z]/g;

const ERROR_LEVELS = new Set(["ERROR", "CRITICAL", "FATAL"]);
const WARNING_LEVELS = new Set(["WARNING", "WARN"]);

const ERROR_TEXT_RE =
  /(?:^Error:|\[(ERR|ERROR|CRIT|CRITICAL|FATAL)\]|\b(ERROR|CRITICAL|FATAL)\b|Traceback \(most recent call last\):|\b[A-Za-z_]*Error:)/i;
const WARNING_TEXT_RE = /(?:\[(WRN|WARN|WARNING)\]|\b(WARN|WARNING)\b|^Warning:)/i;
const EXPLICIT_ORDER_SIDE_RE = /\b(?:OrderSide\.|side\s*=\s*|order_side\s*=\s*)(BUY|SELL)\b/i;
const BUY_WORD_RE = /\bBUY\b/i;
const SELL_WORD_RE = /\bSELL\b/i;

export function stripAnsi(text: string): string {
  return text.replace(ANSI_ESCAPE_RE, "");
}

export function classifyLogLine(text: string, level?: string): LogKind {
  const clean = stripAnsi(text);
  const normLevel = level?.trim().toUpperCase();

  if ((normLevel && ERROR_LEVELS.has(normLevel)) || ERROR_TEXT_RE.test(clean)) {
    return "error";
  }

  if ((normLevel && WARNING_LEVELS.has(normLevel)) || WARNING_TEXT_RE.test(clean)) {
    return "warning";
  }

  const explicitSide = EXPLICIT_ORDER_SIDE_RE.exec(clean);
  if (explicitSide) {
    return explicitSide[1].toUpperCase() === "BUY" ? "buy" : "sell";
  }

  const hasBuy = BUY_WORD_RE.test(clean);
  const hasSell = SELL_WORD_RE.test(clean);
  if (hasBuy && !hasSell) {
    return "buy";
  }
  if (hasSell && !hasBuy) {
    return "sell";
  }

  return "info";
}

export function logLineClassName(kind: LogKind): string {
  switch (kind) {
    case "buy":
      return "text-emerald-400";
    case "sell":
      return "text-rose-400";
    case "warning":
      return "text-amber-400";
    case "error":
      return "bg-red-500/10 text-red-400 font-medium";
    case "system":
      return "text-muted-foreground italic";
    case "info":
    default:
      return "text-foreground/85";
  }
}
