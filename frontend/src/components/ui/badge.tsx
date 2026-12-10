import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2 py-0.5 text-[11px] font-medium leading-5 ",
  {
    variants: {
      variant: {
        default: "border-accent/20 bg-accent/10 text-accent",
        secondary: "border-border bg-muted/40 text-muted-foreground",
        running: "border-success/20 bg-success/10 text-success",
        ready: "border-accent/30 bg-accent/10 text-accent",
        pending: "border-amber-300/20 bg-amber-300/10 text-amber-200",
        stopped: "border-border bg-muted/40 text-muted-foreground",
        destructive: "border-destructive/20 bg-destructive/10 text-destructive",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <div className={cn(badgeVariants({ variant }), className)} {...props} />;
}
