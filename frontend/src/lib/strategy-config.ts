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
  if (
    field.anyOf &&
    !field.anyOf.some((variant) => !valueError(value, variant, name))
  )
    return `${name} does not match its declared type.`;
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
  if (
    typeof value === "number" ||
    (typeof value === "string" && fieldVariants(field).some((variant) => variant.format === "decimal"))
  ) {
    const compare = (bound: number) =>
      typeof value === "number"
        ? Math.sign(value - bound)
        : compareDecimal(value, bound);
    if (field.minimum !== undefined && compare(field.minimum) < 0)
      return `${name} must be at least ${field.minimum}.`;
    if (field.maximum !== undefined && compare(field.maximum) > 0)
      return `${name} must be at most ${field.maximum}.`;
    if (
      field.exclusiveMinimum !== undefined &&
      compare(field.exclusiveMinimum) <= 0
    )
      return `${name} must be greater than ${field.exclusiveMinimum}.`;
    if (
      field.exclusiveMaximum !== undefined &&
      compare(field.exclusiveMaximum) >= 0
    )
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
    const size = Object.keys(values).length;
    if (
      (field.minProperties !== undefined && size < field.minProperties) ||
      (field.maxProperties !== undefined && size > field.maxProperties)
    )
      return `${name} has an invalid number of properties.`;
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
  const instruments = Object.keys(schema.properties).filter(
    (key) =>
      hasFormat(schema.properties[key], "instrument-id") &&
      typeof merged[key] === "string",
  );
  const bars = Object.keys(schema.properties).filter(
    (key) =>
      hasFormat(schema.properties[key], "bar-type") &&
      typeof merged[key] === "string",
  );
  if (
    instruments.length === 1 &&
    bars.length === 1 &&
    !String(merged[bars[0]]).startsWith(String(merged[instruments[0]]) + "-")
  )
    return `${bars[0].replaceAll("_", " ")} must match ${instruments[0].replaceAll("_", " ")}.`;
  return null;
}

// Compare decimal strings exactly without rounding quantities through JS floats.
function compareDecimal(value: string, bound: number): number {
  if (!Number.isFinite(bound)) return 0; // The backend remains authoritative for unusually large bounds.
  const parts = (text: string) => {
    const match = /^([+-]?)(\d*)(?:\.(\d*))?(?:[eE]([+-]?\d+))?$/.exec(
      text.replaceAll("_", "").trim(),
    )!;
    const full = (match[2] + (match[3] ?? "")).replace(/^0+/, "");
    const digits = full.replace(/0+$/, "");
    return {
      sign: digits.length ? (match[1] === "-" ? -1 : 1) : 0,
      digits,
      exponent:
        BigInt(match[4] ?? 0) -
        BigInt((match[3] ?? "").length) +
        BigInt(full.length - digits.length),
    };
  };
  const a = parts(value),
    b = parts(String(bound));
  if (a.sign !== b.sign) return Math.sign(a.sign - b.sign);
  if (!a.sign) return 0;
  const orderA = BigInt(a.digits.length) + a.exponent,
    orderB = BigInt(b.digits.length) + b.exponent;
  if (orderA !== orderB) return (orderA < orderB ? -1 : 1) * a.sign;
  const length = Math.max(a.digits.length, b.digits.length);
  const x = a.digits.padEnd(length, "0"),
    y = b.digits.padEnd(length, "0");
  return (x === y ? 0 : x < y ? -1 : 1) * a.sign;
}

export function hasFormat(field: ConfigFieldSchema, format: string): boolean {
  return (
    field.format === format ||
    !!field.anyOf?.some((variant) => hasFormat(variant, format)) ||
    (!!field.items && hasFormat(field.items, format)) ||
    (typeof field.additionalProperties === "object" &&
      hasFormat(field.additionalProperties, format))
  );
}

function formattedValues(
  value: unknown,
  field: ConfigFieldSchema,
  format: string,
): string[] {
  if (value === null || value === undefined) return [];
  const found: string[] =
    typeof value === "string" && field.format === format ? [value] : [];
  for (const variant of field.anyOf ?? [])
    if (!valueError(value, variant, "Value"))
      found.push(...formattedValues(value, variant, format));
  if (Array.isArray(value))
    for (const item of value)
      found.push(...formattedValues(item, field.items ?? {}, format));
  else if (typeof value === "object")
    for (const [key, item] of Object.entries(value)) {
      const child =
        field.properties?.[key] ??
        (typeof field.additionalProperties === "object"
          ? field.additionalProperties
          : {});
      found.push(...formattedValues(item, child, format));
    }
  return found;
}

export function fieldVariants(field: ConfigFieldSchema): ConfigFieldSchema[] {
  if (!field.anyOf) return [field];
  const { anyOf, ...common } = field;
  return anyOf.flatMap((variant) => fieldVariants({ ...common, ...variant }));
}

export function configInstruments(
  strategy: Strategy,
  values: Record<string, unknown>,
): string[] {
  const config = effectiveConfig(strategy, values);
  const ids: string[] = [];
  for (const [key, field] of Object.entries(
    strategy.config_schema?.properties ?? {},
  )) {
    const value = config[key];
    const instruments = formattedValues(value, field, "instrument-id");
    const bars = formattedValues(value, field, "bar-type");
    if (key === "instrument_id" && typeof value === "string")
      instruments.push(value);
    if (key === "bar_type" && typeof value === "string") bars.push(value);
    instruments.push(
      ...bars.map((bar) =>
        bar
          .split("@")[0]
          .replace(/-\d+-[A-Z_]+-[A-Z]+-(?:EXTERNAL|INTERNAL)$/, ""),
      ),
    );
    for (const instrument of instruments)
      if (instrument && !ids.includes(instrument)) ids.push(instrument);
  }
  return ids;
}

export function presetSummary(
  strategy: Strategy | undefined,
  config: Record<string, unknown>,
): string {
  if (!strategy?.config_schema) return "Saved configuration";
  const fields = Object.entries(strategy.config_schema.properties).filter(
    ([key]) => Object.hasOwn(config, key),
  );
  const selected = fields
    .filter(([, field]) => !hasFormat(field, "bar-type"))
    .sort(
      (a, b) =>
        Number(hasFormat(b[1], "instrument-id")) -
        Number(hasFormat(a[1], "instrument-id")),
    )
    .slice(0, 3);
  return (
    selected
      .map(
        ([key]) =>
          `${key.replaceAll("_", " ")}: ${JSON.stringify(config[key])}`,
      )
      .join(" · ") || "No strategy-specific parameters"
  );
}
