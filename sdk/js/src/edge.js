/**
 * Recording for Cloudflare Workers and other edge runtimes (`tokenheron/edge`). Imports no Node
 * modules, never reads the process environment or the file system: settings come from the Worker's `env` bindings (TOKENHERON_API_URL, TOKENHERON_API_KEY,
 * TOKENHERON_SEND_TEXT, TOKENHERON_NORMALISE) and runs are sent with the global fetch inside `ctx.waitUntil`, so the response is never delayed.
 *
 *   import { instrument } from "tokenheron/edge";
 *   import OpenAI from "openai";
 *
 *   export default {
 *     async fetch(request, env, ctx) {
 *       const heron = instrument(env, ctx, { sdks: [OpenAI] });   // patches the OpenAI class once; later clients are covered
 *       const client = new OpenAI({ apiKey: env.OPENAI_API_KEY });
 *       ...
 *     },
 *   };
 *
 * The runtime cannot see which SDKs the bundle contains, so pass the classes you use in `sdks`, or wrap one client with
 * `heron.wrap(client)` (a bundler-proof fallback).
 *
 * Apps that call a provider with a plain `fetch` (no SDK) use raw-HTTP capture instead: `instrument(env, ctx, { fetch: true })` wraps
 * globalThis.fetch once, or `heron.wrapFetch(fetchImpl, { job })` wraps one function you inject. Only POSTs to the Gemini, OpenAI and
 * Anthropic endpoints are looked at, from a clone of the reply, inside ctx.waitUntil. `restoreFetch()` undoes the global patch. `heron.wrap(client, { job: "name" })` is the explicit label for that client
 * (the name must already exist in the dashboard). No API key in `env`: nothing is patched and nothing is sent.
 */
import { cleanTaskName, createEngine, createSender } from "./core.js";
import { createRulesClient } from "./rules.js";
import { createFetchObserver } from "./rawhttp.js";

const state = { ctx: null, sender: null, config: null, engine: null, observer: null, rules: null };

function configFromEnv(env, options) {
  const sendText = options.sendText ?? env?.TOKENHERON_SEND_TEXT;
  const mode = String(options.normalise ?? env?.TOKENHERON_NORMALISE ?? "full").trim().toLowerCase();
  return {
    apiUrl: String(options.apiUrl ?? env?.TOKENHERON_API_URL ?? "").replace(/\/+$/, ""),
    apiKey: String(options.apiKey ?? env?.TOKENHERON_API_KEY ?? ""),
    sendText: sendText === true || ["1", "true", "yes", "on"].includes(String(sendText).trim().toLowerCase()),
    normalise: mode === "whitespace" ? "whitespace" : "full",
  };
}

function ensureObserver() {
  state.engine ??= makeEngine(() => undefined);
  state.observer ??= createFetchObserver(state.engine, {
    getConfig: () => state.config,
    getTask: () => undefined,
    keepAlive: (promise) => state.ctx?.waitUntil?.(promise),
  });
  return state.observer;
}

/** Put the original globalThis.fetch back after `instrument(env, ctx, { fetch: true })`. Mainly for tests. */
export function restoreFetch() {
  try { state.observer?.restoreGlobal(); } catch { /* ignore */ }
}

function makeEngine(getTask) {
  return createEngine({
    get rules() { return state.rules; },
    getConfig: () => state.config,
    keepAlive: (promise) => state.ctx?.waitUntil?.(promise),
    submit: (payload) => {
      const promise = state.sender.send(payload);
      try { state.ctx?.waitUntil?.(promise); } catch { /* the request has ended: the send still runs best-effort */ }
      return promise;
    },
    getTask,
  });
}

/**
 * Call at the top of each request (it is cheap and idempotent). Returns { wrap, wrapFetch, active }.
 * options: { sdks: [SDK classes], apiUrl, apiKey, sendText, normalise, fetch (a function for sending, or true to capture raw fetch calls), timeoutMs, onError }.
 */
export function instrument(env, ctx, options = {}) {
  const none = { active: false, wrap: (client) => client, wrapFetch: (fn) => fn };
  try {
    const config = configFromEnv(env, options);
    if (!config.apiKey || !config.apiUrl) return none;
    state.ctx = ctx ?? null;
    state.config = config;
    state.sender = createSender({ apiUrl: config.apiUrl, apiKey: config.apiKey, fetch: typeof options.fetch === "function" ? options.fetch : undefined, timeoutMs: options.timeoutMs ?? 3000, retries: 0, backoffMs: 0, onError: options.onError });
    // Rule checks: kept in this isolate's memory, fetched in the background (waitUntil keeps it alive), never awaited by a call.
    state.rules = options.rules === false ? null : options.rules && typeof options.rules.judge === "function" ? options.rules
      : state.rules ?? createRulesClient({ apiUrl: config.apiUrl, apiKey: config.apiKey, fetch: typeof options.fetch === "function" ? options.fetch : undefined, keepAlive: (promise) => state.ctx?.waitUntil?.(promise) });
    state.engine ??= makeEngine(() => undefined);
    for (const Sdk of options.sdks ?? []) {
      try {
        if (typeof Sdk === "function") state.engine.patchClient(new Sdk({ apiKey: "mcm-probe-key" }), { prototypes: true });
        else if (Sdk && typeof Sdk === "object") state.engine.patchClient(Sdk);
      } catch { /* an SDK we cannot probe: use wrap(client) for it */ }
    }
    const observer = ensureObserver();
    if (options.fetch === true || ["1", "true", "yes", "on"].includes(String(env?.TOKENHERON_CAPTURE_FETCH ?? "").trim().toLowerCase())) observer.patchGlobal();
    return {
      active: true,
      wrapFetch: (fetchFn, wrapOptions = {}) => observer.wrapFetch(fetchFn, wrapOptions),
      wrap(client, wrapOptions = {}) {
        try {
          const job = cleanTaskName(wrapOptions.job);
          (job ? makeEngine(() => job) : state.engine).patchClient(client, { force: Boolean(job) });
        } catch { /* never into the app */ }
        return client;
      },
    };
  } catch {
    return none;
  }
}

const WORKER_HANDLERS = ["fetch", "scheduled", "queue", "email", "tail", "trace"];

/**
 * Wraps a whole module Worker (the object you `export default`) so TokenHeron records its AI calls, without touching its code.
 * Every handler (fetch, scheduled, queue, email, ...) is called exactly as before, with the same arguments and the same result,
 * right after `instrument(env, ctx)`. A plain object comes back, so the Workers runtime sees an ordinary module Worker.
 * `npx tokenheron init` generates the three-line file that calls this: you do not write it.
 */
export function wrapWorker(worker, options = { fetch: true }) {
  if (worker === null || typeof worker !== "object") return worker;
  const wrapped = Object.assign({}, worker); // any other properties of the exported object are kept
  for (const name of WORKER_HANDLERS) {
    const original = worker[name];
    if (typeof original !== "function") continue;
    wrapped[name] = function (first, env, ctx, ...rest) {
      try { instrument(env, ctx, options); } catch { /* recording must never stop the Worker */ }
      return original.call(worker, first, env, ctx, ...rest);
    };
  }
  return wrapped;
}
