import { useEffect, useState } from "react";
import { configError } from "@/lib/strategy-config";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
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
  const problem = configError(strategy, value);
  const [expanded, setExpanded] = useState(Boolean(problem));
  useEffect(() => {
    if (problem) setExpanded(true);
  }, [problem]);
  const presets = useQuery({
    queryKey: ["strategy-presets", user?.id],
    queryFn: fetchAllPresets,
  });
  return (
    <div className="mt-4 space-y-3">
      <Label htmlFor={`preset-${strategy.id}`}>Preset</Label>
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
        <option value="">Default configuration</option>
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
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <details
        open={expanded}
        onToggle={(event) => setExpanded(event.currentTarget.open)}
      >
        <summary className="cursor-pointer text-sm text-accent">
          Adjust parameters
        </summary>
        <div className="mt-3">
          <StrategyConfigEditor
            strategy={strategy}
            value={value}
            onChange={onChange}
          />
        </div>
      </details>
      <Link
        className="text-xs text-accent hover:underline"
        to="/settings/strategies"
      >
        Manage reusable presets →
      </Link>
    </div>
  );
}
