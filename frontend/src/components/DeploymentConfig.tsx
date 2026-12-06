import { useQuery } from "@tanstack/react-query";
import { StrategyConfigEditor } from "./StrategyConfigEditor";
import { Label, Select } from "@/components/ui/input";
import { useAuth } from "@/lib/auth-context";
import { fetchAllPresets } from "@/lib/settings-data";
import type { Strategy } from "@/lib/api";

export function DeploymentConfig({
  strategy,
  value,
  onChange,
}: {
  strategy: Strategy;
  value: Record<string, unknown>;
  onChange: (value: Record<string, unknown>) => void;
}) {
  const { user } = useAuth();
  const presets = useQuery({
    queryKey: ["strategy-presets", user?.id],
    queryFn: fetchAllPresets,
  });
  return (
    <div className="mt-4 space-y-3">
      <Label htmlFor={`preset-${strategy.id}`}>
        Saved strategy configuration
      </Label>
      <Select
        id={`preset-${strategy.id}`}
        defaultValue=""
        onChange={(e) =>
          onChange(
            presets.data?.find((p) => p.id === e.target.value)?.config ??
              strategy.default_config ??
              {},
          )
        }
      >
        <option value="">Strategy defaults / custom</option>
        {presets.data
          ?.filter((p) => p.strategy_id === strategy.id)
          .map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
      </Select>
      {presets.isError && (
        <p role="alert" className="text-sm text-destructive">
          Could not load presets: {presets.error.message}
        </p>
      )}
      <details>
        <summary className="cursor-pointer text-sm text-accent">
          Edit configuration for this deployment
        </summary>
        <div className="mt-3">
          <StrategyConfigEditor
            strategy={strategy}
            value={value}
            onChange={onChange}
          />
        </div>
      </details>
      <a
        className="text-xs text-accent hover:underline"
        href="#/settings/strategies"
      >
        Manage reusable presets →
      </a>
    </div>
  );
}
