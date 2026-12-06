import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { flush, instrument, restoreFetch, stop, task, wrap, wrapFetch } from "../src/auto.js";
import { instrument as edgeInstrument, restoreFetch as edgeRestore } from "../src/edge.js";
import { fingerprint } from "../src/fingerprint.js";

// A developer's own TOKENHERON_ settings must never reach these tests.
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const cases = JSON.parse(readFileSync(fileURLToPath(new URL("../../fixtures/fingerprint_cases.json", import.meta.url)), "utf8"));
const fixture = (name) => cases.cases.find((c) => c.name === name);

const sink = () => {
  const runs = [];
  return { runs, send: (p) => { runs.push(p); return Promise.resolve(true); } };
};
const opts = (s, extra = {}) => ({ apiKey: "k", apiUrl: "http://mcm.test", sender: s, ...extra });
const GEMINI = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent";
const INSTRUCTION = fixture("plain text").input;
const geminiBody = (extra = {}) => JSON.stringify({
  systemInstruction: { parts: [{ text: INSTRUCTION }] },
  contents: [{ role: "user", parts: [{ text: "my private diary jane@example.com" }] }],
  generationConfig: { temperature: 0.2 }, ...extra,
});
const GEMINI_REPLY = {
  candidates: [{ content: { parts: [{ text: "hello there" }] } }], modelVersion: "gemini-3.5-flash-lite-001",
  usageMetadata: { promptTokenCount: 1000, candidatesTokenCount: 50, thoughtsTokenCount: 30, cachedContentTokenCount: 400 },
};
const post = (body) => ({ method: "POST", headers: { "x-goog-api-key": "secret", "content-type": "application/json" }, body });
const fakeFetch = (reply = GEMINI_REPLY, init = {}) => {
  const calls = [];
  const f = async (input, init2) => { calls.push([input, init2]); return Response.json(reply, init); };
  f.calls = calls;
  return f;
};
const settle = async () => { await new Promise((r) => setTimeout(r, 20)); await flush(); await new Promise((r) => setTimeout(r, 30)); await flush(); };
// Wait until the sink has the expected number of runs (up to 3 s) instead of guessing a fixed pause: a busy machine made the fixed pause too short.
const waitForRuns = async (s, n) => { const end = Date.now() + 3000; while (s.runs.length < n && Date.now() < end) await new Promise((r) => setTimeout(r, 10)); await settle(); };

test("Gemini generateContent end to end: payload, shared group key, thoughts counted, caller still reads the body", async () => {
  const s = sink();
  const f = fakeFetch();
  const wrapped = wrapFetch(f, opts(s));
  const res = await wrapped(GEMINI, post(geminiBody()));
  assert.deepEqual(await res.json(), GEMINI_REPLY); // the caller reads the original body after recording
  await settle();
  assert.equal(f.calls.length, 1);
  assert.equal(f.calls[0][0], GEMINI);
  assert.equal(s.runs.length, 1);
  const r = s.runs[0];
  assert.equal(r.group_key, fixture("plain text").sha256);
  assert.equal(r.group_key, fingerprint(INSTRUCTION));
  assert.equal(r.provider, "gemini");
  assert.equal(r.model, "gemini-3.5-flash-lite");
  assert.equal(r.model_version, "gemini-3.5-flash-lite-001");
  assert.equal(r.usage_shape, "gemini");
  assert.equal(r.tokens_in, 600);
  assert.equal(r.cache_read_tokens, 400);
  assert.equal(r.tokens_out, 80);
  assert.equal(r.reasoning_tokens, 30);
  assert.equal(r.prompt, "[instruction fingerprint only]");
  assert.equal(r.output, "[withheld]");
  assert.match(r.call_site, /rawhttp\.test\.js:/);
  assert.ok(!JSON.stringify(r).includes("diary"));
});

test("the original Response object is returned and an unread body is not consumed by recording", async () => {
  const s = sink();
  const original = Response.json(GEMINI_REPLY);
  const wrapped = wrapFetch(async () => original, opts(s));
  const res = await wrapped(GEMINI, post(geminiBody()));
  assert.equal(res, original);
  await settle();
  assert.equal(original.bodyUsed, false);
  assert.equal(s.runs.length, 1);
});

test("URL object, string and Request inputs all work", async () => {
  const s = sink();
  const wrapped = wrapFetch(fakeFetch(), opts(s));
  await wrapped(new URL(GEMINI), post(geminiBody()));
  await wrapped(GEMINI, post(geminiBody()));
  await wrapped(new Request(GEMINI, post(geminiBody())));
  await settle();
  assert.equal(s.runs.length, 3);
  for (const r of s.runs) assert.equal(r.group_key, fixture("plain text").sha256);
});

test("other hosts, other paths and GET calls pass straight through and record nothing", async () => {
  const s = sink();
  const f = fakeFetch();
  const wrapped = wrapFetch(f, opts(s));
  await wrapped("https://example.com/v1/chat/completions", post("{}"));
  await wrapped("https://generativelanguage.googleapis.com/v1beta/models", { method: "GET" });
  await wrapped("https://api.openai.com/v1/embeddings", post("{}"));
  await wrapped(GEMINI, { method: "GET" });
  await settle();
  assert.equal(f.calls.length, 4);
  assert.equal(s.runs.length, 0);
});

test("non-2xx replies record nothing", async () => {
  const s = sink();
  const wrapped = wrapFetch(fakeFetch({ error: { message: "quota" } }, { status: 429 }), opts(s));
  const res = await wrapped(GEMINI, post(geminiBody()));
  assert.equal(res.status, 429);
  assert.equal((await res.json()).error.message, "quota");
  await settle();
  assert.equal(s.runs.length, 0);
});

test("a rejecting fetch rejects as before and records nothing", async () => {
  const s = sink();
  const wrapped = wrapFetch(async () => { throw new TypeError("network down"); }, opts(s));
  await assert.rejects(wrapped(GEMINI, post(geminiBody())), /network down/);
  await settle();
  assert.equal(s.runs.length, 0);
});

test("a broken sender or an unreadable body never affects the app", async () => {
  const bad = { send: () => { throw new Error("sender exploded"); } };
  const wrapped = wrapFetch(fakeFetch(), opts(bad));
  const res = await wrapped(GEMINI, post(geminiBody()));
  assert.deepEqual(await res.json(), GEMINI_REPLY);
  const html = wrapFetch(async () => new Response("<html>oops</html>", { status: 200 }), opts(sink()));
  assert.equal(await (await html(GEMINI, post("not json"))).text(), "<html>oops</html>");
  await settle();
});

test("a body that is a stream is skipped for grouping, but the call is still recorded by call site", async () => {
  const s = sink();
  const wrapped = wrapFetch(fakeFetch(), opts(s));
  const stream = new Blob([geminiBody()]).stream();
  await wrapped(GEMINI, { method: "POST", body: stream, duplex: "half" });
  await settle();
  assert.equal(s.runs.length, 1);
  assert.match(s.runs[0].group_key, /^[0-9a-f]{64}$/);
  assert.notEqual(s.runs[0].group_key, fixture("plain text").sha256);
});

test("Gemini streamGenerateContent with alt=sse: usage from the last chunk, the caller gets every byte", async () => {
  const s = sink();
  const sse = [
    { candidates: [{ content: { parts: [{ text: "he" }] } }], usageMetadata: { promptTokenCount: 10, candidatesTokenCount: 1 } },
    { candidates: [{ content: { parts: [{ text: "llo" }] } }], modelVersion: "g-1", usageMetadata: { promptTokenCount: 1000, candidatesTokenCount: 20, thoughtsTokenCount: 5 } },
  ].map((c) => `data: ${JSON.stringify(c)}\r\n\r\n`).join("");
  const wrapped = wrapFetch(async () => new Response(sse, { headers: { "content-type": "text/event-stream" } }), opts(s));
  const res = await wrapped(`${GEMINI.replace("generateContent", "streamGenerateContent")}?alt=sse`, post(geminiBody()));
  assert.equal(await res.text(), sse);
  await settle();
  assert.equal(s.runs.length, 1);
  assert.equal(s.runs[0].tokens_in, 1000);
  assert.equal(s.runs[0].tokens_out, 25);
  assert.equal(s.runs[0].model_version, "g-1");
  assert.equal(s.runs[0].group_key, fixture("plain text").sha256);
});

test("Gemini stream as a JSON array (no alt=sse) is read too", async () => {
  const s = sink();
  const arr = [{ usageMetadata: { promptTokenCount: 5, candidatesTokenCount: 1 } }, { usageMetadata: { promptTokenCount: 7, candidatesTokenCount: 9 } }];
  const wrapped = wrapFetch(fakeFetch(arr), opts(s));
  await wrapped(GEMINI.replace("generateContent", "streamGenerateContent"), post(geminiBody()));
  await settle();
  assert.equal(s.runs[0].tokens_in, 7);
  assert.equal(s.runs[0].tokens_out, 9);
});

test("OpenAI chat: model from the body, system message grouped; a stream without usage gives an estimate", async () => {
  const s = sink();
  const reply = { model: "gpt-x-2026", usage: { prompt_tokens: 100, completion_tokens: 10 }, choices: [{ message: { content: "ok" } }] };
  const f = wrapFetch(fakeFetch(reply), opts(s));
  const body = { model: "gpt-x", messages: [{ role: "system", content: INSTRUCTION }, { role: "user", content: "hi" }] };
  await f("https://api.openai.com/v1/chat/completions", post(JSON.stringify(body)));
  await settle();
  assert.equal(s.runs[0].provider, "openai");
  assert.equal(s.runs[0].model, "gpt-x");
  assert.equal(s.runs[0].model_version, "gpt-x-2026");
  assert.equal(s.runs[0].usage_shape, "openai_chat");
  assert.equal(s.runs[0].group_key, fixture("plain text").sha256);

  const s2 = sink();
  const sse = `data: ${JSON.stringify({ choices: [{ delta: { content: "abcdefgh" } }] })}\n\ndata: [DONE]\n\n`;
  const g = wrapFetch(async () => new Response(sse, { headers: { "content-type": "text/event-stream" } }), opts(s2));
  await g("https://api.openai.com/v1/chat/completions", post(JSON.stringify({ ...body, stream: true })));
  await settle();
  assert.equal(s2.runs[0].usage_shape, "none");
  assert.equal(s2.runs[0].tokens_out, 2);
});

test("OpenAI responses: the instructions field is the fixed text", async () => {
  const s = sink();
  const reply = { model: "r-1", usage: { input_tokens: 50, input_tokens_details: { cached_tokens: 10 }, output_tokens: 5 } };
  const f = wrapFetch(fakeFetch(reply), opts(s));
  await f("https://api.openai.com/v1/responses", post(JSON.stringify({ model: "r", instructions: INSTRUCTION, input: "hello" })));
  await settle();
  assert.equal(s.runs[0].usage_shape, "openai_responses");
  assert.equal(s.runs[0].group_key, fixture("plain text").sha256);
});

test("Anthropic: system as text blocks, and a stream with message_start and message_delta", async () => {
  const s = sink();
  const system = [{ type: "text", text: INSTRUCTION }];
  const events = [
    { type: "message_start", message: { model: "claude-x-1", usage: { input_tokens: 200, cache_read_input_tokens: 50 } } },
    { type: "content_block_delta", delta: { text: "hi" } },
    { type: "message_delta", usage: { output_tokens: 42 } },
  ].map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  const f = wrapFetch(async () => new Response(events, { headers: { "content-type": "text/event-stream" } }), opts(s));
  await f("https://api.anthropic.com/v1/messages", post(JSON.stringify({ model: "claude-x", system, stream: true, messages: [] })));
  await settle();
  const r = s.runs[0];
  assert.equal(r.provider, "anthropic");
  assert.equal(r.tokens_in, 200);
  assert.equal(r.cache_read_tokens, 50);
  assert.equal(r.tokens_out, 42);
  assert.equal(r.group_key, fixture("plain text").sha256);
});

test("TOKENHERON_SEND_TEXT opt-in sends redacted text; the default sends placeholders only", async () => {
  const s = sink();
  const wrapped = wrapFetch(fakeFetch(), opts(s, { sendText: true }));
  await wrapped(GEMINI, post(geminiBody()));
  await settle();
  assert.ok(s.runs[0].prompt.includes("[email]"));
  assert.ok(!s.runs[0].prompt.includes("jane@example.com"));
  assert.equal(s.runs[0].output, "hello there");
  wrapFetch(fakeFetch(), opts(sink(), { sendText: false })); // reset for later tests in this process
});

test("task('name') labels raw calls on Node", async () => {
  const s = sink();
  const wrapped = wrapFetch(fakeFetch(), opts(s));
  await task("diary-summary", () => wrapped(GEMINI, post(geminiBody())));
  await settle();
  assert.equal(s.runs[0].job, "diary-summary");
  assert.equal(s.runs[0].group_key, undefined);
});

test("instrument({ fetch: true }) patches globalThis.fetch once, never twice, and restoreFetch undoes it", async () => {
  const s = sink();
  const real = globalThis.fetch;
  const f = fakeFetch();
  globalThis.fetch = f;
  try {
    await instrument(opts(s, { fetch: true }));
    const patched = globalThis.fetch;
    assert.notEqual(patched, f);
    await instrument(opts(s, { fetch: true }));
    assert.equal(globalThis.fetch, patched); // idempotent
    assert.equal(wrapFetch(patched, opts(s)), patched); // wrapping a wrapper returns it
    await (async (fetchImpl = fetch) => fetchImpl(GEMINI, post(geminiBody())))(); // a default parameter resolved at call time
    await settle();
    assert.equal(s.runs.length, 1);
    restoreFetch();
    assert.equal(globalThis.fetch, f);
  } finally {
    restoreFetch();
    globalThis.fetch = real;
  }
});

test("double-record guard: a call made inside an SDK wrapper is recorded once", async () => {
  const s = sink();
  const real = globalThis.fetch;
  globalThis.fetch = fakeFetch({ model: "gpt-x", usage: { prompt_tokens: 5, completion_tokens: 1 }, choices: [{ message: { content: "ok" } }] });
  try {
    await instrument(opts(s, { fetch: true }));
    class Completions {
      async create(params) {
        await new Promise((r) => setTimeout(r, 5)); // the SDK reaches fetch after some async work
        const res = await fetch("https://api.openai.com/v1/chat/completions", post(JSON.stringify(params)));
        return res.json();
      }
    }
    const client = { chat: { completions: new Completions() } };
    wrap(client);
    await client.chat.completions.create({ model: "gpt-x", messages: [{ role: "system", content: INSTRUCTION }] });
    await waitForRuns(s, 1);
    assert.equal(s.runs.length, 1);
    await fetch("https://api.openai.com/v1/chat/completions", post(JSON.stringify({ model: "gpt-x" }))); // outside any SDK wrapper
    await waitForRuns(s, 2);
    assert.equal(s.runs.length, 2);
  } finally {
    restoreFetch();
    globalThis.fetch = real;
  }
});

test("Workers: instrument(env, ctx, { fetch: true }) and wrapFetch(fetch, { job }) hand the background read to ctx.waitUntil", async () => {
  const real = globalThis.fetch;
  const posted = [];
  const f = async (input, init) => {
    if (String(input).endsWith("/v1/runs")) { posted.push(JSON.parse(init.body)); return new Response("{}", { status: 201 }); }
    return Response.json(GEMINI_REPLY);
  };
  globalThis.fetch = f;
  const waited = [];
  const ctx = { waitUntil: (p) => waited.push(p) };
  const env = { TOKENHERON_API_URL: "https://mcm.example", TOKENHERON_API_KEY: "edge-key" };
  try {
    stop(); // keep the Node recorder from also recording
    const heron = edgeInstrument(env, ctx, { fetch: true });
    assert.equal(heron.active, true);
    assert.notEqual(globalThis.fetch, f);
    const again = globalThis.fetch;
    edgeInstrument(env, ctx, { fetch: true });
    assert.equal(globalThis.fetch, again);
    const reply = await (await globalThis.fetch(GEMINI, post(geminiBody()))).json();
    assert.deepEqual(reply, GEMINI_REPLY);
    assert.ok(waited.length >= 1); // the background read is handed to waitUntil
    await new Promise((r) => setTimeout(r, 20));
    await Promise.all(waited);
    assert.equal(posted.length, 1);
    assert.equal(posted[0].group_key, fixture("plain text").sha256);
    assert.equal(posted[0].tokens_out, 80);

    const labelled = heron.wrapFetch(f, { job: "weather plan" });
    await labelled(GEMINI, post(geminiBody()));
    await new Promise((r) => setTimeout(r, 20));
    await Promise.all(waited);
    assert.equal(posted.at(-1).job, "weather plan");
  } finally {
    edgeRestore();
    globalThis.fetch = real;
  }
  assert.equal(edgeInstrument({}, ctx, {}).wrapFetch(f), f); // no key: handed back untouched
});

test("rawhttp.js imports no Node modules", () => {
  const src = readFileSync(fileURLToPath(new URL("../src/rawhttp.js", import.meta.url)), "utf8");
  assert.ok(!/from "node:|process\.env|require\(/.test(src));
});
