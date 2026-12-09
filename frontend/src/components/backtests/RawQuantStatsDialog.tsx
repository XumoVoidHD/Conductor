import { ArrowDownToLine, FileCode2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface RawQuantStatsDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  quantstatsHtml: string | null;
  onDownloadHtml: () => void;
}

export function RawQuantStatsDialog({
  open,
  onOpenChange,
  quantstatsHtml,
  onDownloadHtml,
}: RawQuantStatsDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[88vh] max-w-6xl flex-col">
        <DialogHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <DialogTitle className="flex items-center gap-2">
                <FileCode2
                  className="h-4 w-4 text-accent"
                  aria-hidden="true"
                />
                Raw QuantStats HTML Tearsheet
              </DialogTitle>
              <DialogDescription>
                Original sandboxed QuantStats HTML export stored for this
                backtest run.
              </DialogDescription>
            </div>
            {quantstatsHtml && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onDownloadHtml}
              >
                <ArrowDownToLine className="h-3.5 w-3.5" aria-hidden="true" />
                Download HTML
              </Button>
            )}
          </div>
        </DialogHeader>

        <div className="min-h-0 flex-1 overflow-hidden p-4">
          {quantstatsHtml ? (
            <div className="h-full w-full overflow-hidden rounded-xl border border-white/15 bg-white">
              <iframe
                title="Raw QuantStats HTML Tearsheet"
                srcDoc={quantstatsHtml}
                sandbox="allow-same-origin"
                className="h-full w-full border-0 bg-white"
              />
            </div>
          ) : (
            <div className="flex h-full items-center justify-center rounded-xl border border-white/10 bg-white/[0.03] text-sm text-muted-foreground">
              No raw QuantStats HTML report is stored for this backtest.
            </div>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
