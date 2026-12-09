import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import test from "node:test";
import ts from "typescript";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");
const require = createRequire(import.meta.url);
const cache = new Map();

function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const module = { exports: {} };
  cache.set(file, module);
  const js = ts.transpileModule(fs.readFileSync(file, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      esModuleInterop: true,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  const localRequire = (specifier) => {
    if (specifier === "@/lib/auth-context") return { useAuth: () => ({ user: { id: "ui-test" } }) };
    if (specifier === "@/lib/settings-data") return { fetchAllPresets: async () => [] };
    if (!specifier.startsWith("@/") && !specifier.startsWith(".")) return require(specifier);
    const base = specifier.startsWith("@/")
      ? path.join(root, specifier.slice(2))
      : path.resolve(path.dirname(file), specifier);
    const target = [base, base + ".ts", base + ".tsx"].find(
      (candidate) => fs.existsSync(candidate) && fs.statSync(candidate).isFile(),
    );
    if (!target) throw new Error(`Cannot load ${specifier}`);
    return load(target);
  };
  vm.runInNewContext(js, { module, exports: module.exports, require: localRequire, structuredClone, console }, { filename: file });
  return module.exports;
}

const {
  normalizeDraftSlug,
  buildStrategyScaffold,
  defaultBacktestRange,
  buildPreviewStrategy,
  withBacktestMarketDefaults,
} = load(path.join(root, "lib/builder.ts"));
const { StrategyConfigEditor } = load(path.join(root, "components/StrategyConfigEditor.tsx"));

test("normalizeDraftSlug sanitizes names and strips .py suffix", () => {
  assert.equal(normalizeDraftSlug("My EMA Bot.py"), "my_ema_bot");
  assert.equal(normalizeDraftSlug("  rsi-cross--v2  "), "rsi_cross_v2");
  assert.equal(normalizeDraftSlug("___"), "");
});

test("buildPreviewStrategy feeds StrategyConfigEditor when validation succeeds", () => {
  assert.equal(buildPreviewStrategy("bad", { valid: false, errors: [], name: null, description: null, class_name: null, config_class: null, default_config: {}, config_schema: null, requires_market_data: false }), null);

  const preview = buildPreviewStrategy("Custom Bot", {
    valid: true,
    errors: [],
    name: "CustomEma",
    description: "Starter",
    class_name: "CustomEma",
    config_class: "CustomEmaConfig",
    default_config: { fast_ema_period: 10 },
    config_schema: {
      version: 1,
      type: "object",
      properties: {
        fast_ema_period: { type: "integer", minimum: 1, default: 10 },
      },
      required: ["fast_ema_period"],
    },
    requires_market_data: false,
  });
  assert.ok(preview);
  const html = renderToStaticMarkup(
    React.createElement(StrategyConfigEditor, {
      strategy: preview,
      value: {},
      onChange: () => {},
    }),
  );
  assert.match(html, /custom_bot-fast_ema_period/);
});

test("defaultBacktestRange returns ordered ISO dates", () => {
  const { start, end } = defaultBacktestRange(new Date("2026-12-09T12:00:00Z"));
  assert.equal(end, "2026-12-09");
  assert.equal(start, "2026-11-09");
});

test("buildStrategyScaffold generates minimal config and strategy classes from name", () => {
  assert.equal(buildStrategyScaffold("   "), null);
  assert.equal(buildStrategyScaffold("___"), null);

  const scaffold = buildStrategyScaffold("EMA Scalper");
  assert.ok(scaffold);
  assert.equal(scaffold.slug, "ema_scalper");
  assert.equal(scaffold.configClassName, "EmaScalperConfig");
  assert.equal(scaffold.strategyClassName, "EmaScalperStrategy");
  assert.match(scaffold.sourceCode, /class EmaScalperConfig\(StrategyConfig, frozen=True\):/);
  assert.match(scaffold.sourceCode, /name: str = "EMA Scalper"/);
  assert.match(scaffold.sourceCode, /class EmaScalperStrategy\(Strategy\):/);
  assert.match(scaffold.sourceCode, /def on_start\(self\) -> None:/);

  const dedup = buildStrategyScaffold("Mean Reversion Strategy");
  assert.equal(dedup?.configClassName, "MeanReversionConfig");
  assert.equal(dedup?.strategyClassName, "MeanReversionStrategy");

  const numeric = buildStrategyScaffold("42 Grid");
  assert.equal(numeric?.configClassName, "S42GridConfig");
});

test("withBacktestMarketDefaults auto-fills empty instrument_id and bar_type without overwriting explicit values", () => {
  const strat = {
    id: "rsi",
    name: "RSI",
    description: "",
    module: "strategies.rsi",
    default_config: { fast_rsi_period: 7 },
    config_schema: {
      version: 1,
      type: "object",
      required: ["instrument_id", "bar_type"],
      properties: {
        instrument_id: { type: "string", format: "instrument-id" },
        bar_type: { type: "string", format: "bar-type" },
        fast_rsi_period: { type: "integer", default: 7 },
      },
    },
  };

  const filled = withBacktestMarketDefaults(strat, {}, "BTCUSDT", "15m");
  assert.equal(filled.instrument_id, "BTCUSDT-LINEAR.BYBIT");
  assert.equal(
    filled.bar_type,
    "BTCUSDT-LINEAR.BYBIT-15-MINUTE-LAST-EXTERNAL",
  );

  const preserved = withBacktestMarketDefaults(
    strat,
    { instrument_id: "ETHUSDT-LINEAR.BYBIT" },
    "BTCUSDT",
    "1h",
  );
  assert.equal(preserved.instrument_id, "ETHUSDT-LINEAR.BYBIT");
  assert.equal(preserved.bar_type, "BTCUSDT-LINEAR.BYBIT-1-HOUR-LAST-EXTERNAL");
});
