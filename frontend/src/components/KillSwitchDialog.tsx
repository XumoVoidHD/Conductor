import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, OctagonAlert, ShieldAlert } from "lucide-react";
import { toast } from "sonner";
import { StatusBadge, TradingModeBadge } from "@/components/dashboard/shared";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  api,
  ApiError,
  type KillSwitchResponse,
  type OverviewMode,
  type OverviewNodeSummary,
} from "@/lib/api";

export function KillSwitchDialog({
  open,
  onOpenChange,
  mode,
  nodes,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  mode: OverviewMode;
  nodes: OverviewNodeSummary[];
}) {
  const qc = useQueryClient();
  const [targetMode, setTargetMode] = useState<OverviewMode>(mode);
  const [closePositions, setClosePositions] = useState(true);
  const [stopContainers, setStopContainers] = useState(false);

  useEffect(() => {
    if (open) {
      setTargetMode(mode);
      setClosePositions(true);
      setStopContainers(false);
    }
  }, [open, mode]);

  const affectedNodes = nodes.filter(
    (n) =>
      String(n.status).toLowerCase() !== "stopped" &&
      (targetMode === "all" || n.trading_mode.toLowerCase() === targetMode),
  );

  const killMutation = useMutation({
    mutationFn: () =>
      api<KillSwitchResponse>("/api/v1/nodes/kill-switch", {
        method: "POST",
        body: JSON.stringify({
          mode: targetMode,
          close_positions: closePositions,
          stop_containers: stopContainers,
        }),
      }),
    onSuccess: (res) => {
      if (res.failed_count === 0) {
        toast.success(res.message);
      } else {
        toast.warning(res.message);
      }
      void qc.invalidateQueries({ queryKey: ["overview"] });
      void qc.invalidateQueries({ queryKey: ["nodes"] });
      void qc.invalidateQueries({ queryKey: ["trades"] });
      void qc.invalidateQueries({ queryKey: ["node-metrics"] });
      onOpenChange(false);
    },
    onError: (err) => {
      toast.error(
        err instanceof ApiError ? err.message : "Failed to execute kill switch",
      );
    },
  });

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg border-destructive/30">
        <DialogHeader className="border-destructive/20 bg-destructive/[0.06]">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-destructive/40 bg-destructive/15 text-destructive">
              <OctagonAlert className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <DialogTitle className="text-destructive">
                Emergency Kill Switch
              </DialogTitle>
            </div>
          </div>
          <DialogDescription>
            Immediately stop all active strategies in the selected scope. Open
            orders and positions can be flattened simultaneously before halting.
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 overflow-y-auto px-6 py-5">
          <div className="space-y-2">
            <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
              Scope
            </span>
            <div className="flex items-center gap-1.5">
              {(
                [
                  ["all", "All modes"],
                  ["paper", "Paper only"],
                  ["live", "Live only"],
                ] as const
              ).map(([m, label]) => (
                <button
                  key={m}
                  type="button"
                  disabled={killMutation.isPending}
                  onClick={() => setTargetMode(m)}
                  className={
                    targetMode === m
                      ? "rounded-lg border border-destructive/40 bg-destructive/15 px-3 py-1.5 text-xs font-medium text-destructive transition-colors cursor-pointer"
                      : "rounded-lg border border-white/10 bg-white/[0.04] px-3 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:border-white/20 hover:bg-white/[0.08] hover:text-foreground cursor-pointer"
                  }
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-3 rounded-xl border border-white/10 bg-white/[0.03] p-4">
            <Checkbox
              checked={closePositions}
              disabled={killMutation.isPending}
              onCheckedChange={setClosePositions}
              label="Cancel all open orders and market-close all open positions"
            />
            <Checkbox
              checked={stopContainers}
              disabled={killMutation.isPending}
              onCheckedChange={setStopContainers}
              label="Also stop Docker node containers after halting strategies"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span className="font-medium uppercase tracking-wider">
                Targeted deployments ({affectedNodes.length})
              </span>
              {affectedNodes.some((n) => n.open_positions > 0 || n.open_orders > 0) && (
                <span className="flex items-center gap-1 text-amber-400">
                  <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                  Active exposure detected
                </span>
              )}
            </div>
            {affectedNodes.length === 0 ? (
              <div className="rounded-xl border border-dashed border-white/10 bg-white/[0.02] px-4 py-4 text-center text-xs text-muted-foreground">
                No active deployments match{" "}
                <span className="font-medium text-foreground">
                  {targetMode === "all" ? "any mode" : `${targetMode} mode`}
                </span>
                .
              </div>
            ) : (
              <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                {affectedNodes.map((n) => (
                  <div
                    key={n.node_id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-white/10 bg-white/[0.03] px-3 py-2 text-xs"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <code className="shrink-0 font-mono text-[11px] text-accent">
                        {n.node_id}
                      </code>
                      <span className="truncate font-medium text-foreground">
                        {n.strategy_name || n.strategy_slug}
                      </span>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      {(n.open_positions > 0 || n.open_orders > 0) && (
                        <span className="font-mono text-[11px] text-amber-300">
                          {n.open_positions} pos · {n.open_orders} ord
                        </span>
                      )}
                      <TradingModeBadge mode={n.trading_mode} />
                      <StatusBadge status={n.status} />
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-white/[0.08] bg-white/[0.02] px-6 py-4">
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={killMutation.isPending}
            onClick={() => onOpenChange(false)}
          >
            Cancel
          </Button>
          <Button
            type="button"
            variant="destructive"
            size="sm"
            disabled={killMutation.isPending || affectedNodes.length === 0}
            onClick={() => killMutation.mutate()}
          >
            {killMutation.isPending ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <OctagonAlert className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Execute Kill Switch ({affectedNodes.length})
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
