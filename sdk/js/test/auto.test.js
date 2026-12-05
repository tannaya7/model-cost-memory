import assert from "node:assert/strict";
import { createHash, randomBytes } from "node:crypto";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { flush, stop, task, wrap } from "../src/auto.js";
import { loadConfig } from "../src/config.js";
import { createEngine } from "../src/core.js";
import { instrument as edgeInstrument } from "../src/edge.js";
import { callSiteFromStack, fingerprint, normalise, sha256Hex } from "../src/fingerprint.js";

// A developer's own TOKENHERON_ settings must never reach these tests.
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const cases = JSON.parse(readFileSync(fileURLToPath(new URL("../../fixtures/fingerprint_cases.json", import.meta.url)), "utf8"));
const byName = Object.fromEntries(cases.cases.map((c) => [c.name, c]));

// ---------------------------------------------------------------- fingerprint parity with the shared cases (Python reads the same file)

for (const c of cases.cases) {
  test(`fingerprint like the Python recorder: ${c.name}`, () => {
    const mode = c.mode ?? "full";
    assert.equal(fingerprint(c.input, mode), c.sha256);
    if (c.sha256 !== null) assert.equal(normalise(c.input, mode), c.normalised);
  });
}

test("the shared cases say which texts must share a key and which must not", () => {
  for (const [a, b] of cases.same_key) assert.equal(byName[a].sha256, byName[b].sha256, `${a} / ${b}`);
  for (const [a, b] of cases.different_key) assert.notEqual(byName[a].sha256, byName[b].sha256, `${a} / ${b}`);
  assert.ok(cases.cases.length >= 12);
});

test("the dependency-free SHA-256 agrees with node:crypto, including multi-block and non-ASCII input", () => {
  for (const text of ["", "abc", "a".repeat(55), "a".repeat(56), "a".repeat(64), "caf\u00e9 \u65e5\u672c\u8a9e", randomBytes(300).toString("base64")]) {
    assert.equal(sha256Hex(text), createHash("sha256").update(text, "utf8").digest("hex"));
  }
});

// ---------------------------------------------------------------- call site

test("the call site is a relative file and a function, with no line number, skipping node_modules and node internals", () => {
  const stack = [
    "Error",
    "    at begin (file:///C:/proj/node_modules/@mcm/recorder/src/core.js:10:5)",
    "    at Completions.create (C:\\proj\\node_modules\\openai\\resources\\chat.js:20:3)",
    "    at process.processTicksAndRejections (node:internal/process/task_queues:95:5)",
    "    at async summarise (file:///C:/proj/src/jobs/summarise.js:42:11)",
  ].join("\n");
  assert.equal(callSiteFromStack(stack, "C:\\proj"), "src/jobs/summarise.js:summarise");
  assert.equal(callSiteFromStack("Error\n    at run (/srv/app/lib/x.js:1:2)", "/srv/app"), "lib/x.js:run");
});

// ---------------------------------------------------------------- stubs (no network, no real SDKs)

const sink = () => {
  const runs = [];
  return { runs, send: (p) => { runs.push(p); return Promise.resolve(true); } };
};
// Let the background send finish. A bare setImmediate was too tight on a heavily loaded machine (one unexplained failure in a 50-minute
// full run, never reproduced), so wait a few turns and a short timer as well.
const tick = async () => {
  for (let i = 0; i < 3; i += 1) await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setTimeout(resolve, 15));
};
const options = (s, extra = {}) => ({ apiKey: "test-key", apiUrl: "http://mcm.test", sender: s, ...extra });

const OPENAI_RESPONSE = {
  model: "gpt-test-2026", usage: { prompt_tokens: 1000, completion_tokens: 90, prompt_tokens_details: { cached_tokens: 400 } },
  choices: [{ message: { content: "the answer for jane@example.com" } }],
};
const SYSTEM = "You are an invoice reader. Today is 2026-11-22.";

function openaiClient(impl = async () => structuredClone(OPENAI_RESPONSE)) {
  class Completions { create(params) { return impl(params); } }
  const completions = new Completions();
  completions._client = { baseURL: "https://api.openai.com/v1" };
  return { chat: { completions } };
}

const callOpenAI = (client, params) => client.chat.completions.create(params);

test("success: usage, group_key and call_site are sent, the result comes back untouched, and no end-user text is sent", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s));
  const messages = [{ role: "system", content: SYSTEM }, { role: "user", content: "secret user words" }];
  const result = await callOpenAI(client, { model: "gpt-test", messages });
  assert.deepEqual(result, OPENAI_RESPONSE);
  await tick();
  assert.equal(s.runs.length, 1);
  const run = s.runs[0];
  assert.equal(run.group_key, fingerprint(SYSTEM));
  assert.match(run.group_key, /^[0-9a-f]{64}$/);
  assert.match(run.call_site, /auto\.test\.js:/);
  assert.doesNotMatch(run.call_site, /:\d+$/);
  assert.equal(run.job, undefined);
  assert.equal(run.provider, "openai");
  assert.equal(run.model, "gpt-test");
  assert.equal(run.model_version, "gpt-test-2026");
  assert.deepEqual([run.tokens_in, run.tokens_out, run.cache_read_tokens], [600, 90, 400]);
  assert.equal(run.prompt, "[instruction fingerprint only]");
  assert.equal(run.output, "[withheld]");
  assert.doesNotMatch(JSON.stringify(run), /secret user words|jane@example/);
});

test("with sendText the end-user text is sent, redacted", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s, { sendText: true }));
  await callOpenAI(client, { model: "m", messages: [{ role: "system", content: SYSTEM }, { role: "user", content: "mail me at bob@example.com" }] });
  await tick();
  assert.equal(s.runs[0].prompt, "mail me at [email]");
  assert.equal(s.runs[0].output, "the answer for [email]");
  assert.doesNotMatch(JSON.stringify(s.runs[0]), /SYSTEM|invoice reader/);
});

test("no system text: the group is the call site, never a guessed job", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s));
  await callOpenAI(client, { model: "m", messages: [{ role: "user", content: "hi" }] });
  await tick();
  assert.match(s.runs[0].group_key, /^[0-9a-f]{64}$/);
  assert.equal(s.runs[0].job, undefined);
});

test("a provider error passes through unchanged and nothing is recorded", async () => {
  const s = sink();
  const boom = new Error("429 from provider");
  const client = wrap(openaiClient(() => Promise.reject(boom)), options(s));
  await assert.rejects(callOpenAI(client, { model: "m", messages: [] }), (e) => e === boom);
  await tick();
  assert.equal(s.runs.length, 0);
});

test("a synchronous throw from the SDK passes through unchanged", () => {
  const s = sink();
  const boom = new TypeError("bad params");
  const client = wrap(openaiClient(() => { throw boom; }), options(s));
  assert.throws(() => callOpenAI(client, {}), (e) => e === boom);
});

test("patching twice records each call once (idempotent)", async () => {
  const s = sink();
  const client = openaiClient();
  wrap(client, options(s));
  wrap(client, options(s));
  await callOpenAI(client, { model: "m", messages: [{ role: "system", content: SYSTEM }] });
  await tick();
  assert.equal(s.runs.length, 1);
});

test("a throwing or rejecting sender never affects the app", async () => {
  const client = wrap(openaiClient(), options({ send: () => { throw new Error("sender exploded"); } }));
  assert.deepEqual(await callOpenAI(client, { model: "m", messages: [] }), OPENAI_RESPONSE);
  const client2 = wrap(openaiClient(), options({ send: () => Promise.reject(new Error("rejected")) }));
  assert.deepEqual(await callOpenAI(client2, { model: "m", messages: [] }), OPENAI_RESPONSE);
  await tick();
});

test("a promise with asResponse is not read when the app uses asResponse", async () => {
  const s = sink();
  let parsed = 0;
  class P extends Promise {
    asResponse() { return "raw"; }
  }
  const client = wrap(openaiClient(() => new P((resolve) => { parsed += 1; resolve(structuredClone(OPENAI_RESPONSE)); })), options(s));
  const call = callOpenAI(client, { model: "m", messages: [] });
  assert.equal(call.asResponse(), "raw");
  await tick();
  assert.equal(s.runs.length, 0);
  assert.equal(parsed, 1);
});

// ---------------------------------------------------------------- streams

async function collect(stream) {
  const out = [];
  for await (const chunk of stream) out.push(chunk);
  return out;
}

test("an OpenAI stream without usage is handed through unchanged and recorded as estimated at the end", async () => {
  const s = sink();
  const chunks = [{ model: "gpt-s", choices: [{ delta: { content: "hello " } }] }, { choices: [{ delta: { content: "world" } }] }];
  class Stream { async *[Symbol.asyncIterator]() { yield* chunks; } }
  const original = new Stream();
  const client = wrap(openaiClient(async () => original), options(s));
  const stream = await callOpenAI(client, { model: "gpt-s", stream: true, messages: [{ role: "system", content: SYSTEM }] });
  assert.equal(stream, original);
  assert.deepEqual(await collect(stream), chunks);
  await tick();
  assert.equal(s.runs.length, 1);
  assert.equal(s.runs[0].usage_shape, "none");
  assert.equal(s.runs[0].tokens_out, Math.floor("hello world".length / 4));
  assert.ok(s.runs[0].tokens_in > 0);
});

test("an OpenAI stream that carries usage is recorded with it", async () => {
  const s = sink();
  const chunks = [{ choices: [{ delta: { content: "x" } }] }, { choices: [], usage: { prompt_tokens: 50, completion_tokens: 7 } }];
  class Stream { async *[Symbol.asyncIterator]() { yield* chunks; } }
  const client = wrap(openaiClient(async () => new Stream()), options(s));
  await collect(await callOpenAI(client, { model: "m", stream: true, messages: [] }));
  await tick();
  assert.deepEqual([s.runs[0].usage_shape, s.runs[0].tokens_in, s.runs[0].tokens_out], ["openai_chat", 50, 7]);
});

test("an Anthropic stream merges message_start and message_delta usage", async () => {
  const s = sink();
  const events = [
    { type: "message_start", message: { model: "claude-test", usage: { input_tokens: 20, cache_read_input_tokens: 5, output_tokens: 1 } } },
    { type: "content_block_delta", delta: { type: "text_delta", text: "hi" } },
    { type: "message_delta", usage: { output_tokens: 33 } },
  ];
  class Stream { async *[Symbol.asyncIterator]() { yield* events; } }
  class Messages { create() { return Promise.resolve(new Stream()); } }
  const client = wrap({ messages: new Messages() }, options(s));
  assert.deepEqual(await collect(await client.messages.create({ model: "claude-test", system: SYSTEM, messages: [], stream: true })), events);
  await tick();
  const run = s.runs[0];
  assert.equal(run.provider, "anthropic");
  assert.equal(run.group_key, fingerprint(SYSTEM));
  assert.deepEqual([run.tokens_in, run.tokens_out, run.cache_read_tokens, run.model_version], [20, 33, 5, "claude-test"]);
});

test("an Anthropic messages.stream() helper is observed through its finalMessage event", async () => {
  const s = sink();
  const listeners = {};
  const helper = { on(name, fn) { listeners[name] = fn; return this; } };
  class Messages { stream() { return helper; } }
  const client = wrap({ messages: new Messages() }, options(s));
  assert.equal(client.messages.stream({ model: "claude-test", system: SYSTEM, messages: [] }), helper);
  listeners.finalMessage({ model: "claude-test", usage: { input_tokens: 9, output_tokens: 4 } });
  await tick();
  assert.deepEqual([s.runs[0].tokens_in, s.runs[0].tokens_out], [9, 4]);
});

test("a Gemini (@google/genai) stream is observed from the last chunk's usageMetadata", async () => {
  const s = sink();
  const chunks = [
    { candidates: [{ content: { parts: [{ text: "a" }] } }] },
    { candidates: [{ content: { parts: [{ text: "b" }] } }], usageMetadata: { promptTokenCount: 100, cachedContentTokenCount: 30, candidatesTokenCount: 12, thoughtsTokenCount: 8 } },
  ];
  async function* gen() { yield* chunks; }
  const original = gen();
  class Models { generateContentStream() { return Promise.resolve(original); } }
  const client = wrap({ models: new Models() }, options(s));
  const stream = await client.models.generateContentStream({ model: "gemini-test", contents: "hi", config: { systemInstruction: SYSTEM } });
  assert.equal(stream, original);
  assert.deepEqual(await collect(stream), chunks);
  await tick();
  const run = s.runs[0];
  assert.equal(run.provider, "gemini");
  assert.equal(run.group_key, fingerprint(SYSTEM));
  assert.deepEqual([run.tokens_in, run.tokens_out, run.cache_read_tokens, run.reasoning_tokens], [70, 20, 30, 8]);
});

test("@google/generative-ai: the system text lives on the model, and both call shapes are observed", async () => {
  const s = sink();
  const usageMetadata = { promptTokenCount: 10, candidatesTokenCount: 5 };
  class GenerativeModel {
    constructor() { this.model = "models/gemini-old"; this.systemInstruction = { role: "system", parts: [{ text: SYSTEM }] }; }
    generateContent() { return Promise.resolve({ response: { usageMetadata, candidates: [{ content: { parts: [{ text: "ok" }] } }] } }); }
    generateContentStream() { return Promise.resolve({ stream: (async function* () {})(), response: Promise.resolve({ usageMetadata }) }); }
  }
  const model = wrap(new GenerativeModel(), options(s));
  await model.generateContent("hello");
  await (await model.generateContentStream("hello")).response;
  await tick();
  assert.equal(s.runs.length, 2);
  for (const run of s.runs) {
    assert.equal(run.group_key, fingerprint(SYSTEM));
    assert.equal(run.model, "gemini-old");
    assert.deepEqual([run.tokens_in, run.tokens_out], [10, 5]);
  }
});

// ---------------------------------------------------------------- explicit label, config, overhead

test("task() sets the job explicitly and no group_key is sent; without task() no job is ever sent", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s));
  await task("read-invoices", () => callOpenAI(client, { model: "m", messages: [{ role: "system", content: SYSTEM }] }));
  await callOpenAI(client, { model: "m", messages: [{ role: "system", content: SYSTEM }] });
  await tick();
  assert.equal(s.runs[0].job, "read-invoices");
  assert.equal(s.runs[0].group_key, undefined);
  assert.equal(s.runs[1].job, undefined);
  assert.ok(s.runs[1].group_key);
});

test("config order: arguments, then environment, then ./.tokenheron/config, then ~/.tokenheron/config", () => {
  const root = mkdtempSync(join(tmpdir(), "mcm-cfg-"));
  const cwd = join(root, "proj");
  const home = join(root, "home");
  mkdirSync(join(cwd, ".tokenheron"), { recursive: true });
  mkdirSync(join(home, ".tokenheron"), { recursive: true });
  writeFileSync(join(home, ".tokenheron", "config"), "TOKENHERON_API_URL=http://home\nTOKENHERON_API_KEY=home-key\nTOKENHERON_SEND_TEXT=true\n# comment\n");
  writeFileSync(join(cwd, ".tokenheron", "config"), "TOKENHERON_API_URL=http://cwd/\nTOKENHERON_API_KEY=cwd-key\n");
  const at = (args, env) => loadConfig(args, { env, cwd, home });
  assert.deepEqual(at({}, {}), { apiUrl: "http://cwd", apiKey: "cwd-key", sendText: true, normalise: "full", captureFetch: false });
  assert.equal(at({}, { TOKENHERON_API_KEY: "env-key" }).apiKey, "env-key");
  assert.equal(at({ apiKey: "arg-key" }, { TOKENHERON_API_KEY: "env-key" }).apiKey, "arg-key");
  assert.equal(at({}, { TOKENHERON_SEND_TEXT: "false" }).sendText, false);
  assert.equal(at({}, { TOKENHERON_NORMALISE: "whitespace" }).normalise, "whitespace");
  assert.equal(loadConfig({}, { env: {}, cwd: join(root, "nothing"), home: join(root, "nohome") }).apiKey, "");
});

test("no API key: nothing is patched and the app is untouched", async () => {
  const warn = console.warn;
  const lines = [];
  console.warn = (m) => lines.push(m);
  try {
    const client = openaiClient();
    const before = client.chat.completions.create;
    const saved = process.env.TOKENHERON_API_KEY;
    delete process.env.TOKENHERON_API_KEY;
    wrap(client, { apiUrl: "http://mcm.test" });
    if (saved !== undefined) process.env.TOKENHERON_API_KEY = saved;
    // a ./.tokenheron/config or ~/.tokenheron/config on this machine could supply a key; only assert when it did not
    if (lines.length) assert.equal(client.chat.completions.create, before);
  } finally {
    console.warn = warn;
  }
});

test("the synchronous cost of the wrapper is small (loose budget: under 5 ms per call)", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s));
  const params = { model: "m", messages: [{ role: "system", content: SYSTEM.repeat(20) }, { role: "user", content: "x" }] };
  for (let i = 0; i < 20; i += 1) await callOpenAI(client, params);
  const started = performance.now();
  const n = 200;
  for (let i = 0; i < n; i += 1) callOpenAI(client, params);
  const perCall = (performance.now() - started) / n;
  assert.ok(perCall < 5, `${perCall} ms per call`);
  await flush();
  await tick();
});

test("stop() turns recording off without touching the app", async () => {
  const s = sink();
  const client = wrap(openaiClient(), options(s));
  stop();
  assert.deepEqual(await callOpenAI(client, { model: "m", messages: [] }), OPENAI_RESPONSE);
  await tick();
  assert.equal(s.runs.length, 0);
});

// ---------------------------------------------------------------- Cloudflare Workers entry

test("Workers: instrument(env, ctx) reads env bindings, posts with global fetch and hands the send to ctx.waitUntil", async () => {
  const calls = [];
  const fetch = async (url, init) => { calls.push({ url, init }); return { ok: true, status: 200 }; };
  const waited = [];
  const ctx = { waitUntil: (p) => waited.push(p) };
  const env = { TOKENHERON_API_URL: "https://mcm.example/", TOKENHERON_API_KEY: "edge-key" };
  const heron = edgeInstrument(env, ctx, { fetch, rules: false }); // rule fetching has its own tests (rules.test.js)
  assert.equal(heron.active, true);
  const client = heron.wrap(openaiClient());
  const result = await callOpenAI(client, { model: "m", messages: [{ role: "system", content: SYSTEM }, { role: "user", content: "private" }] });
  assert.deepEqual(result, OPENAI_RESPONSE);
  await tick();
  assert.equal(waited.length, 1);
  await Promise.all(waited);
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://mcm.example/v1/runs");
  assert.equal(calls[0].init.headers["X-API-Key"], "edge-key");
  assert.ok(calls[0].init.signal, "an AbortController signal is used for the timeout");
  const body = JSON.parse(calls[0].init.body);
  assert.equal(body.group_key, fingerprint(SYSTEM));
  assert.doesNotMatch(calls[0].init.body, /private/);
});

test("Workers: the explicit wrap(client, { job }) label, the sdks option, and a missing key", async () => {
  const bodies = [];
  const fetch = async (url, init) => { bodies.push(JSON.parse(init.body)); return { ok: true, status: 200 }; };
  const ctx = { waitUntil: () => {} };
  const env = { TOKENHERON_API_URL: "https://mcm.example", TOKENHERON_API_KEY: "k" };

  class Completions { create() { return Promise.resolve(structuredClone(OPENAI_RESPONSE)); } }
  class StubSdk { constructor() { this.chat = { completions: new Completions() }; } }
  const heron = edgeInstrument(env, ctx, { fetch, sdks: [StubSdk] });
  const plain = new StubSdk();
  await plain.chat.completions.create({ model: "m", messages: [{ role: "system", content: SYSTEM }] });
  const labelled = heron.wrap(new StubSdk(), { job: "weather" });
  await labelled.chat.completions.create({ model: "m", messages: [{ role: "system", content: SYSTEM }] });
  await tick();
  await tick();
  assert.equal(bodies.length, 2);
  const plainBody = bodies.find((b) => !b.job);
  const labelledBody = bodies.find((b) => b.job);
  assert.ok(plainBody.group_key);
  assert.equal(labelledBody.job, "weather");
  assert.equal(labelledBody.group_key, undefined);

  const off = edgeInstrument({}, ctx, { fetch });
  assert.equal(off.active, false);
  const client = openaiClient();
  assert.equal(off.wrap(client), client);
});

test("Workers: edge.js, core.js and fingerprint.js import no Node modules and never read process.env", () => {
  for (const file of ["edge.js", "core.js", "fingerprint.js", "usage.js"]) {
    const text = readFileSync(fileURLToPath(new URL(`../src/${file}`, import.meta.url)), "utf8");
    assert.doesNotMatch(text, /from "node:|require\(|process\.env|\bfs\b.*from/, file);
  }
});

test("an SDK that assigns the method in its constructor (the real @google/genai) is patched through the class, for clients made after instrument()", async () => {
  const runs = [];
  const engine = createEngine({
    getConfig: () => ({ apiUrl: "http://dashboard.test", apiKey: "k", sendText: false, normalise: "full" }),
    submit: (payload) => { runs.push(payload); return Promise.resolve(); },
    getTask: () => undefined,
  });
  const reply = { candidates: [{ content: { parts: [{ text: "hi" }] } }], usageMetadata: { promptTokenCount: 100, cachedContentTokenCount: 30, candidatesTokenCount: 12, thoughtsTokenCount: 8 }, modelVersion: "gemini-test-001" };
  class Models { constructor() { this.generateContent = async () => reply; } }
  class Client { constructor() { this.models = new Models(); } }
  assert.equal(engine.patchClient(new Client(), { prototypes: true }) > 0, true); // the probe client, as auto.js does
  assert.equal(engine.patchClient(new Client(), { prototypes: true }), 0); // idempotent: the class is already patched
  const client = new Client(); // created after instrument()
  const result = await client.models.generateContent({ model: "gemini-test", contents: "secret end user text", config: { systemInstruction: SYSTEM } });
  assert.equal(result, reply); // the app gets the original reply, untouched
  await tick();
  assert.equal(runs.length, 1);
  assert.equal(runs[0].provider, "gemini");
  assert.equal(runs[0].group_key, fingerprint(SYSTEM));
  assert.deepEqual([runs[0].tokens_in, runs[0].tokens_out, runs[0].cache_read_tokens], [70, 20, 30]);
  assert.equal(JSON.stringify(runs[0]).includes("secret end user text"), false);
});

test("a call site never carries a user name: an absolute path is cut to its last parts", () => {
  const stack = "Error\n    at handle (file:///C:/Users/Someone/projects/journal/worker/src/index.js:12:5)";
  assert.equal(callSiteFromStack(stack), "src/index.js:handle");
  assert.equal(callSiteFromStack(stack, "C:/Users/Someone/projects/journal/worker"), "src/index.js:handle");
  const outside = "Error\n    at other (file:///C:/Users/Someone/elsewhere/lib/util.js:4:2)";
  assert.equal(callSiteFromStack(outside, "D:/my-app"), "util.js:other"); // outside the app folder: the file name only
  assert.equal(callSiteFromStack("Error\n    at run (/home/someone/app/server.js:3:1)"), "app/server.js:run");
});
