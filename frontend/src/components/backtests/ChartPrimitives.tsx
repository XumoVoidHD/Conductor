import type { ReactNode } from "react";
import { BarChart3 } from "lucide-react";
import { cn } from "@/lib/utils";

export const CHART_COLORS = {
  emerald: "#73cfae",
  emeraldBright: "#9fe0c7",
  emeraldSoft: "rgba(115, 207, 174, 0.15)",
  crimson: "#ec8a94",
  crimsonDeep: "#d86a77",
  crimsonSoft: "rgba(236, 138, 148, 0.15)",
  cyan: "#91adf0",
  amber: "#dfba78",
  violet: "#b9a0d9",
  grid: "rgba(255, 255, 255, 0.06)",
  axis: "#99a4b6",
  reference: "rgba(255, 255, 255, 0.22)",
} as const;

export const AXIS_TICK_STYLE = {
  fill: CHART_COLORS.axis,
  fontSize: 11,
  fontFamily: "Geist, system-ui, sans-serif",
};

export interface TooltipRow {
  label: string;
  value: string;
  color?: string;
  tone?: "positive" | "negative" | "neutral";
}

interface ChartTooltipBoxProps {
  title?: string;
  rows: TooltipRow[];
}

export function ChartTooltipBox({ title, rows }: ChartTooltipBoxProps) {
  if (rows.length === 0) return null;
  return (
    <div className="min-w-[180px] rounded-xl border border-border bg-surface-elevated px-3.5 py-2.5 text-xs shadow-xl">
      {title && (
        <p className="mb-1.5 border-b border-border pb-1 font-mono text-[11px] font-medium text-muted-foreground">
          {title}
        </p>
      )}
      <div className="space-y-1">
        {rows.map((row) => (
          <div
            key={row.label}
            className="flex items-center justify-between gap-4 tabular-nums"
          >
            <span className="flex items-center gap-1.5 text-muted-foreground">
              {row.color && (
                <span
                  className="inline-block h-2 w-2 rounded-full"
                  style={{ backgroundColor: row.color }}
                  aria-hidden="true"
                />
              )}
              {row.label}
            </span>
            <span
              className={cn(
                "font-mono font-medium",
                row.tone === "positive" && "text-success",
                row.tone === "negative" && "text-destructive",
                (!row.tone || row.tone === "neutral") && "text-foreground",
              )}
            >
              {row.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}

export interface SegmentedOption<T extends string> {
  value: T;
  label: string;
  disabled?: boolean;
  title?: string;
}

interface SegmentedControlProps<T extends string> {
  options: ReadonlyArray<SegmentedOption<T>>;
  value: T;
  onChange: (value: T) => void;
  ariaLabel: string;
  className?: string;
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
  ariaLabel,
  className,
}: SegmentedControlProps<T>) {
  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className={cn(
        "segmented-control",
        className,
      )}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            disabled={opt.disabled}
            title={opt.title}
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={cn(
              "segmented-item cursor-pointer",
              active
                ? "bg-muted text-foreground"
                : "text-muted-foreground",
            )}
          >
            {opt.label}
          </button>
        );
      })}
    </div>
  );
}

interface ChartEmptyStateProps {
  title: string;
  description: string;
  icon?: ReactNode;
  heightClassName?: string;
}

export function ChartEmptyState({
  title,
  description,
  icon,
  heightClassName = "h-[240px]",
}: ChartEmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-border/70 bg-background/30 px-6 text-center",
        heightClassName,
      )}
    >
      <div className="text-muted-foreground/70">
        {icon ?? <BarChart3 className="h-6 w-6" aria-hidden="true" />}
      </div>
      <p className="text-sm font-medium text-foreground">{title}</p>
      <p className="max-w-md text-xs text-muted-foreground">{description}</p>
    </div>
  );
}
