import { useEffect, useMemo, useState } from "react";
import { configError } from "@/lib/strategy-config";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { StrategyConfigEditor } from "./StrategyConfigEditor";
import { Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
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
  const [selectedPresetId, setSelectedPresetId] = useState("");
  useEffect(() => {
    setSelectedPresetId("");
  }, [strategy.id]);
  useEffect(() => {
    if (problem) setExpanded(true);
  }, [problem]);
  const presets = useQuery({
    queryKey: ["strategy-presets", user?.id],
    queryFn: fetchAllPresets,
  });
  const presetOptions = useMemo(
    () => [
      { value: "", label: "Default configuration" },
      ...(presets.data
        ?.filter((p) => p.strategy_id === strategy.id)
        .map((p) => ({ value: p.id, label: p.name })) ?? []),
    ],
    [presets.data, strategy.id],
  );
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-1.5">
        <Label htmlFor={`preset-${strategy.id}`} className="mb-0">
          Preset
        </Label>
        <SelectMenu
          id={`preset-${strategy.id}`}
          ariaLabel="Preset"
          value={selectedPresetId}
          onValueChange={(nextId) => {
            setSelectedPresetId(nextId);
            onChange(
              presets.data?.find((p) => p.id === nextId)?.config ??
                strategy.default_config ??
                {},
            );
          }}
          options={presetOptions}
        />
      </div>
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
        className="block text-xs text-accent hover:underline"
        to="/settings/strategies"
      >
        Manage reusable presets →
      </Link>
    </div>
  );
}
