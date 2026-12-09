import * as React from "react";
import * as ProgressPrimitive from "@radix-ui/react-progress";
import { cn } from "@/lib/utils";

export interface VerticalProgressProps
  extends React.ComponentPropsWithoutRef<typeof ProgressPrimitive.Root> {
  indicatorClassName?: string;
}

export const VerticalProgress = React.forwardRef<
  React.ElementRef<typeof ProgressPrimitive.Root>,
  VerticalProgressProps
>(({ className, indicatorClassName, value, max = 100, ...props }, ref) => {
  const safeMax = max > 0 ? max : 100;
  const clamped = Math.max(0, Math.min(safeMax, value ?? 0));
  const pct = (clamped / safeMax) * 100;

  return (
    <ProgressPrimitive.Root
      ref={ref}
      value={clamped}
      max={safeMax}
      className={cn(
        "relative h-7 w-1.5 shrink-0 overflow-hidden rounded-full border border-white/[0.08] bg-white/[0.06]",
        className,
      )}
      {...props}
    >
      <ProgressPrimitive.Indicator
        className={cn(
          "absolute bottom-0 left-0 right-0 rounded-full transition-[height] duration-300 ease-out",
          indicatorClassName,
        )}
        style={{ height: `${pct}%` }}
      />
    </ProgressPrimitive.Root>
  );
});

VerticalProgress.displayName = "VerticalProgress";
