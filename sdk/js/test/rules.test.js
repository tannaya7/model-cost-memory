import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { stop, wrap } from "../src/auto.js";
import { fingerprint } from "../src/fingerprint.js";
import { createRulesClient, evaluate } from "../src/rules.js";
// A developer's own TOKENHERON_ settings must never reach these tests.
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const cases = JSON.parse(readFileSync(fileURLToPath(new URL("../../fixtures/rules_cases.json", import.meta.url)), "utf8")).cases;

// ---------------------------------------------------------------- the same cases as the Python tests

for (const c of cases) {
  test(`rules like the Python evaluator: ${c.name}`, () => {
    const got = evaluate(c.rules, c.text, { truncated: c.truncated === true });
    if (c.passed === null) assert.equal(got, null);
    else assert.deepEqual(got, { passed: c.passed, reasons: c.reasons });
  });
}

test("a streamed answer cannot tell whether it was cut off, so finish_ok is not judged", () => {
  assert.equal(evaluate([{ type: "finish_ok" }], "x", { truncated: null }), null);
  assert.deepEqual(evaluate([{ type: "non_empty" }], "x", { truncated: null }), { passed: true, reasons: [] });
});

test("evaluating a large answer against several rules stays well under the time budget", () => {
  const text = JSON.stringify({ name: "Ann", items: Array.from({ length: 3000 }, (_, i) => ({ n: i, s: "word " })) }).slice(0, 200000);
  const rules = [{ type: "non_empty" }, { type: "length", max: 300000 }, { type: "regex", pattern: "^\\{", must: "match" }, { type: "forbidden", strings: ["sorry"] }, { type: "finish_ok" }];
  evaluate(rules, text);
  const start = performance.now();
  for (let i = 0; i < 20; i += 1) evaluate(rules, text);
  assert.ok((performance.now() - start) / 20 < 5, "under 5 ms per answer");
});

// ---------------------------------------------------------------- the client: lazy, background, never blocking

const SYSTEM = "You are an invoice reader.";
const GROUP = fingerprint(SYSTEM);
const ENTRY = { job: "read-invoices", kind: "RULES", check_version: 3, rules: [{ type: "required_keys", keys: ["total"] }] };
const RULES = { version: "v1", by_job: { "read-invoices": ENTRY }, by_group: { [GROUP]: ENTRY } };

function fakeApi({ status = 200, body = RULES, fail = false } = {}) {
  const calls = [];
  const fetch = async (url, init) => {
    calls.push({ url, init });
    if (fail) throw new Error("offline");
    return { ok: status < 300, status, headers: { get: () => '"abc"' }, json: async () => body };
  };
  return { calls, fetch };
}
const settle = async (client) => { await client.whenIdle(); await new Promise((r) => setImmediate(r)); };

test("the first judge call returns nothing and starts one background fetch; the next call has the verdict", async () => {
  const api = fakeApi();
  const client = createRulesClient({ apiUrl: "http://mcm.test/", apiKey: "k", fetch: api.fetch });
  assert.equal(client.judge("group", GROUP, '{"total":1}'), undefined);
  assert.equal(api.calls.length, 1);
  assert.match(api.calls[0].url, /^http:\/\/mcm\.test\/v1\/check-rules\?groups=[0-9a-f]{64}$/);
  assert.equal(api.calls[0].init.headers["X-API-Key"], "k");
  await settle(client);
  assert.deepEqual(client.judge("group", GROUP, '{"total":1}'), { passed: true, reasons: [], rules_version: "3" });
  assert.deepEqual(client.judge("group", GROUP, '{"x":1}'), { passed: false, reasons: ["missing_key:total"], rules_version: "3" });
  assert.deepEqual(client.judge("job", "read-invoices", "nope"), { passed: false, reasons: ["not_json"], rules_version: "3" });
  assert.equal(api.calls.length, 1, "no refetch within 5 minutes");
});

test("an unknown group gets no result, and is asked about once, not on every call", async () => {
  const api = fakeApi();
  let t = 0;
  const client = createRulesClient({ apiUrl: "http://mcm.test", apiKey: "k", fetch: api.fetch, now: () => t });
  client.judge("group", "a".repeat(64), "x");
  await settle(client);
  assert.equal(api.calls.length, 1);
  t = 20000;
  assert.equal(client.judge("group", "a".repeat(64), "x"), undefined);
  await settle(client);
  assert.equal(api.calls.length, 1, "already asked: no refetch until the 5 minute refresh");
  t = 20001;
  client.judge("group", "b".repeat(64), "x"); // a group never seen before: one more fetch
  await settle(client);
  assert.equal(api.calls.length, 2);
  assert.match(api.calls[1].url, /a{64},b{64}$/);
  t = 20001 + 300001;
  client.judge("group", "a".repeat(64), "x");
  await settle(client);
  assert.equal(api.calls.length, 3, "refreshed after 5 minutes");
});

test("a failed fetch, a bad status or an odd reply leave the run unknown and never throw", async () => {
  for (const api of [fakeApi({ fail: true }), fakeApi({ status: 500 }), fakeApi({ body: { nonsense: true } })]) {
    const client = createRulesClient({ apiUrl: "http://mcm.test", apiKey: "k", fetch: api.fetch });
    assert.equal(client.judge("group", GROUP, '{"total":1}'), undefined);
    await settle(client);
    assert.equal(client.judge("group", GROUP, '{"total":1}'), undefined);
  }
});

test("the last good copy is kept when a later refresh fails, and a 304 keeps it too", async () => {
  let mode = "ok";
  const sent = [];
  const fetch = async (url, init) => {
    sent.push(init.headers["If-None-Match"] ?? null);
    if (mode === "fail") throw new Error("down");
    if (mode === "304") return { ok: false, status: 304, headers: { get: () => null } };
    return { ok: true, status: 200, headers: { get: () => '"v1"' }, json: async () => RULES };
  };
  let t = 0;
  const client = createRulesClient({ apiUrl: "http://mcm.test", apiKey: "k", fetch, now: () => t });
  client.judge("group", GROUP, "x");
  await settle(client);
  for (const next of ["fail", "304"]) {
    mode = next;
    t += 400000;
    assert.deepEqual(client.judge("group", GROUP, '{"total":2}'), { passed: true, reasons: [], rules_version: "3" });
    await settle(client);
  }
  assert.deepEqual(sent, [null, '"v1"', '"v1"']);
});

test("a rule this package does not know sends no result", async () => {
  const api = fakeApi({ body: { ...RULES, by_group: { [GROUP]: { job: "j", kind: "RULES", check_version: 1, rules: [{ type: "sentiment" }] } } } });
  const client = createRulesClient({ apiUrl: "http://mcm.test", apiKey: "k", fetch: api.fetch });
  client.judge("group", GROUP, "x");
  await settle(client);
  assert.equal(client.judge("group", GROUP, "x"), undefined);
});

// ---------------------------------------------------------------- through a wrapped client: only the verdict leaves the app

const tick = async () => { for (let i = 0; i < 3; i += 1) await new Promise((r) => setImmediate(r)); await new Promise((r) => setTimeout(r, 15)); };

function openaiClient(text, finish = "stop") {
  class Completions { create() { return Promise.resolve({ model: "m-1", usage: { prompt_tokens: 10, completion_tokens: 5 }, choices: [{ message: { content: text }, finish_reason: finish }] }); } }
  const completions = new Completions();
  completions._client = { baseURL: "https://api.openai.com/v1" };
  return { chat: { completions } };
}

test("end to end: the verdict is sent, the answer text is not, and a cut-off answer fails finish_ok", async () => {
  const entry = { job: "j", kind: "RULES", check_version: 2, rules: [{ type: "json_valid" }, { type: "finish_ok" }] };
  const api = fakeApi({ body: { ...RULES, by_group: { [GROUP]: entry } } });
  const rules = createRulesClient({ apiUrl: "http://mcm.test", apiKey: "k", fetch: api.fetch });
  const runs = [];
  const opts = { apiKey: "k", apiUrl: "http://mcm.test", sender: { send: (p) => { runs.push(p); return Promise.resolve(true); } }, rules };
  const messages = [{ role: "system", content: SYSTEM }, { role: "user", content: "hi" }];
  const call = (client) => client.chat.completions.create({ model: "m", messages });
  await call(wrap(openaiClient('{"secret_answer": 1}'), opts));
  await tick();
  await settle(rules);
  await call(wrap(openaiClient('{"secret_answer": 1}'), opts));
  await call(wrap(openaiClient('{"secret_answer": 1', "length"), opts));
  await tick();
  stop();
  assert.equal(runs.length, 3);
  assert.deepEqual(runs[0].check_result, { passed: true, reasons: [], rules_version: "2" }, "cold cache: the rules are fetched before the record is sent");
  assert.deepEqual(runs[1].check_result, { passed: true, reasons: [], rules_version: "2" });
  assert.deepEqual(runs[2].check_result, { passed: false, reasons: ["not_json", "cut_off"], rules_version: "2" });
  for (const run of runs) {
    assert.doesNotMatch(JSON.stringify(run), /secret_answer/);
    assert.equal(run.output, "[withheld]");
  }
});
