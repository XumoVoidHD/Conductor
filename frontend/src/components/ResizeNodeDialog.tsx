import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Cpu,
  Layers,
  Loader2,
  MemoryStick,
  RotateCcw,
  SlidersHorizontal,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Slider } from "@/components/ui/slider";
import {
  api,
  ApiError,
  type NodeResourceLimits,
  type NodeResourcesResponse,
} from "@/lib/api";

const DEFAULT_LIMITS: NodeResourceLimits = {
  min_cpu_cores: 0.25,
  max_cpu_cores: 2.0,
  step_cpu_cores: 0.25,
  min_memory_mb: 256,
  max_memory_mb: 4096,
  step_memory_mb: 128,
  min_pids_limit: 64,
  max_pids_limit: 1024,
  step_pids_limit: 32,
};

function formatRam(mb: number): string {
  if (mb >= 1024 && mb % 1024 === 0) return `${mb / 1024} GB`;
  if (mb >= 1024) return `${(mb / 1024).toFixed(2).replace(/\.?0+$/, "")} GB`;
  return `${mb} MB`;
}

function clampStep(value: number, min: number, max: number, step: number): number {
  const clamped = Math.min(max, Math.max(min, value));
  const steps = Math.round((clamped - min) / step);
  return Number((min + steps * step).toFixed(4));
}

export function ResizeNodeDialog({
  nodeId,
  open,
  onOpenChange,
}: {
  nodeId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const qc = useQueryClient();

  const resourcesQuery = useQuery({
    queryKey: ["node-resources", nodeId],
    queryFn: () =>
      api<NodeResourcesResponse>(
        `/api/v1/nodes/${encodeURIComponent(nodeId!)}/resources`,
      ),
    enabled: open && Boolean(nodeId),
  });

  const limits = resourcesQuery.data?.limits ?? DEFAULT_LIMITS;
  const currentCpu = resourcesQuery.data?.cpu_cores ?? 1.0;
  const currentMem = resourcesQuery.data?.memory_mb ?? 1024;
  const currentPids = resourcesQuery.data?.pids_limit ?? 256;

  const [cpuCores, setCpuCores] = useState(1.0);
  const [memoryMb, setMemoryMb] = useState(1024);
  const [pidsLimit, setPidsLimit] = useState(256);

  useEffect(() => {
    if (resourcesQuery.data) {
      setCpuCores(resourcesQuery.data.cpu_cores);
      setMemoryMb(resourcesQuery.data.memory_mb);
      setPidsLimit(resourcesQuery.data.pids_limit);
    }
  }, [resourcesQuery.data, open]);

  const resizeMutation = useMutation({
    mutationFn: () =>
      api<NodeResourcesResponse>(
        `/api/v1/nodes/${encodeURIComponent(nodeId!)}/resources`,
        {
          method: "PATCH",
          body: JSON.stringify({
            cpu_cores: cpuCores,
            memory_mb: memoryMb,
            pids_limit: pidsLimit,
          }),
        },
      ),
    onSuccess: (updated) => {
      toast.success(
        `Resized ${updated.node_id}: ${updated.cpu_cores.toFixed(2)} CPU · ${formatRam(updated.memory_mb)} · ${updated.pids_limit} PIDs`,
      );
      qc.setQueryData(["node-resources", nodeId], updated);
      void qc.invalidateQueries({ queryKey: ["node-metrics"] });
      onOpenChange(false);
    },
    onError: (err) => {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to resize container",
      );
    },
  });

  const hasChanges =
    Math.abs(cpuCores - currentCpu) > 0.001 ||
    memoryMb !== currentMem ||
    pidsLimit !== currentPids;

  const presets = [
    {
      label: "Compact",
      cpu: clampStep(0.5, limits.min_cpu_cores, limits.max_cpu_cores, limits.step_cpu_cores),
      mem: clampStep(512, limits.min_memory_mb, limits.max_memory_mb, limits.step_memory_mb),
      pids: clampStep(128, limits.min_pids_limit, limits.max_pids_limit, limits.step_pids_limit),
    },
    {
      label: "Standard",
      cpu: clampStep(1.0, limits.min_cpu_cores, limits.max_cpu_cores, limits.step_cpu_cores),
      mem: clampStep(1024, limits.min_memory_mb, limits.max_memory_mb, limits.step_memory_mb),
      pids: clampStep(256, limits.min_pids_limit, limits.max_pids_limit, limits.step_pids_limit),
    },
    {
      label: "Performance",
      cpu: clampStep(2.0, limits.min_cpu_cores, limits.max_cpu_cores, limits.step_cpu_cores),
      mem: clampStep(2048, limits.min_memory_mb, limits.max_memory_mb, limits.step_memory_mb),
      pids: clampStep(512, limits.min_pids_limit, limits.max_pids_limit, limits.step_pids_limit),
    },
  ];

  const busy = resourcesQuery.isLoading || resizeMutation.isPending;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-accent/25 bg-accent/10 text-accent">
              <SlidersHorizontal className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <DialogTitle>Resize container</DialogTitle>
              {nodeId && (
                <code className="rounded-md border border-white/10 bg-white/[0.05] px-2 py-0.5 font-mono text-[11px] text-accent">
                  {nodeId}
                </code>
              )}
            </div>
          </div>
          <DialogDescription>
            Adjust live Docker CPU, RAM, and process limits in-place without
            restarting your strategy.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto px-6 py-5">
          {resourcesQuery.isError ? (
            <div className="rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
              {resourcesQuery.error instanceof ApiError
                ? resourcesQuery.error.message
                : "Unable to load container resource limits."}
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Quick presets
                </span>
                <div className="flex items-center gap-1.5">
                  {presets.map((preset) => {
                    const active =
                      Math.abs(cpuCores - preset.cpu) < 0.001 &&
                      memoryMb === preset.mem &&
                      pidsLimit === preset.pids;
                    return (
                      <button
                        key={preset.label}
                        type="button"
                        disabled={busy}
                        onClick={() => {
                          setCpuCores(preset.cpu);
                          setMemoryMb(preset.mem);
                          setPidsLimit(preset.pids);
                        }}
                        className={
                          active
                            ? "rounded-lg border border-accent/40 bg-accent/15 px-2.5 py-1 text-xs font-medium text-accent transition-colors"
                            : "rounded-lg border border-white/10 bg-white/[0.04] px-2.5 py-1 text-xs font-medium text-muted-foreground transition-colors hover:border-white/20 hover:bg-white/[0.08] hover:text-foreground disabled:opacity-40"
                        }
                      >
                        {preset.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* CPU Slider */}
              <div className="space-y-2.5 rounded-xl border border-white/10 bg-white/[0.03] p-4">
                <div className="flex items-center justify-between gap-3">
                  <label
                    htmlFor="resize-cpu-slider"
                    className="flex items-center gap-2 text-sm font-medium text-foreground"
                  >
                    <Cpu className="h-4 w-4 text-sky-400" aria-hidden="true" />
                    CPU Limit
                  </label>
                  <div className="flex items-center gap-2 font-mono text-xs tabular-nums">
                    {Math.abs(cpuCores - currentCpu) > 0.001 && (
                      <span className="text-muted-foreground line-through">
                        {currentCpu.toFixed(2)}
                      </span>
                    )}
                    <span className="rounded-md border border-sky-400/30 bg-sky-400/10 px-2 py-0.5 font-semibold text-sky-300">
                      {cpuCores.toFixed(2)} {cpuCores === 1 ? "core" : "cores"}
                    </span>
                  </div>
                </div>
                <Slider
                  id="resize-cpu-slider"
                  aria-label="CPU limit in cores"
                  tone="sky"
                  value={cpuCores}
                  min={limits.min_cpu_cores}
                  max={limits.max_cpu_cores}
                  step={limits.step_cpu_cores}
                  disabled={busy}
                  onChange={setCpuCores}
                />
                <div className="flex justify-between font-mono text-[11px] text-muted-foreground">
                  <span>{limits.min_cpu_cores.toFixed(2)} core</span>
                  <span>Max {limits.max_cpu_cores.toFixed(2)} cores</span>
                </div>
              </div>

              {/* Memory Slider */}
              <div className="space-y-2.5 rounded-xl border border-white/10 bg-white/[0.03] p-4">
                <div className="flex items-center justify-between gap-3">
                  <label
                    htmlFor="resize-memory-slider"
                    className="flex items-center gap-2 text-sm font-medium text-foreground"
                  >
                    <MemoryStick
                      className="h-4 w-4 text-amber-400"
                      aria-hidden="true"
                    />
                    Memory Limit
                  </label>
                  <div className="flex items-center gap-2 font-mono text-xs tabular-nums">
                    {memoryMb !== currentMem && (
                      <span className="text-muted-foreground line-through">
                        {formatRam(currentMem)}
                      </span>
                    )}
                    <span className="rounded-md border border-amber-400/30 bg-amber-400/10 px-2 py-0.5 font-semibold text-amber-300">
                      {formatRam(memoryMb)}
                    </span>
                  </div>
                </div>
                <Slider
                  id="resize-memory-slider"
                  aria-label="Memory limit in megabytes"
                  tone="amber"
                  value={memoryMb}
                  min={limits.min_memory_mb}
                  max={limits.max_memory_mb}
                  step={limits.step_memory_mb}
                  disabled={busy}
                  onChange={setMemoryMb}
                />
                <div className="flex justify-between font-mono text-[11px] text-muted-foreground">
                  <span>{formatRam(limits.min_memory_mb)}</span>
                  <span>Max {formatRam(limits.max_memory_mb)}</span>
                </div>
              </div>

              {/* PIDs Slider */}
              <div className="space-y-2.5 rounded-xl border border-white/10 bg-white/[0.03] p-4">
                <div className="flex items-center justify-between gap-3">
                  <label
                    htmlFor="resize-pids-slider"
                    className="flex items-center gap-2 text-sm font-medium text-foreground"
                  >
                    <Layers
                      className="h-4 w-4 text-emerald-400"
                      aria-hidden="true"
                    />
                    PIDs Limit
                  </label>
                  <div className="flex items-center gap-2 font-mono text-xs tabular-nums">
                    {pidsLimit !== currentPids && (
                      <span className="text-muted-foreground line-through">
                        {currentPids}
                      </span>
                    )}
                    <span className="rounded-md border border-emerald-400/30 bg-emerald-400/10 px-2 py-0.5 font-semibold text-emerald-300">
                      {pidsLimit} procs
                    </span>
                  </div>
                </div>
                <Slider
                  id="resize-pids-slider"
                  aria-label="Maximum processes (PIDs limit)"
                  tone="emerald"
                  value={pidsLimit}
                  min={limits.min_pids_limit}
                  max={limits.max_pids_limit}
                  step={limits.step_pids_limit}
                  disabled={busy}
                  onChange={setPidsLimit}
                />
                <div className="flex justify-between font-mono text-[11px] text-muted-foreground">
                  <span>{limits.min_pids_limit} procs</span>
                  <span>Max {limits.max_pids_limit} procs</span>
                </div>
              </div>
            </>
          )}
        </div>

        <div className="flex items-center justify-between gap-2 border-t border-white/[0.08] bg-white/[0.02] px-6 py-4">
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={!hasChanges || busy}
            onClick={() => {
              setCpuCores(currentCpu);
              setMemoryMb(currentMem);
              setPidsLimit(currentPids);
            }}
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Reset
          </Button>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={resizeMutation.isPending}
              onClick={() => onOpenChange(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!hasChanges || busy || resourcesQuery.isError}
              onClick={() => resizeMutation.mutate()}
            >
              {resizeMutation.isPending && (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              )}
              Apply resize
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
