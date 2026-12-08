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

// Execute the actual TS/TSX modules without introducing another build/test stack.
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");
const require = createRequire(import.meta.url);
const {QueryClient, QueryClientProvider} = require("@tanstack/react-query");
const {MemoryRouter} = require("react-router-dom");
const cache = new Map();
function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const module = { exports: {} };
  cache.set(file, module);
  const js = ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true, target: ts.ScriptTarget.ES2022 } }).outputText;
  const localRequire = (specifier) => {
    if (specifier === "@/lib/auth-context") return { useAuth: () => ({ user: { id: "ui-test" } }) };
    if (specifier === "@/lib/settings-data") return { fetchAllPresets: async () => [] };
    if (!specifier.startsWith("@/") && !specifier.startsWith(".")) return require(specifier);
    const base = specifier.startsWith("@/") ? path.join(root, specifier.slice(2)) : path.resolve(path.dirname(file), specifier);
    const target = [base, base + ".ts", base + ".tsx"].find((candidate) => fs.existsSync(candidate) && fs.statSync(candidate).isFile());
    if (!target) throw new Error(`Cannot load ${specifier}`);
    return load(target);
  };
  vm.runInNewContext(js, { module, exports: module.exports, require: localRequire, structuredClone, console }, { filename: file });
  return module.exports;
}
const { configError, effectiveConfig } = load(path.join(root, "lib/strategy-config.ts"));
const { StrategyConfigEditor } = load(path.join(root, "components/StrategyConfigEditor.tsx"));
const strategy = (properties, required = [], defaults = {}) => ({id: "arbitrary_custom_name", name: "Custom", module: "custom.artifact", requires_market_data: true, default_config: defaults, config_schema: {version: 1, type: "object", properties, required, additionalProperties: false}});
const render = (definition, values = {}) => renderToStaticMarkup(React.createElement(StrategyConfigEditor, {strategy: definition, value: values, onChange: () => {}}));
const instrument = "ETHUSDT-LINEAR.BYBIT";
const bar = instrument + "-1-MINUTE-LAST-EXTERNAL";
const subscriber = strategy({instrument_id: {type: "string", format: "instrument-id"}, bar_type: {type: "string", format: "bar-type"}}, ["instrument_id", "bar_type"]);

test("an arbitrarily named subscriber never gets sizing fields", () => {
  const html = render(subscriber);
  assert.match(html, /arbitrary_custom_name-instrument_id/);
  assert.match(html, /arbitrary_custom_name-bar_type/);
  assert.doesNotMatch(html, /trade_size|quantity/);
  assert.equal(configError(subscriber, {instrument_id: instrument, bar_type: bar}), null);
});

test("a custom quantity field is rendered and required from its schema", () => {
  const trading = strategy({quantity: {type: "string", format: "decimal"}}, ["quantity"]);
  const html = render(trading);
  assert.match(html, /arbitrary_custom_name-quantity/);
  assert.match(html, /required=""/);
  assert.doesNotMatch(html, /trade_size/);
  assert.match(configError(trading, {}), /quantity.*required/);
  assert.equal(configError(trading, {quantity: "1.25"}), null);
});

test("false zero empty text and null defaults retain their exact values", () => {
  const definition = strategy({enabled: {type: "boolean", default: false}, count: {type: "integer", default: 0}, label: {type: "string", default: ""}, note: {anyOf: [{type: "string"}, {type: "null"}], default: null}});
  const merged = effectiveConfig(definition, {});
  assert.equal(JSON.stringify(merged), JSON.stringify({enabled: false, count: 0, label: "", note: null}));
  assert.equal(configError(definition, {}), null);
  assert.match(render(definition), /value="false" selected=""/);
});

test("class defaults apply before application defaults and run overrides", () => {
  const definition = strategy({count: {type: "integer", default: 7}}, [], {count: 10});
  assert.equal(effectiveConfig(definition, {}).count, 10);
  assert.equal(effectiveConfig(definition, {count: 0}).count, 0);
});

test("missing schemas and obsolete saved fields are actionable", () => {
  assert.match(configError({...subscriber, config_schema: null}, {}), /schema unavailable/);
  assert.match(render({...subscriber, config_schema: null}), /schema unavailable/);
  assert.match(configError(subscriber, {instrument_id: instrument, bar_type: bar, trade_size: "1"}), /not declared/);
  assert.match(render(subscriber, {trade_size: "1"}), /Remove obsolete fields/);
});

test("typed nested JSON values and numeric bounds are validated", () => {
  const definition = strategy({levels: {type: "array", items: {type: "integer"}}, period: {type: "integer", minimum: 1}});
  assert.match(configError(definition, {levels: ["1"], period: 2}), /integer/);
  assert.match(configError(definition, {period: 0}), /at least 1/);
  assert.equal(configError(definition, {levels: [1,2], period: 1}), null);
});

test("an empty config class renders no invented inputs", () => {
  const html = render(strategy({}));
  assert.doesNotMatch(html, /<input|<select|<textarea/);
});

test("nullable sibling constraints, decimal bounds and mapping sizes match backend rules", () => {
  const nullable = strategy({limit: {anyOf: [{type: 'integer'}, {type: 'null'}], minimum: 1}});
  assert.match(configError(nullable, {limit: 0}), /at least 1/);
  assert.equal(configError(nullable, {limit: null}), null);
  const decimal = strategy({quantity: {type: 'string', format: 'decimal', exclusiveMinimum: 0}});
  assert.match(configError(decimal, {quantity: '0'}), /greater than 0/);
  assert.match(configError(decimal, {quantity: '-5'}), /greater than 0/);
  assert.equal(configError(decimal, {quantity: '1e-9999'}), null);
  const exact = strategy({amount: {type:'string', format:'decimal', maximum: 0.1}});
  assert.match(configError(exact, {amount:'0.100000000000000000001'}), /at most/);
  const mapping = strategy({values: {type: 'object', minProperties: 1}});
  assert.match(configError(mapping, {values: {}}), /properties/);
});

test("nullable multi-instrument configs and source-derived summaries remain valid", () => {
  const { configInstruments, presetSummary, fieldVariants } = load(path.join(root, 'lib/strategy-config.ts'));
  const definition = strategy({leg1: {anyOf:[{type:'string', format:'instrument-id'}, {type:'null'}]}, leg2:{type:'string',format:'instrument-id'}, leg2_bar:{type:'string',format:'bar-type'}, quantity:{type:'string',format:'decimal'}});
  const values = {leg1:'BTCUSDT-LINEAR.BYBIT', leg2:instrument, leg2_bar:bar, quantity:'1.25'};
  assert.equal(configError(definition, values), null);
  assert.equal(JSON.stringify(configInstruments(definition, values)), JSON.stringify(['BTCUSDT-LINEAR.BYBIT', instrument]));
  assert.match(presetSummary(definition, values), /leg1/);
  assert.doesNotMatch(presetSummary(definition, values), /No market data/);
  const union = {anyOf: [{anyOf:[{type:'string'},{type:'null'}]}, {type:'integer'}],default:null};
  assert.equal(fieldVariants(union).length, 3);
  assert.match(render(strategy({value:union})), /Set a value/);
});


test("required custom parameters are disclosed and the validation summary is outside details", () => {
  const {DeploymentConfig} = load(path.join(root, "components/DeploymentConfig.tsx"));
  const query = new QueryClient();
  query.setQueryData(["strategy-presets", "ui-test"], []);
  const html = renderToStaticMarkup(React.createElement(QueryClientProvider, {client: query}, React.createElement(MemoryRouter, null, React.createElement(DeploymentConfig, {strategy: subscriber, value:{}, onChange:() => {}}))));
  assert.match(html, /<details open=""/);
  assert.ok(html.indexOf('role="alert"') < html.indexOf('<details'));
  assert.match(html, /instrument_id.*required/);
  query.clear();
});

test("nullable decimal unions enforce outer bounds", () => {
  const definition = strategy({quantity: {anyOf: [{type:'string', format:'decimal'}, {type:'null'}], exclusiveMinimum:0}});
  assert.match(configError(definition, {quantity:'-5'}), /greater than 0/);
  assert.match(configError(definition, {quantity:'0'}), /greater than 0/);
  assert.equal(configError(definition, {quantity:'0.01'}), null);
  assert.equal(configError(definition, {quantity:null}), null);
});
