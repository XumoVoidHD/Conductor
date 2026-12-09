import * as React from "react";
import { Check, Info } from "lucide-react";
import { cn } from "@/lib/utils";

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: React.ReactNode;
  tooltip?: string;
  onCheckedChange?: (checked: boolean) => void;
}

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  (
    {
      className,
      label,
      tooltip,
      checked,
      defaultChecked,
      disabled,
      onChange,
      onCheckedChange,
      ...props
    },
    ref,
  ) => {
    const [uncontrolledChecked, setUncontrolledChecked] = React.useState(
      Boolean(defaultChecked),
    );
    const tooltipId = React.useId();
    const isControlled = checked !== undefined;
    const isChecked = isControlled ? Boolean(checked) : uncontrolledChecked;

    function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
      const next = event.target.checked;
      if (!isControlled) {
        setUncontrolledChecked(next);
      }
      onChange?.(event);
      onCheckedChange?.(next);
    }

    return (
      <div className="group/cb relative inline-flex items-center">
        <label
          className={cn(
            "group inline-flex select-none items-center gap-2.5 text-[13px] text-foreground transition-colors",
            disabled ? "cursor-not-allowed opacity-45" : "cursor-pointer",
            className,
          )}
        >
          <span className="relative inline-flex shrink-0 items-center justify-center">
            <input
              ref={ref}
              type="checkbox"
              checked={isControlled ? checked : undefined}
              defaultChecked={isControlled ? undefined : defaultChecked}
              disabled={disabled}
              aria-describedby={tooltip ? tooltipId : undefined}
              onChange={handleChange}
              className="peer sr-only"
              {...props}
            />
            <span
              aria-hidden="true"
              className={cn(
                "flex h-5 w-5 items-center justify-center rounded-[6px] border transition-all duration-150",
                "peer-focus-visible:ring-2 peer-focus-visible:ring-accent/50 peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background",
                isChecked
                  ? "border-accent bg-accent text-accent-foreground shadow-glow-sm"
                  : "border-white/20 bg-white/[0.06] text-transparent shadow-[inset_0_1px_0_hsl(0_0%_100%_/_0.05)] backdrop-blur-sm group-hover:border-white/35 group-hover:bg-white/[0.1]",
              )}
            >
              <Check
                className={cn(
                  "h-3.5 w-3.5 stroke-[3] transition-all duration-150",
                  isChecked ? "scale-100 opacity-100" : "scale-50 opacity-0",
                )}
              />
            </span>
          </span>
          {label !== undefined && (
            <span className="leading-none transition-colors group-hover:text-foreground">
              {label}
            </span>
          )}
          {tooltip && (
            <Info
              className="h-3.5 w-3.5 shrink-0 text-muted-foreground/70 transition-colors group-hover/cb:text-foreground/80"
              aria-hidden="true"
            />
          )}
        </label>

        {tooltip && (
          <div
            id={tooltipId}
            role="tooltip"
            className="pointer-events-none invisible absolute bottom-full left-0 z-50 mb-2 w-64 translate-y-1 rounded-lg border border-white/15 bg-background/95 px-3 py-2 text-xs font-normal leading-relaxed text-foreground opacity-0 shadow-xl backdrop-blur-xl transition-all duration-150 group-hover/cb:visible group-hover/cb:translate-y-0 group-hover/cb:opacity-100 group-focus-within/cb:visible group-focus-within/cb:translate-y-0 group-focus-within/cb:opacity-100"
          >
            {tooltip}
          </div>
        )}
      </div>
    );
  },
);

Checkbox.displayName = "Checkbox";
