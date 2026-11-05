import assert from 'node:assert/strict';
import {read} from '../scripts/opencli/tzzb_raw.mjs';

let accounts;
let submitted;
globalThis.document = {cookie: ''};
globalThis.fetch = async (url, options) => {
  if (url.endsWith('account_list')) return {status: 200, text: async () => JSON.stringify({code: 0, ex_data: accounts})};
  submitted = Object.fromEntries(options.body);
  return {status: 200, text: async () => '{}'};
};
const page = {goto: async () => {}, evaluate: code => eval(code)};
accounts = {manual: [{manualid: 42}], common: [{fund_key: 'equity'}], rzrq: [], fund: []};
await read(page, {kind: 'positions', account: 0});
assert.equal(submitted.manual_id, '42');
await read(page, {kind: 'positions', account: 1});
assert.equal(submitted.fund_key, 'equity');
for (const value of ["x' OR true", 'x\n', -1, 1.2, true, {}, Number.MAX_SAFE_INTEGER + 1]) {
  accounts.manual[0].manualid = value;
  await assert.rejects(read(page, {kind: 'positions', account: 0}), /unsafe account identifier/);
}
