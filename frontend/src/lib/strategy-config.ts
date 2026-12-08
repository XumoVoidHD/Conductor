import type { ConfigFieldSchema, Strategy } from "./api";

export function configDefaults(strategy: Strategy): Record<string, unknown> {
  return {
    ...Object.fromEntries(
      Object.entries(strategy.config_schema?.properties ?? {})
        .filter(([, field]) => Object.hasOwn(field, "default"))
        .map(([key, field]) => [key, structuredClone(field.default)]),
    ),
    ...strategy.default_config,
  };
}

export function effectiveConfig(
  strategy: Strategy,
  values: Record<string, unknown>,
): Record<string, unknown> {
  return { ...configDefaults(strategy), ...values };
}

export function valueError(
  value: unknown,
  field: ConfigFieldSchema,
  name: string,
): string | null {
  if (field.anyOf)
    return field.anyOf.some((variant) => !valueError(value, variant, name))
      ? null
      : `${name} does not match its declared type.`;
  if (field.enum && !field.enum.some((choice) => Object.is(choice, value)))
    return `${name} must be one of the listed choices.`;
  const kind = field.type;
  if (kind === "null") return value === null ? null : `${name} must be null.`;
  if (kind === "string" && typeof value !== "string")
    return `${name} must be text.`;
  if (
    kind === "integer" &&
    (typeof value !== "number" || !Number.isInteger(value))
  )
    return `${name} must be an integer.`;
  if (
    kind === "number" &&
    (typeof value !== "number" || !Number.isFinite(value))
  )
    return `${name} must be a finite number.`;
  if (kind === "boolean" && typeof value !== "boolean")
    return `${name} must be true or false.`;
  if (kind === "array" && !Array.isArray(value))
    return `${name} must be a JSON array.`;
  if (
    kind === "object" &&
    (!value || typeof value !== "object" || Array.isArray(value))
  )
    return `${name} must be a JSON object.`;
  if (typeof value === "string") {
    if (
      field.format === "decimal" &&
      !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(
        value.replaceAll("_", "").trim(),
      )
    )
      return `${name} must be a finite decimal.`;
    if (field.minLength !== undefined && value.length < field.minLength)
      return `${name} is too short.`;
    if (field.maxLength !== undefined && value.length > field.maxLength)
      return `${name} is too long.`;
    // Source patterns are also enforced by the backend. Unsupported Python regex
    // syntax is left to that validator, rather than crashing the editor.
    if (field.pattern) {
      try {
        if (!new RegExp(field.pattern).test(value))
          return `${name} has an invalid format.`;
      } catch {
        /* backend validates Python patterns */
      }
    }
    if (
      field.format === "instrument-id" &&
      !/^[^\s]+\.[A-Z][A-Z0-9_]*$/.test(value)
    )
      return `${name} needs a full Nautilus instrument ID.`;
    if (
      field.format === "bar-type" &&
      !/^[^\s]+-[1-9]\d*-(TICK|SECOND|MINUTE|HOUR|DAY|WEEK|MONTH)-(LAST|BID|ASK|MID)-(EXTERNAL|INTERNAL)$/.test(
        value,
      )
    )
      return `${name} needs a full Nautilus bar type.`;
  }
  if (typeof value === "number") {
    if (field.minimum !== undefined && value < field.minimum)
      return `${name} must be at least ${field.minimum}.`;
    if (field.maximum !== undefined && value > field.maximum)
      return `${name} must be at most ${field.maximum}.`;
    if (field.exclusiveMinimum !== undefined && value <= field.exclusiveMinimum)
      return `${name} must be greater than ${field.exclusiveMinimum}.`;
    if (field.exclusiveMaximum !== undefined && value >= field.exclusiveMaximum)
      return `${name} must be less than ${field.exclusiveMaximum}.`;
  }
  if (Array.isArray(value)) {
    if (
      (field.minItems !== undefined && value.length < field.minItems) ||
      (field.maxItems !== undefined && value.length > field.maxItems)
    )
      return `${name} has an invalid number of items.`;
    for (let index = 0; index < value.length; index++) {
      const error = valueError(
        value[index],
        field.items ?? {},
        `${name}[${index}]`,
      );
      if (error) return error;
    }
  } else if (value && typeof value === "object") {
    const values = value as Record<string, unknown>;
    for (const key of field.required ?? [])
      if (!Object.hasOwn(values, key)) return `${name}.${key} is required.`;
    for (const [key, item] of Object.entries(values)) {
      const child =
        field.properties?.[key] ??
        (typeof field.additionalProperties === "object"
          ? field.additionalProperties
          : undefined);
      if (!child && field.additionalProperties === false)
        return `${name}.${key} is not declared by this config.`;
      const error = child ? valueError(item, child, `${name}.${key}`) : null;
      if (error) return error;
    }
  }
  return null;
}

export function configError(
  strategy: Strategy,
  values: Record<string, unknown>,
): string | null {
  const schema = strategy.config_schema;
  if (!schema || schema.version !== 1)
    return "Configuration schema unavailable. Ask an administrator to refresh this strategy from its artifact.";
  const merged = effectiveConfig(strategy, values);
  const error = valueError(merged, schema, "Configuration");
  if (error) return error;
  const instrument = Object.keys(schema.properties).find(
    (key) => schema.properties[key].format === "instrument-id",
  );
  const bar = Object.keys(schema.properties).find(
    (key) => schema.properties[key].format === "bar-type",
  );
  if (
    instrument &&
    bar &&
    typeof merged[instrument] === "string" &&
    typeof merged[bar] === "string" &&
    !String(merged[bar]).startsWith(String(merged[instrument]) + "-")
  )
    return `${bar.replaceAll("_", " ")} must match ${instrument.replaceAll("_", " ")}.`;
  return null;
}
