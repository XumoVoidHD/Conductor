import { cn } from "@/lib/utils";

export type SliderTone = "sky" | "amber" | "emerald";

const TONE_STYLES: Record<
  SliderTone,
  { fill: string; thumb: string; ring: string }
> = {
  sky: {
    fill: "bg-sky-400 ",
    thumb: "border-sky-300 bg-sky-400 ",
    ring: "peer-focus-visible:ring-sky-400/50",
  },
  amber: {
    fill: "bg-amber-400 ",
    thumb: "border-amber-300 bg-amber-400 ",
    ring: "peer-focus-visible:ring-amber-400/50",
  },
  emerald: {
    fill: "bg-emerald-400 ",
    thumb:
      "border-emerald-300 bg-emerald-400 ",
    ring: "peer-focus-visible:ring-emerald-400/50",
  },
};

export interface SliderProps {
  id?: string;
  value: number;
  min: number;
  max: number;
  step: number;
  tone?: SliderTone;
  disabled?: boolean;
  "aria-label"?: string;
  onChange: (value: number) => void;
  className?: string;
}

export function Slider({
  id,
  value,
  min,
  max,
  step,
  tone = "emerald",
  disabled,
  "aria-label": ariaLabel,
  onChange,
  className,
}: SliderProps) {
  const span = max - min;
  const clamped = Math.min(max, Math.max(min, value));
  const pct = span > 0 ? ((clamped - min) / span) * 100 : 0;
  const styles = TONE_STYLES[tone];

  return (
    <div
      className={cn(
        "relative flex h-6 w-full select-none items-center",
        disabled && "opacity-50",
        className,
      )}
    >
      <div className="relative h-2 w-full overflow-hidden rounded-full border border-border bg-muted/40">
        <div
          className={cn("h-full rounded-full transition-[width] duration-75", styles.fill)}
          style={{ width: `${pct}%` }}
        />
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={clamped}
        disabled={disabled}
        aria-label={ariaLabel}
        onChange={(e) => onChange(Number(e.target.value))}
        className="peer absolute inset-0 h-full w-full cursor-pointer appearance-none bg-transparent opacity-0 disabled:cursor-not-allowed"
      />
      <div
        aria-hidden="true"
        className={cn(
          "pointer-events-none absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 transition-transform duration-75 peer-hover:scale-110 peer-active:scale-115 peer-focus-visible:ring-4",
          styles.thumb,
          styles.ring,
        )}
        style={{ left: `${pct}%` }}
      />
    </div>
  );
}
