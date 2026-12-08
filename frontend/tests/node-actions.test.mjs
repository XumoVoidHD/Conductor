import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import test from 'node:test';
import ts from 'typescript';

class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}
function fixture(responses) {
  const calls = [];
  let generation = 0;
  const module = {exports:{}};
  const source = fs.readFileSync(new URL('../src/lib/node-actions.ts', import.meta.url), 'utf8');
  const js = ts.transpileModule(source, {compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022}}).outputText;
  vm.runInNewContext(js, {module, exports:module.exports, setTimeout:resolve => queueMicrotask(resolve), require:() => ({ApiError, getAuthGeneration:() => generation, api:async (...args) => {
    calls.push(args);
    assert.ok(responses.length, 'Unexpected additional request');
    const next=responses.shift();
    const response=typeof next === 'function' ? next() : next;
    if(response instanceof Error) throw response;
    return response;
  }})});
  return {calls, changeAccount:() => generation++, deleteWorker:module.exports.deleteWorker};
}

test('successful deletion needs one mutation and no probes', async () => {
  const f=fixture([{status:'ok'}]);
  await f.deleteWorker('tn/test');
  assert.equal(f.calls.length,1);
  assert.equal(f.calls[0][0],'/api/v1/nodes/tn%2Ftest');
  assert.equal(f.calls[0][1].method,'DELETE');
});
test('lost deletion response is reconciled without repeating the mutation', async () => {
  const f=fixture([new ApiError('network changed',0),new ApiError('network changed',0),{node_id:'tn-test'},new ApiError('not found',404)]);
  assert.equal((await f.deleteWorker('tn-test')).status,'ok');
  assert.equal(f.calls.filter(([, options]) => options?.method==='DELETE').length,1);
  assert.equal(f.calls.length,4);
});
test('a worker which still exists never yields a successful deletion', async () => {
  const f=fixture([new ApiError('network changed',0),{},{},{},{}]);
  await assert.rejects(f.deleteWorker('tn-test'), /could not be confirmed/);
  assert.equal(f.calls.length,5);
});
test('HTTP failures and changed authorization are preserved', async () => {
  const initial=fixture([new ApiError('denied',403)]);
  await assert.rejects(initial.deleteWorker('tn-test'),error=>error.status===403);
  assert.equal(initial.calls.length,1);
  const changed=fixture([new ApiError('network changed',0),new ApiError('session changed',401)]);
  await assert.rejects(changed.deleteWorker('tn-test'),error=>error.status===401);
  assert.equal(changed.calls.length,2);
});


test('an account switch cannot turn an ownership 404 into deletion success', async () => {
  const f=fixture([new ApiError('network changed',0),() => {
    f.changeAccount();
    return new ApiError('not found for new account',404);
  }]);
  await assert.rejects(f.deleteWorker('tn-test'),error=>error.status===401 && /Session changed/.test(error.message));
  assert.equal(f.calls.length,2);
});
test('an account switch before reconciliation prevents further requests', async () => {
  const f=fixture([() => { f.changeAccount(); return new ApiError('network changed',0); }]);
  await assert.rejects(f.deleteWorker('tn-test'),error=>error.status===401);
  assert.equal(f.calls.length,1);
});
