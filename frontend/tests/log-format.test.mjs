import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
import ts from 'typescript';

function loadLogFormat() {
  const module = { exports: {} };
  const source = fs.readFileSync(
    new URL('../src/lib/log-format.ts', import.meta.url),
    'utf8',
  );
  const js = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
    },
  }).outputText;
  vm.runInNewContext(js, { module, exports: module.exports });
  return module.exports;
}

const { classifyLogLine, logLineClassName, stripAnsi } = loadLogFormat();

test('classifies buy order lines as buy', () => {
  assert.equal(classifyLogLine('2026-12-08T12:00:00Z [INFO] Submitted BUY 0.001'), 'buy');
  assert.equal(classifyLogLine('OrderInitialized(order_side=BUY, qty=1)'), 'buy');
  assert.equal(classifyLogLine('OrderSide.BUY filled @ 50000'), 'buy');
  assert.equal(classifyLogLine('Fill: BUY 0.001 @ 50000.0'), 'buy');
});

test('classifies sell order lines as sell', () => {
  assert.equal(classifyLogLine('2026-12-08T12:00:00Z [INFO] Submitted SELL 0.001'), 'sell');
  assert.equal(classifyLogLine('OrderInitialized(side=SELL, qty=1)'), 'sell');
  assert.equal(classifyLogLine('OrderSide.SELL filled @ 50000'), 'sell');
  assert.equal(classifyLogLine('Fill: SELL 0.001 @ 50000.0'), 'sell');
});

test('classifies warning lines from level or text', () => {
  assert.equal(classifyLogLine('reconnect scheduled', 'WARNING'), 'warning');
  assert.equal(classifyLogLine('reconnect scheduled', 'warn'), 'warning');
  assert.equal(classifyLogLine('2026-12-08T12:00:00Z [WRN] Rate limit approaching'), 'warning');
  assert.equal(classifyLogLine('WARNING: stale bar received'), 'warning');
});

test('classifies error lines from level or text', () => {
  assert.equal(classifyLogLine('socket closed', 'ERROR'), 'error');
  assert.equal(classifyLogLine('fatal crash', 'CRITICAL'), 'error');
  assert.equal(classifyLogLine('2026-12-08T12:00:00Z [ERR] Order rejected'), 'error');
  assert.equal(classifyLogLine('Error: connection refused'), 'error');
  assert.equal(classifyLogLine('Traceback (most recent call last):'), 'error');
  assert.equal(classifyLogLine('RuntimeError: invalid credentials'), 'error');
});

test('error and warning take precedence over buy and sell', () => {
  assert.equal(classifyLogLine('ERROR: failed to submit BUY order'), 'error');
  assert.equal(classifyLogLine('Failed to place SELL order', 'ERROR'), 'error');
  assert.equal(classifyLogLine('WARNING: retrying SELL order'), 'warning');
});

test('strips ANSI escape sequences before classifying', () => {
  const ansiBuy = '\u001b[32m[INFO] Submitted BUY 0.01\u001b[0m';
  assert.equal(stripAnsi(ansiBuy), '[INFO] Submitted BUY 0.01');
  assert.equal(classifyLogLine(ansiBuy), 'buy');
});

test('returns distinct class names for buy, sell, warning, error, info', () => {
  const classes = new Set([
    logLineClassName('buy'),
    logLineClassName('sell'),
    logLineClassName('warning'),
    logLineClassName('error'),
    logLineClassName('info'),
  ]);
  assert.equal(classes.size, 5);
});
