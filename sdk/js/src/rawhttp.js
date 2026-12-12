/**
 * Raw-HTTP capture for apps that call a provider with plain `fetch` and no SDK (a Cloudflare Worker, a script). Imports no Node
 * modules. "Observe, never intercept": the wrapper calls the original fetch first with the arguments it was given, returns the
 * ORIGINAL promise (so the app gets the original Response, or its original error), and only afterwards reads a `response.clone()`
 * in the background. The app's own read of the body is never affected, no latency is added, and nothing here throws into the app.
 *
 * Only POSTs to known provider endpoints are looked at; every other call passes straight through untouched:
 *   generativelanguage.googleapis.com  /models/<model>:generateContent and :streamGenerateContent
 *   api.openai.com                     /v1/chat/completions and /v1/responses
 *   api.anthropic.com                  /v1/messages
 * Sent per call: the same payload as the SDK path (usage, model from the URL or body, model_version from the reply, group_key from
 * the fixed instruction text, call_site). Failed replies (non-2xx) record nothing, like the SDK path. End-user text only with sendText.
 */
import { cleanTaskName, sdkScope } from "./core.js";
import { callSiteFromStack, fingerprint, systemText } from "./fingerprint.js";

const MARK = Symbol.for("mcm.fetch");
const ORIGINAL = Symbol.for("mcm.fetch.original");
const MAX_BODY = 4_000_000; // a whole non-streamed reply is read up to this many characters, then given up on
const MAX_LINE = 1_000_000; // an event-stream line longer than this is dropped
const noop = () => {};

/** Which provider call is this URL? Returns { provider, flavour, model?, stream? } or null. */
export function matchEndpoint(url) {
  const path = url.pathname.replace(/\/+$/, "");
  const host = url.hostname.toLowerCase();
  if (host === "generativelanguage.googleapis.com") {
    const m = /\/models\/([^/:]+):(generateContent|streamGenerateContent)$/.exec(path);
    if (!m) return null;
    let model = m[1];
    try { model = decodeURIComponent(model); } catch { /* keep as is */ }
    return { provider: "gemini", flavour: "gemini", model, stream: m[2] === "streamGenerateContent" };
  }
  if (host === "api.openai.com") {
    if (path === "/v1/chat/completions") return { provider: "openai", flavour: "openai_chat" };
    if (path === "/v1/responses") return { provider: "openai", flavour: "openai_responses" };
    return null;
  }
  if (host === "api.anthropic.com" && path === "/v1/messages") return { provider: "anthropic", flavour: "anthropic" };
  return null;
}

function urlOf(input) {
  if (typeof input === "string") return new URL(input);
  if (typeof URL !== "undefined" && input instanceof URL) return input;
  return new URL(input?.url ?? input?.href ?? String(input));
}

/** The request body as a string, or undefined for a stream, FormData, Blob and the like. */
function stringBody(body) {
  if (typeof body === "string") return body;
  if (body instanceof ArrayBuffer) return new TextDecoder().decode(body);
  if (ArrayBuffer.isView(body)) return new TextDecoder().decode(body);
  return undefined;
}

/**
 * deps: { getConfig(): {sendText, normalise} | null, getTask(): string|undefined, keepAlive?(promise), cwd? }
 * `engine` is the object from createEngine (it builds and submits the payload, so raw calls and SDK calls look the same).
 * Returns { wrapFetch(fetchFn, { job }), patchGlobal(options), restoreGlobal(), pending }.
 */
export function createFetchObserver(engine, deps) {
  const pending = new Set();

  function mcmFetchBegin(input, init, job) {
    const cfg = deps.getConfig();
    if (!cfg || sdkScope.active()) return null;
    const url = urlOf(input);
    const hit = matchEndpoint(url);
    if (!hit) return null;
    const method = String(init?.method ?? input?.method ?? "GET").toUpperCase();
    if (method !== "POST") return null;
    let bodyText;
    let bodyClone;
    if (init && init.body !== undefined && init.body !== null) bodyText = stringBody(init.body);
    else if (typeof input === "object" && typeof input.clone === "function" && !input.bodyUsed) bodyClone = input.clone(); // before fetch reads it
    return {
      started: Date.now(), hit, cfg, bodyText, bodyClone,
      site: callSiteFromStack(new Error().stack, deps.cwd),
      task: cleanTaskName(job) ?? (deps.getTask ? deps.getTask() : undefined),
    };
  }

  async function record(c, response) {
    if (!response.ok) return; // a failed call records nothing, like the SDK path
    const copy = response.clone(); // synchronously, before the app can touch the body
    let text = c.bodyText;
    if (text === undefined && c.bodyClone) text = await c.bodyClone.text();
    let params = {};
    try {
      const parsed = typeof text === "string" ? JSON.parse(text) : undefined;
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) params = parsed;
    } catch { /* not JSON: group by call site */ }
    const { hit, cfg } = c;
    const instruction = hit.flavour === "gemini"
      ? systemText("gemini", { config: { systemInstruction: params.systemInstruction ?? params.system_instruction } })
      : systemText(hit.flavour, params);
    const stream = hit.stream === true || params.stream === true;
    const ctx = {
      started: c.started, flavour: hit.flavour, kind: "call", params, provider: hit.provider, site: c.site, task: c.task, stream, cfg,
      model: hit.model ?? (typeof params.model === "string" ? params.model : undefined),
      group: fingerprint(instruction, cfg.normalise),
    };
    const sse = /event-stream/i.test(copy.headers?.get?.("content-type") ?? "");
    if (sse) ctx.stream = true;
    const reader = copy.body?.getReader?.();
    if (!reader) return;
    const decoder = new TextDecoder();
    const acc = engine.accumulator(ctx);
    let whole = "";
    let line = "";
    let tooBig = false;
    const feedLine = (raw) => {
      const l = raw.replace(/\r$/, "");
      if (!l.startsWith("data:")) return;
      const data = l.slice(5).trim();
      if (!data || data === "[DONE]") return;
      try { acc.feed(JSON.parse(data)); } catch { /* a chunk we cannot read */ }
    };
    for (;;) {
      const { done, value } = await reader.read();
      const piece = done ? decoder.decode() : decoder.decode(value, { stream: true });
      if (sse) {
        line += piece;
        let i = line.indexOf("\n");
        while (i >= 0) { feedLine(line.slice(0, i)); line = line.slice(i + 1); i = line.indexOf("\n"); }
        if (line.length > MAX_LINE) line = "";
      } else if (!tooBig) {
        whole += piece;
        if (whole.length > MAX_BODY) { tooBig = true; whole = ""; reader.cancel().catch(noop); }
      }
      if (done) break;
      if (tooBig) break;
    }
    if (sse) {
      if (line) feedLine(line);
      await acc.done();
      return;
    }
    if (tooBig) return;
    let parsed;
    try { parsed = JSON.parse(whole); } catch { return; } // not JSON (an error page): nothing to record
    if (Array.isArray(parsed)) { // Gemini :streamGenerateContent without alt=sse is one JSON array of chunks
      ctx.stream = true;
      for (const chunk of parsed) acc.feed(chunk);
      await acc.done();
    } else {
      await engine.finish(ctx, parsed);
    }
  }

  function observe(c, response) {
    const run = record(c, response).catch(noop);
    pending.add(run);
    run.finally(() => pending.delete(run));
    try { deps.keepAlive?.(run); } catch { /* the request has ended: best-effort */ }
  }

  function wrapFetch(fetchFn, { job } = {}) {
    if (typeof fetchFn !== "function") return fetchFn;
    if (fetchFn[MARK]) return fetchFn;
    const wrapped = function mcmFetchWrapped(...args) {
      let c = null;
      try { c = mcmFetchBegin(args[0], args[1], job); } catch { c = null; }
      const promise = Reflect.apply(fetchFn, this, args); // the original, first, with the arguments as given
      if (c && promise && typeof promise.then === "function") {
        promise.then((response) => { try { observe(c, response); } catch { /* never into the app */ } }, noop);
      }
      return promise; // the original promise: same Response object, same errors
    };
    Object.defineProperty(wrapped, MARK, { value: true });
    Object.defineProperty(wrapped, ORIGINAL, { value: fetchFn });
    return wrapped;
  }

  /** Replace globalThis.fetch once (idempotent). Returns true when this call installed the wrapper. */
  function patchGlobal() {
    try {
      const current = globalThis.fetch;
      if (typeof current !== "function" || current[MARK]) return false;
      globalThis.fetch = wrapFetch(current);
      return true;
    } catch {
      return false;
    }
  }

  /** Put the original fetch back (mainly for tests). */
  function restoreGlobal() {
    try {
      const current = globalThis.fetch;
      if (current && current[MARK] && current[ORIGINAL]) globalThis.fetch = current[ORIGINAL];
    } catch { /* ignore */ }
  }

  return { wrapFetch, patchGlobal, restoreGlobal, pending };
}
