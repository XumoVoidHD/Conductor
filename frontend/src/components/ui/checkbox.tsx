import * as React from "react";
import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

export interface CheckboxProps
  extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "type"> {
  label?: React.ReactNode;
  onCheckedChange?: (checked: boolean) => void;
}

export const Checkbox = React.forwardRef<HTMLInputElement, CheckboxProps>(
  (
    {
      className,
      label,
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
      <label
        className={cn(
          "group inline-flex select-none items-center gap-2 text-xs text-foreground transition-colors",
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
            onChange={handleChange}
            className="peer sr-only"
            {...props}
          />
          <span
            aria-hidden="true"
            className={cn(
              "flex h-4 w-4 items-center justify-center rounded-[5px] border transition-all duration-150",
              "peer-focus-visible:ring-2 peer-focus-visible:ring-accent/50 peer-focus-visible:ring-offset-2 peer-focus-visible:ring-offset-background",
              isChecked
                ? "border-accent bg-accent text-accent-foreground shadow-glow-sm"
                : "border-white/20 bg-white/[0.06] text-transparent shadow-[inset_0_1px_0_hsl(0_0%_100%_/_0.05)] backdrop-blur-sm group-hover:border-white/35 group-hover:bg-white/[0.1]",
            )}
          >
            <Check
              className={cn(
                "h-3 w-3 stroke-[3] transition-all duration-150",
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
      </label>
    );
  },
);

Checkbox.displayName = "Checkbox";
