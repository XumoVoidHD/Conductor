import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import test from "node:test";
import ts from "typescript";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../src");
const require = createRequire(import.meta.url);

function loadUtils() {
  const file = path.join(root, "lib/utils.ts");
  const module = { exports: {} };
  const js = ts.transpileModule(fs.readFileSync(file, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      esModuleInterop: true,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  vm.runInNewContext(js, { module, exports: module.exports, require }, { filename: file });
  return module.exports;
}

const { sideTone, parsePnlNumber, pnlTone } = loadUtils();

test("sideTone maps order and position sides to buy, sell, or neutral", () => {
  assert.equal(sideTone("BUY"), "buy");
  assert.equal(sideTone("LONG"), "buy");
  assert.equal(sideTone("SELL"), "sell");
  assert.equal(sideTone("SHORT"), "sell");
  assert.equal(sideTone("FLAT"), "neutral");
  assert.equal(sideTone(""), "neutral");
  assert.equal(sideTone(undefined), "neutral");
});

test("parsePnlNumber extracts signed numeric values from currency-formatted strings", () => {
  assert.equal(parsePnlNumber("-12.45 USDT"), -12.45);
  assert.equal(parsePnlNumber("+48.20 USDT"), 48.2);
  assert.equal(parsePnlNumber("1,234.50 USDT"), 1234.5);
  assert.equal(parsePnlNumber("-0.01"), -0.01);
  assert.equal(parsePnlNumber("0.00 USDT"), 0);
  assert.equal(parsePnlNumber(0), 0);
  assert.equal(parsePnlNumber(-5), -5);
  assert.equal(parsePnlNumber(10.5), 10.5);
  assert.equal(parsePnlNumber("—"), null);
  assert.equal(parsePnlNumber(""), null);
  assert.equal(parsePnlNumber(null), null);
  assert.equal(parsePnlNumber(undefined), null);
});

test("pnlTone classifies positive, negative, zero, and missing PnL values", () => {
  assert.equal(pnlTone("-12.45 USDT"), "negative");
  assert.equal(pnlTone("-0.01"), "negative");
  assert.equal(pnlTone(-5), "negative");

  assert.equal(pnlTone("+48.20 USDT"), "positive");
  assert.equal(pnlTone("1,234.50 USDT"), "positive");
  assert.equal(pnlTone(10.5), "positive");

  assert.equal(pnlTone("0.00 USDT"), "neutral");
  assert.equal(pnlTone(0), "neutral");
  assert.equal(pnlTone("—"), "neutral");
  assert.equal(pnlTone(""), "neutral");
  assert.equal(pnlTone(null), "neutral");
  assert.equal(pnlTone(undefined), "neutral");
});
