import assert from "node:assert/strict";
import { test } from "node:test";
import { instrument } from "../src/edge.js";
import { createRulesClient } from "../src/rules.js";
import { fingerprint } from "../src/fingerprint.js";
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const SYSTEM = "Write a short journal prompt.";
const GROUP = fingerprint(SYSTEM);
const ENTRY = { job: "writing-prompts", kind: "RULES", check_version: 2, rules: [{ type: "non_empty" }] };
const RULES = { version: "v1", by_job: { "writing-prompts": ENTRY }, by_group: { [GROUP]: ENTRY } };
const ANSWER = { id: "x", model: "m", choices: [{ message: { content: "Write about the rain at dawn." }, finish_reason: "stop" }], usage: { prompt_tokens: 9, completion_tokens: 8, total_tokens: 17 } };

class Completions { create() { return Promise.resolve(structuredClone(ANSWER)); } }
const client = () => ({ chat: { completions: new Completions() } });
const env = { TOKENHERON_API_URL: "https://mcm.example", TOKENHERON_API_KEY: "k" };

/** A fake server: GET /v1/check-rules answers after `delay` ms (or fails), POST /v1/runs is recorded. */
function fakeServer({ delay = 0, fail = false } = {}) {
  const runs = [];
  const calls = [];
  const fetch = async (url, init) => {
    calls.push(url);
    if (String(url).includes("/v1/check-rules")) {
      if (delay) await new Promise((r) => setTimeout(r, delay));
      if (fail) throw new Error("offline");
      return { ok: true, status: 200, headers: { get: () => '"e"' }, json: async () => RULES };
    }
    runs.push(JSON.parse(init.body));
    return { ok: true, status: 200 };
  };
  return { runs, calls, fetch };
}

async function oneRequest(server, { rules, wait = true } = {}) {
  const waited = [];
  const ctx = { waitUntil: (p) => waited.push(p) };
  const heron = instrument(env, ctx, { fetch: server.fetch, rules });
  const t0 = Date.now();
  await heron.wrap(client()).chat.completions.create({ model: "m", messages: [{ role: "system", content: SYSTEM }, { role: "user", content: "secret question" }] });
  const appWaited = Date.now() - t0; // what the app's own call took: must not include the rules wait
  if (wait) await Promise.all(waited);
  return { appWaited };
}

test("cold start (a fresh isolate, empty cache): the rules are fetched BEFORE the record is sent, so the first call carries its verdict", async () => {
  const server = fakeServer({ delay: 400 });
  const rules = createRulesClient({ apiUrl: "https://mcm.example", apiKey: "k", fetch: server.fetch });
  const { appWaited } = await oneRequest(server, { rules });
  assert.equal(server.runs.length, 1);
  assert.deepEqual(server.runs[0].check_result, { passed: true, reasons: [], rules_version: "2" });
  assert.equal(server.runs[0].check_unavailable, undefined);
  assert.ok(appWaited < 250, `the app's own call is not held up (took ${appWaited} ms)`);
  assert.doesNotMatch(JSON.stringify(server.runs[0]), /rain at dawn|secret question/, "no text is sent");
  assert.equal(server.runs[0].output, "[withheld]");
});

test("a rules server that is too slow: the record is still sent after about 1.5 s, flagged, and the call is never held up", async () => {
  const server = fakeServer({ delay: 4000 });
  const rules = createRulesClient({ apiUrl: "https://mcm.example", apiKey: "k", fetch: server.fetch, timeoutMs: 100 });
  const t0 = Date.now();
  const { appWaited } = await oneRequest(server, { rules });
  assert.ok(appWaited < 400);
  assert.ok(Date.now() - t0 < 2500, "the record waits for the rules at most about 1.5 s");
  assert.equal(server.runs.length, 1);
  assert.equal(server.runs[0].check_result, undefined);
  assert.equal(server.runs[0].check_unavailable, true, "flagged so the server can fall back");
});

test("rules that cannot be fetched at all: the record is sent flagged, nothing throws, and the next call does not wait again", async () => {
  const server = fakeServer({ fail: true });
  const rules = createRulesClient({ apiUrl: "https://mcm.example", apiKey: "k", fetch: server.fetch });
  await oneRequest(server, { rules });
  const t0 = Date.now();
  await oneRequest(server, { rules });
  assert.equal(server.runs.length, 2);
  assert.ok(server.runs.every((r) => r.check_unavailable === true && r.check_result === undefined));
  assert.ok(Date.now() - t0 < 300, "no second wait while the server is down");
});
