import { requiresTradeSize } from "@/lib/strategy-config";
import { useState } from "react";
import { Input, Label } from "@/components/ui/input";
import type { Strategy } from "@/lib/api";

function StructuredInput({
  id,
  value,
  array,
  onChange,
}: {
  id: string;
  value: unknown;
  array: boolean;
  onChange: (value: unknown) => void;
}) {
  const [error, setError] = useState("");
  return (
    <>
      <textarea
        id={id}
        rows={4}
        className="w-full rounded-lg border border-white/10 bg-background p-3 font-mono text-xs"
        value={
          typeof value === "string" ? value : JSON.stringify(value, null, 2)
        }
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(e) => {
          try {
            const parsed: unknown = JSON.parse(e.target.value);
            if (
              !parsed ||
              typeof parsed !== "object" ||
              Array.isArray(parsed) !== array
            )
              throw new Error();
            setError("");
            e.target.setCustomValidity("");
            onChange(parsed);
          } catch {
            const message = `Enter a valid JSON ${array ? "array" : "object"}.`;
            setError(message);
            e.target.setCustomValidity(message);
            onChange(e.target.value);
          }
        }}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </>
  );
}

export function StrategyConfigEditor({
  strategy,
  value,
  onChange,
}: {
  strategy: Strategy;
  value: Record<string, unknown>;
  onChange: (value: Record<string, unknown>) => void;
}) {
  const defaults = strategy.default_config ?? {};
  const fields = Array.from(
    new Set([
      ...Object.keys(defaults),
      ...Object.keys(value),
      ...(requiresTradeSize(strategy) ? ["trade_size"] : []),
      ...(strategy.requires_market_data ? ["instrument_id", "bar_type"] : []),
    ]),
  );
  return (
    <div className="space-y-3">
      {fields.length === 0 && (
        <p className="text-sm text-muted-foreground">
          This strategy requires no market data or configuration.
        </p>
      )}
      {fields.map((key) => {
        const current = value[key] ?? defaults[key] ?? "";
        const kind = typeof (defaults[key] ?? current);
        const id = `${strategy.id}-${key}`;
        return (
          <div key={key}>
            <Label htmlFor={id}>{key.replace(/_/g, " ")}</Label>
            {kind === "boolean" ? (
              <input
                id={id}
                type="checkbox"
                checked={Boolean(current)}
                onChange={(e) =>
                  onChange({ ...value, [key]: e.target.checked })
                }
                className="h-4 w-4 accent-emerald-500"
              />
            ) : kind === "object" ? (
              <StructuredInput
                key={id}
                id={id}
                value={current}
                array={Array.isArray(defaults[key] ?? current)}
                onChange={(next) => onChange({ ...value, [key]: next })}
              />
            ) : (
              <Input
                id={id}
                required
                type={kind === "number" ? "number" : "text"}
                min={
                  kind === "number" &&
                  ["hello_bars", "ema_cross", "rsi_cross"].includes(strategy.id)
                    ? 1
                    : undefined
                }
                step={kind === "number" ? "any" : undefined}
                value={
                  typeof current === "object"
                    ? JSON.stringify(current)
                    : String(current)
                }
                onChange={(e) =>
                  onChange({
                    ...value,
                    [key]:
                      kind === "number" && e.target.value !== ""
                        ? Number(e.target.value)
                        : e.target.value,
                  })
                }
              />
            )}
          </div>
        );
      })}
      {strategy.requires_market_data && (
        <p className="text-xs text-muted-foreground">
          Use full Nautilus IDs. The bar type must begin with the instrument ID,
          e.g. BTCUSDT-PERP.BINANCE-1-MINUTE-LAST-EXTERNAL. Venue: .BYBIT,
          .BINANCE or the IB contract exchange (e.g. .NASDAQ). Match the broker
          profile’s instruments and contracts.
        </p>
      )}
    </div>
  );
}
