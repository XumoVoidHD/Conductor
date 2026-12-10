import { BarChart3, FileText, Loader2, Pause, Play, Plus, Server } from "lucide-react";
import { WorkerActionsMenu } from "@/components/WorkerActionsMenu";
import { NodeResourceMeters } from "@/components/dashboard/NodeResourceMeters";
import {
  LoadingRows,
  StatusBadge,
  TradingModeBadge,
  type NodeAction,
} from "@/components/dashboard/shared";
import { SectionAnchor } from "@/components/layout/metrics";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
} from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableEmpty,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { NodeResourceMetrics, TradingNode } from "@/lib/api";

export interface NodesSectionProps {
  nodes: TradingNode[];
  nodeMetrics: Record<string, NodeResourceMetrics>;
  isLoading: boolean;
  filterNode: string;
  pendingActions: Record<string, NodeAction>;
  atLimit: boolean;
  onOpenDeploy: () => void;
  onNodeAction: (action: NodeAction, nodeId: string) => void;
  onOpenResults: (nodeId: string) => void;
  onOpenLogs: (nodeId: string) => void;
  onOpenResize: (nodeId: string) => void;
}

export function NodesSection({
  nodes,
  nodeMetrics,
  isLoading,
  filterNode,
  pendingActions,
  atLimit,
  onOpenDeploy,
  onNodeAction,
  onOpenResults,
  onOpenLogs,
  onOpenResize,
}: NodesSectionProps) {
  return (
    <SectionAnchor id="nodes">
      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 border-b-0 pb-6">
          <div>
            <h1 className="page-heading">Deployments</h1>
            <CardDescription>
              Deploy and manage running or stopped strategies.
            </CardDescription>
          </div>
          <Button
            size="sm"
            disabled={atLimit}
            onClick={onOpenDeploy}
            title={atLimit ? "Delete a deployment to free a slot" : undefined}
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
            Deploy
          </Button>
        </CardHeader>
        <CardContent className="pt-0">
          <Table className={nodes.length > 0 ? "min-w-[1080px]" : "table-fixed [&_thead]:hidden"}>
            <TableHeader>
              <TableRow>
                <TableHead>Deployment</TableHead>
                <TableHead>Strategy</TableHead>
                <TableHead>Mode</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>Resources</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {isLoading ? (
                <LoadingRows cols={6} />
              ) : nodes.length === 0 ? (
                <TableEmpty colSpan={6}>
                  <span className="empty-state-icon mx-auto mb-3"><Server className="h-5 w-5" aria-hidden="true" /></span>
                  <span className="block font-medium text-foreground">{filterNode ? "No matching deployments" : "Your fleet starts here"}</span>
                  <span className="mt-1 block text-xs">{filterNode ? "Choose another deployment to see its status." : "Deploy a strategy to monitor its status, resources, and results."}</span>
                  {!filterNode && <Button size="sm" className="mt-4" onClick={onOpenDeploy} disabled={atLimit}><Plus className="h-3.5 w-3.5" aria-hidden="true" />Deploy strategy</Button>}
                </TableEmpty>
              ) : (
                nodes.map((n) => {
                  const pendingAction = pendingActions[n.node_id];
                  const rowBusy = Boolean(pendingAction);
                  return (
                  <TableRow key={n.node_id}>
                    <TableCell>
                      <code className="break-all font-mono text-xs text-foreground">
                        {n.node_id}
                      </code>
                    </TableCell>
                    <TableCell>{n.strategy_name || n.strategy_slug}</TableCell>
                    <TableCell>
                      <TradingModeBadge mode={n.trading_mode} />
                    </TableCell>
                    <TableCell>
                      <StatusBadge
                        status={
                          pendingAction === "delete"
                            ? "Deleting"
                            : n.status || (n.alive ? "Ready" : "Stopped")
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <NodeResourceMeters
                        metrics={nodeMetrics[n.node_id]}
                        isOffline={
                          !n.alive &&
                          String(n.status).toLowerCase() === "stopped"
                        }
                      />
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap justify-end gap-1">
                        {String(n.status).toLowerCase() !== "running" && (
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => onNodeAction("run", n.node_id)}
                            disabled={rowBusy}
                          >
                            {pendingAction === "run" ? (
                              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                            ) : (
                              <Play className="h-3 w-3" />
                            )}
                            Run
                          </Button>
                        )}
                        {String(n.status).toLowerCase() === "running" && (
                          <Button
                            size="sm"
                            variant="outline"
                            onClick={() => onNodeAction("halt", n.node_id)}
                            disabled={rowBusy}
                          >
                            {pendingAction === "halt" ? (
                              <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
                            ) : (
                              <Pause className="h-3 w-3" />
                            )}
                            Halt
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => onOpenResults(n.node_id)}
                        >
                          <BarChart3 className="h-3 w-3" />
                          Results
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => onOpenLogs(n.node_id)}
                        >
                          <FileText className="h-3 w-3" />
                          Logs
                        </Button>
                        <WorkerActionsMenu
                          disabled={rowBusy}
                          onAction={(action) => onNodeAction(action, n.node_id)}
                          onResize={() => onOpenResize(n.node_id)}
                        />
                      </div>
                    </TableCell>
                  </TableRow>
                  );
                })
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>
    </SectionAnchor>
  );
}
