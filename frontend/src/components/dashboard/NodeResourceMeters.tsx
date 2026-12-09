import { Cpu, MemoryStick, Network } from "lucide-react";
import { VerticalProgress } from "@/components/ui/vertical-progress";
import type { NodeResourceMetrics } from "@/lib/api";

function formatMemory(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 MB";
  const gb = bytes / (1024 * 1024 * 1024);
  if (gb >= 1) return `${gb.toFixed(gb >= 10 ? 1 : 2)} GB`;
  const mb = bytes / (1024 * 1024);
  return `${mb >= 100 ? Math.round(mb) : mb.toFixed(mb >= 10 ? 0 : 1)} MB`;
}

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  if (bytes >= 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024 * 1024)).toFixed(1)} GB`;
  }
  if (bytes >= 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }
  if (bytes >= 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${Math.round(bytes)} B`;
}

function formatRate(bps: number): string {
  if (!Number.isFinite(bps) || bps <= 0) return "0 B/s";
  if (bps >= 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(1)} MB/s`;
  if (bps >= 1024) return `${(bps / 1024).toFixed(1)} KB/s`;
  return `${Math.round(bps)} B/s`;
}

function barFill(pct: number): number {
  if (!Number.isFinite(pct) || pct <= 0) return 0;
  return Math.min(100, Math.max(6, pct));
}

function networkFillPercent(metrics: NodeResourceMetrics): number {
  if (metrics.network_bps !== null && metrics.network_bps !== undefined) {
    if (metrics.network_bps <= 0) return 0;
    // Log scale: 1 KB/s -> ~43%, 100 KB/s -> ~71%, 10 MB/s -> 100%
    const pct = (Math.log10(1 + metrics.network_bps) / 7) * 100;
    return barFill(pct);
  }
  const total = metrics.network_rx_bytes + metrics.network_tx_bytes;
  if (total <= 0) return 0;
  // First-poll fallback on cumulative bytes (up to 1 GB)
  const pct = (Math.log10(1 + total) / 9) * 100;
  return barFill(pct);
}

export function NodeResourceMeters({
  metrics,
  isOffline,
}: {
  metrics?: NodeResourceMetrics;
  isOffline?: boolean;
}) {
  if (!metrics || isOffline) {
    return (
      <div
        className="flex items-center gap-4 text-muted-foreground/50"
        aria-label="Resource metrics unavailable"
      >
        <div className="flex items-center gap-1.5" title="CPU: unavailable">
          <VerticalProgress value={0} aria-label="CPU usage" />
          <Cpu className="h-3.5 w-3.5 text-sky-400/40" aria-hidden="true" />
          <span className="font-mono text-[11px]">—</span>
        </div>
        <div className="flex items-center gap-1.5" title="Memory: unavailable">
          <VerticalProgress value={0} aria-label="Memory usage" />
          <MemoryStick
            className="h-3.5 w-3.5 text-amber-400/40"
            aria-hidden="true"
          />
          <span className="font-mono text-[11px]">—</span>
        </div>
        <div className="flex items-center gap-1.5" title="Network: unavailable">
          <VerticalProgress value={0} aria-label="Network usage" />
          <Network
            className="h-3.5 w-3.5 text-emerald-400/40"
            aria-hidden="true"
          />
          <span className="font-mono text-[11px]">—</span>
        </div>
      </div>
    );
  }

  const cpuVal = Math.max(0, metrics.cpu_percent);
  const cpuLabel = `${cpuVal >= 10 ? cpuVal.toFixed(0) : cpuVal.toFixed(1)}%`;
  const cpuFill = barFill(cpuVal);

  const memLabel = formatMemory(metrics.memory_usage_bytes);
  const memFill = barFill(metrics.memory_percent);
  const memTooltip =
    metrics.memory_limit_bytes > 0
      ? `Memory: ${memLabel} / ${formatMemory(metrics.memory_limit_bytes)} (${metrics.memory_percent.toFixed(1)}%)`
      : `Memory: ${memLabel}`;

  const hasRate =
    metrics.network_bps !== null && metrics.network_bps !== undefined;
  const totalNet = metrics.network_rx_bytes + metrics.network_tx_bytes;
  const netLabel = hasRate
    ? formatRate(metrics.network_bps!)
    : formatBytes(totalNet);
  const netFill = networkFillPercent(metrics);
  const netTooltip = hasRate
    ? `Network: ${formatRate(metrics.network_bps!)} (RX ${formatRate(metrics.network_rx_bps ?? 0)} · TX ${formatRate(metrics.network_tx_bps ?? 0)} · Total ${formatBytes(totalNet)})`
    : `Network I/O: ${formatBytes(totalNet)} (RX ${formatBytes(metrics.network_rx_bytes)} · TX ${formatBytes(metrics.network_tx_bytes)})`;

  return (
    <div className="flex items-center gap-4">
      <div
        className="flex items-center gap-1.5"
        title={`CPU: ${cpuVal.toFixed(2)}%`}
      >
        <VerticalProgress
          value={cpuFill}
          indicatorClassName="bg-sky-400 shadow-[0_0_8px_rgba(56,189,248,0.45)]"
          aria-label={`CPU usage ${cpuLabel}`}
        />
        <Cpu className="h-3.5 w-3.5 shrink-0 text-sky-400" aria-hidden="true" />
        <span className="min-w-[3.1rem] font-mono text-[11px] tabular-nums text-foreground/90">
          {cpuLabel}
        </span>
      </div>

      <div className="flex items-center gap-1.5" title={memTooltip}>
        <VerticalProgress
          value={memFill}
          indicatorClassName="bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.45)]"
          aria-label={`Memory usage ${memLabel}`}
        />
        <MemoryStick
          className="h-3.5 w-3.5 shrink-0 text-amber-400"
          aria-hidden="true"
        />
        <span className="min-w-[3.6rem] font-mono text-[11px] tabular-nums text-foreground/90">
          {memLabel}
        </span>
      </div>

      <div className="flex items-center gap-1.5" title={netTooltip}>
        <VerticalProgress
          value={netFill}
          indicatorClassName="bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.45)]"
          aria-label={`Network usage ${netLabel}`}
        />
        <Network
          className="h-3.5 w-3.5 shrink-0 text-emerald-400"
          aria-hidden="true"
        />
        <span className="min-w-[4.2rem] font-mono text-[11px] tabular-nums text-foreground/90">
          {netLabel}
        </span>
      </div>
    </div>
  );
}
