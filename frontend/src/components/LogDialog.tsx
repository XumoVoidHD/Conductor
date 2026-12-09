import { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { api, API_BASE } from "@/lib/api";
import {
  classifyLogLine,
  logLineClassName,
  stripAnsi,
  type LogLine,
} from "@/lib/log-format";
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
  const [lines, setLines] = useState<LogLine[]>([]);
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
              level?: string;
              error?: string;
            };
            if (payload.error) {
              const text = stripAnsi(`Error: ${payload.error}`);
              setLines((prev) => [...prev.slice(-499), { text, kind: "error" }]);
              return;
            }
            if (payload.type === "connected") {
              setLines((prev) => [
                ...prev.slice(-499),
                { text: `Streaming logs for ${nodeId}`, kind: "system" },
              ]);
              return;
            }
            if (payload.type === "log" && payload.line) {
              const text = stripAnsi(payload.line);
              const kind = classifyLogLine(text, payload.level);
              setLines((prev) => [...prev.slice(-499), { text, kind }]);
            }
          } catch {
            const text = stripAnsi(String(event.data));
            setLines((prev) => [
              ...prev.slice(-499),
              { text, kind: classifyLogLine(text) },
            ]);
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
          setLines((prev) => [
            ...prev.slice(-499),
            { text: "— stream closed —", kind: "system" },
          ]);
          setStatus("Closed");
        };
      } catch (err) {
        if (!cancelled) {
          const message =
            err instanceof Error && err.message
              ? err.message
              : "Failed to authorize log stream";
          setStatus(message);
          setLines((prev) => [
            ...prev.slice(-499),
            { text: `Error: ${message}`, kind: "error" },
          ]);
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
          <DialogDescription className="flex flex-wrap items-center justify-between gap-2">
            <span>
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
            </span>
            <span className="flex items-center gap-3 text-[11px] font-mono">
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" aria-hidden="true" />
                Buy
              </span>
              <span className="inline-flex items-center gap-1 text-rose-400">
                <span className="h-1.5 w-1.5 rounded-full bg-rose-400" aria-hidden="true" />
                Sell
              </span>
              <span className="inline-flex items-center gap-1 text-amber-400">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-400" aria-hidden="true" />
                Warn
              </span>
              <span className="inline-flex items-center gap-1 text-red-400">
                <span className="h-1.5 w-1.5 rounded-full bg-red-400" aria-hidden="true" />
                Error
              </span>
            </span>
          </DialogDescription>
        </DialogHeader>
        <pre
          ref={bodyRef}
          className="max-h-[60vh] overflow-auto border-t border-white/[0.08] bg-black/30 px-6 py-5 font-mono text-[11px] leading-relaxed text-foreground/85 backdrop-blur-sm"
        >
          {lines.length ? (
            lines.map((entry, idx) => (
              <div
                key={idx}
                className={`whitespace-pre-wrap break-words px-1.5 py-0.5 rounded-sm ${logLineClassName(entry.kind)}`}
              >
                {entry.text}
              </div>
            ))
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
