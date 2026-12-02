import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { api, API_BASE } from "@/lib/api";
import { wsBaseUrl } from "@/lib/utils";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface LogDialogProps {
  nodeId: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function LogDialog({ nodeId, open, onOpenChange }: LogDialogProps) {
  const [lines, setLines] = useState<string[]>([]);
  const [status, setStatus] = useState("Connecting…");
  const bodyRef = useRef<HTMLPreElement>(null);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!open || !nodeId) return;

    let cancelled = false;
    setLines([]);
    setStatus("Authorizing log stream…");

    void (async () => {
      try {
        const { ticket } = await api<{ ticket: string; expires_in: number }>(
          "/api/v1/auth/ws-ticket",
          {
            method: "POST",
            body: JSON.stringify({ node_id: nodeId }),
          },
        );
        if (cancelled) return;

        setStatus("Loading container logs…");

        const url = `${wsBaseUrl(API_BASE)}/api/v1/nodes/${encodeURIComponent(nodeId)}/logs/stream?ticket=${encodeURIComponent(ticket)}`;
        const ws = new WebSocket(url);
        socketRef.current = ws;

        ws.onopen = () => {
          if (!cancelled) setStatus("Streaming");
        };
        ws.onmessage = (event) => {
          if (cancelled) return;
          try {
            const payload = JSON.parse(event.data as string) as {
              type?: string;
              line?: string;
              error?: string;
            };
            if (payload.error) {
              setLines((prev) => [...prev.slice(-499), `Error: ${payload.error}`]);
              return;
            }
            if (payload.type === "connected") {
              setLines((prev) => [...prev.slice(-499), `Streaming logs for ${nodeId}`]);
              return;
            }
            if (payload.type === "log" && payload.line) {
              setLines((prev) => [...prev.slice(-499), payload.line!]);
            }
          } catch {
            setLines((prev) => [...prev.slice(-499), String(event.data)]);
          }
        };
        ws.onerror = () => {
          if (!cancelled) setStatus("Connection failed");
        };
        ws.onclose = () => {
          if (socketRef.current === ws) {
            socketRef.current = null;
          }
          if (cancelled) return;
          setLines((prev) => [...prev.slice(-499), "— stream closed —"]);
          setStatus("Closed");
        };
      } catch (err) {
        if (!cancelled) {
          const message =
            err instanceof Error && err.message
              ? err.message
              : "Failed to authorize log stream";
          setStatus(message);
          setLines((prev) => [...prev.slice(-499), `Error: ${message}`]);
        }
      }
    })();

    return () => {
      cancelled = true;
      socketRef.current?.close();
      socketRef.current = null;
    };
  }, [open, nodeId]);

  useEffect(() => {
    if (bodyRef.current) {
      bodyRef.current.scrollTop = bodyRef.current.scrollHeight;
    }
  }, [lines]);

  const streaming = status === "Streaming";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex flex-col">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            Node logs
            {streaming ? (
              <span className="inline-flex items-center gap-1.5 rounded-full border border-success/30 bg-success/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-success">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" aria-hidden="true" />
                Live
              </span>
            ) : null}
          </DialogTitle>
          <DialogDescription>
            {nodeId ? (
              <>
                <code className="rounded-md border border-white/10 bg-white/[0.05] px-1.5 py-0.5 font-mono text-xs text-accent">
                  {nodeId}
                </code>
                <span className="mx-2 text-white/20">·</span>
                {status}
              </>
            ) : (
              "Select a node"
            )}
          </DialogDescription>
        </DialogHeader>
        <pre
          ref={bodyRef}
          className="max-h-[60vh] overflow-auto border-t border-white/[0.08] bg-black/30 px-6 py-5 font-mono text-[11px] leading-relaxed text-foreground/85 backdrop-blur-sm"
        >
          {lines.length ? (
            lines.join("\n")
          ) : status === "Authorizing log stream…" || status === "Loading container logs…" ? (
            <span className="inline-flex items-center gap-2 text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              {status}
            </span>
          ) : (
            status
          )}
        </pre>
      </DialogContent>
    </Dialog>
  );
}
