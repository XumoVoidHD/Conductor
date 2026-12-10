import {
  TRADING_MODES,
  useTradingMode,
  type TradingMode,
} from "@/lib/trading-mode-context";
import { cn } from "@/lib/utils";

export function TradingModeSwitcher() {
  const { mode, setMode } = useTradingMode();

  return (
    <div className="segmented-control" role="group" aria-label="Trading mode">
      {TRADING_MODES.filter((item) => item.id !== "backtest").map(
        ({ id, label }) => (
          <button
            key={id}
            type="button"
            aria-pressed={mode === id}
            onClick={() => setMode(id)}
            className={cn(
              "relative min-w-[5.5rem] rounded-md px-4 py-2 text-xs font-medium transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 cursor-pointer sm:min-w-[6.25rem] sm:px-5 sm:text-[11px]",
              mode === id
                ? id === "live"
                  ? "bg-destructive/15 text-destructive"
                  : "bg-accent/15 text-accent"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ),
      )}
    </div>
  );
}

export function TradingModeLabel({ mode }: { mode: TradingMode }) {
  return TRADING_MODES.find((m) => m.id === mode)?.label ?? mode;
}
