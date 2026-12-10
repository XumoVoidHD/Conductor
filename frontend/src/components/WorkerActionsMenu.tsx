import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
import {
  ChevronDown,
  RotateCw,
  SlidersHorizontal,
  Square,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function WorkerActionsMenu({
  disabled,
  onAction,
  onResize,
}: {
  disabled: boolean;
  onAction: (action: "stop" | "restart" | "delete") => void;
  onResize?: () => void;
}) {
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <Button
          size="sm"
          variant="outline"
          className="group data-[state=open]:border-accent/40 data-[state=open]:bg-accent/10"
        >
          More
          <ChevronDown
            className="h-3 w-3 transition-transform group-data-[state=open]:rotate-180"
            aria-hidden="true"
          />
        </Button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={8}
          collisionPadding={12}
          className="z-50 min-w-44 rounded-xl border border-white/15 bg-surface-elevated p-1.5 text-foreground shadow-glass"
        >
          {onResize && (
            <DropdownMenu.Item
              disabled={disabled}
              onSelect={onResize}
              className="flex cursor-pointer select-none items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm outline-none transition-colors data-[disabled]:pointer-events-none data-[disabled]:opacity-40 data-[highlighted]:bg-white/[0.08]"
            >
              <SlidersHorizontal className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
              Resize
            </DropdownMenu.Item>
          )}
          {([
            ["stop", "Stop", Square],
            ["restart", "Restart", RotateCw],
            ["delete", "Delete", Trash2],
          ] as const).map(([action, label, Icon]) => (
            <DropdownMenu.Item
              key={action}
              disabled={disabled}
              onSelect={() => onAction(action)}
              className={cn(
                "flex cursor-pointer select-none items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm outline-none transition-colors data-[disabled]:pointer-events-none data-[disabled]:opacity-40",
                action === "delete"
                  ? "mt-1 border-t border-white/10 text-destructive data-[highlighted]:bg-destructive/10"
                  : "data-[highlighted]:bg-white/[0.08]",
              )}
            >
              <Icon className="h-3.5 w-3.5" aria-hidden="true" />
              {label}
            </DropdownMenu.Item>
          ))}
          <DropdownMenu.Arrow className="fill-surface-elevated" width={12} height={6} />
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
