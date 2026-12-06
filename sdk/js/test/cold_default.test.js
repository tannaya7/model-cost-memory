import assert from "node:assert/strict";
import { test } from "node:test";
import { instrument } from "../src/edge.js";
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

async function oneRequest(server) {
  const waited = [];
  const ctx = { waitUntil: (p) => waited.push(p) };
  const heron = instrument(env, ctx, { fetch: server.fetch });
  await heron.wrap(client()).chat.completions.create({ model: "m", messages: [{ role: "system", content: SYSTEM }, { role: "user", content: "secret question" }] });
  await Promise.all(waited);
}

test("the default rules client (module cache) also judges the first call of a fresh isolate, and a warm isolate does not wait again", async () => {
  const server = fakeServer({ delay: 20 });
  await oneRequest(server);
  await oneRequest(server);
  assert.equal(server.runs.length, 2);
  assert.deepEqual(server.runs[0].check_result, { passed: true, reasons: [], rules_version: "2" });
  assert.deepEqual(server.runs[1].check_result, { passed: true, reasons: [], rules_version: "2" });
  assert.equal(server.calls.filter((u) => String(u).includes("check-rules")).length, 1, "one fetch, then the cache is used");
});

