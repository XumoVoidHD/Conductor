import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function wsBaseUrl(httpBase: string): string {
  if (!httpBase) {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}`;
  }
  return httpBase.replace(/^http/i, (s) => (s.toLowerCase() === "https" ? "wss" : "ws"));
}

export function sideTone(side?: string): "buy" | "sell" | "neutral" {
  const s = String(side || "").toLowerCase();
  if (s.includes("buy") || s.includes("long")) return "buy";
  if (s.includes("sell") || s.includes("short")) return "sell";
  return "neutral";
}

export function parsePnlNumber(value?: string | number | null): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (value == null) return null;
  const cleaned = String(value).trim().replace(/,/g, "");
  const match = cleaned.match(/^[+-]?(?:\d+\.?\d*|\.\d+)/);
  if (!match) return null;
  const parsed = Number(match[0]);
  return Number.isFinite(parsed) ? parsed : null;
}

export function pnlTone(
  value?: string | number | null,
): "positive" | "negative" | "neutral" {
  const n = parsePnlNumber(value);
  if (n === null || n === 0) return "neutral";
  return n > 0 ? "positive" : "negative";
}

export function statusTone(
  status?: string,
): "running" | "ready" | "pending" | "stopped" | "destructive" {
  const s = String(status || "").toLowerCase();
  if (s === "running") return "running";
  if (s === "ready") return "ready";
  if (s === "deleting") return "destructive";
  if (["starting", "stopping", "restarting", "initializing"].includes(s)) {
    return "pending";
  }
  return "stopped";
}
