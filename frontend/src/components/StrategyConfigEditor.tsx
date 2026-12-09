import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input, Label } from "@/components/ui/input";
import { SelectMenu } from "@/components/ui/select-menu";
import {
  effectiveConfig,
  valueError,
  fieldVariants,
} from "@/lib/strategy-config";
import type { ConfigFieldSchema, Strategy } from "@/lib/api";

function JsonInput({
  id,
  value,
  field,
  required,
  onChange,
}: {
  id: string;
  value: unknown;
  field: ConfigFieldSchema;
  required: boolean;
  onChange: (value: unknown) => void;
}) {
  const [error, setError] = useState("");
  const [text, setText] = useState(() =>
    value === undefined ? "" : JSON.stringify(value, null, 2),
  );
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const lastSent = useRef<unknown>(value);
  useEffect(() => {
    if (!Object.is(value, lastSent.current)) {
      setText(value === undefined ? "" : JSON.stringify(value, null, 2));
      setError("");
      inputRef.current?.setCustomValidity("");
      lastSent.current = value;
    }
  }, [value]);
  return (
    <>
      <textarea
        id={id}
        rows={4}
        required={required}
        className="w-full rounded-lg border border-white/10 bg-background p-3 font-mono text-xs"
        ref={inputRef}
        value={text}
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-error` : undefined}
        onChange={(event) => {
          setText(event.target.value);
          if (!event.target.value.trim() && !required) {
            setError("");
            event.target.setCustomValidity("");
            lastSent.current = undefined;
            onChange(undefined);
            return;
          }
          try {
            const parsed: unknown = JSON.parse(event.target.value);
            const problem = valueError(parsed, field, "Value");
            if (problem) throw new Error(problem);
            setError("");
            event.target.setCustomValidity("");
            lastSent.current = parsed;
            onChange(parsed);
          } catch (cause) {
            const problem =
              cause instanceof SyntaxError
                ? "Enter valid JSON."
                : (cause as Error).message;
            setError(problem);
            event.target.setCustomValidity(problem);
            // Preserve the last valid value. Native validity blocks submission
            // while this draft is invalid, including Any/string-union fields.
          }
        }}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-destructive">
          {error}
        </p>
      )}
    </>
  );
}

function initialValue(field: ConfigFieldSchema): unknown {
  if (Object.hasOwn(field, "default") && field.default !== null)
    return structuredClone(field.default);
  if (field.enum) return field.enum.find((choice) => choice !== null) ?? null;
  return {
    boolean: false,
    integer: 0,
    number: 0,
    string: "",
    object: {},
    array: [],
    null: null,
  }[field.type ?? "string"];
}

export function StrategyConfigEditor({
  strategy,
  value,
  onChange,
}: {
  strategy: Strategy;
  value: Record<string, unknown>;
  onChange: (value: Record<string, unknown>) => void;
}) {
  const schema = strategy.config_schema;
  if (!schema || schema.version !== 1)
    return (
      <p role="alert" className="text-sm text-destructive">
        Configuration schema unavailable. Ask an administrator to refresh this
        strategy from its artifact.
      </p>
    );
  const current = effectiveConfig(strategy, value);
  const obsolete = Object.keys(current).filter(
    (key) => !Object.hasOwn(schema.properties, key),
  );
  const update = (key: string, next: unknown) => {
    const changed = { ...current };
    if (next === undefined) delete changed[key];
    else changed[key] = next;
    onChange(changed);
  };
  const omit = (key: string) => {
    const next = { ...current };
    delete next[key];
    onChange(next);
  };
  return (
    <div className="space-y-3">
      {Object.keys(schema.properties).length === 0 && (
        <p className="text-sm text-muted-foreground">
          This strategy has no strategy-specific configuration fields.
        </p>
      )}
      {obsolete.length > 0 && (
        <div
          role="alert"
          className="rounded-lg border border-amber-400/30 p-3 text-sm"
        >
          <p>
            These saved fields are no longer declared by the strategy:{" "}
            {obsolete.join(", ")}.
          </p>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() =>
              onChange(
                Object.fromEntries(
                  Object.entries(current).filter(([key]) =>
                    Object.hasOwn(schema.properties, key),
                  ),
                ),
              )
            }
          >
            Remove obsolete fields
          </Button>
        </div>
      )}
      {Object.entries(schema.properties).map(([key, declared]) => {
        const variants = fieldVariants(declared);
        const nonNull = variants.filter((variant) => variant.type !== "null");
        const field = nonNull.length === 1 ? nonNull[0] : declared;
        const nullable = variants.some((variant) => variant.type === "null");
        const item = current[key];
        const required = schema.required.includes(key);
        const id = `${strategy.id}-${key}`;
        const problem =
          item === undefined
            ? required
              ? `${key.replaceAll("_", " ")} is required.`
              : null
            : valueError(item, declared, key.replaceAll("_", " "));
        const options = field.enum;
        return (
          <div key={key}>
            <Label htmlFor={id}>
              {key.replaceAll("_", " ")}
              {required ? " *" : ""}
            </Label>
            {nullable && item === null ? (
              <div className="flex items-center gap-3">
                <span className="text-sm text-muted-foreground">Null</span>
                {declared.type !== "null" && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => update(key, initialValue(field))}
                  >
                    Set a value
                  </Button>
                )}
              </div>
            ) : options ? (
              <SelectMenu
                id={id}
                value={
                  item === undefined
                    ? ""
                    : String(
                        options.findIndex((option) => Object.is(option, item)),
                      )
                }
                placeholder={
                  required ? "Select a value" : "Use strategy default"
                }
                onValueChange={(next) =>
                  next === "" ? omit(key) : update(key, options[Number(next)])
                }
                options={[
                  {
                    value: "",
                    label: required ? "Select a value" : "Use strategy default",
                  },
                  ...options.map((option, index) => ({
                    value: String(index),
                    label: String(option),
                  })),
                ]}
              />
            ) : field.type === "boolean" ? (
              <SelectMenu
                id={id}
                value={item === undefined ? "" : String(item)}
                placeholder={
                  required ? "Select a value" : "Use strategy default"
                }
                onValueChange={(next) =>
                  next === "" ? omit(key) : update(key, next === "true")
                }
                options={[
                  {
                    value: "",
                    label: required ? "Select a value" : "Use strategy default",
                  },
                  { value: "true", label: "True" },
                  { value: "false", label: "False" },
                ]}
              />
            ) : field.type === "string" ||
              field.type === "integer" ||
              field.type === "number" ? (
              <Input
                id={id}
                required={required}
                type={
                  field.type === "integer" || field.type === "number"
                    ? "number"
                    : "text"
                }
                step={field.type === "integer" ? 1 : "any"}
                min={field.minimum}
                max={field.maximum}
                minLength={field.minLength}
                maxLength={field.maxLength}
                value={item === undefined ? "" : String(item)}
                placeholder={
                  field.runtimeDefault
                    ? "Provided by strategy at runtime"
                    : undefined
                }
                aria-invalid={!!problem}
                onChange={(event) =>
                  update(
                    key,
                    field.type === "integer" || field.type === "number"
                      ? event.target.value === ""
                        ? ""
                        : Number(event.target.value)
                      : event.target.value,
                  )
                }
              />
            ) : (
              <JsonInput
                id={id}
                value={item}
                field={declared}
                required={required}
                onChange={(next) => update(key, next)}
              />
            )}
            {field.description && (
              <p className="mt-1 text-xs text-muted-foreground">
                {field.description}
              </p>
            )}
            <div className="mt-1 flex gap-3">
              {nullable && item !== null && (
                <button
                  type="button"
                  className="text-xs text-accent"
                  onClick={() => update(key, null)}
                >
                  Use null
                </button>
              )}
              {!required &&
                !Object.hasOwn(declared, "default") &&
                !Object.hasOwn(strategy.default_config ?? {}, key) &&
                item !== undefined && (
                  <button
                    type="button"
                    className="text-xs text-accent"
                    onClick={() => omit(key)}
                  >
                    Use strategy default
                  </button>
                )}
            </div>
            {problem && (
              <p role="alert" className="mt-1 text-xs text-destructive">
                {problem}
              </p>
            )}
          </div>
        );
      })}
      {strategy.requires_market_data && (
        <p className="text-xs text-muted-foreground">
          Use full Nautilus instrument and bar IDs matching the selected
          connection.
        </p>
      )}
    </div>
  );
}
