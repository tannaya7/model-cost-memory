/**
 * Zero-code recording for Node 18+ apps: one line at startup, or no code at all with `node --import tokenheron/register app.js`
 *
 *   import { instrument } from "tokenheron/auto";
 *   await instrument();   // patches openai, @anthropic-ai/sdk, @google/genai and @google/generative-ai when they are installed
 *
 * The wrapper only observes: the app gets the original result, stream or error back, and nothing here throws into the app. Sent per
 * call: usage and model, group_key (fingerprint of the fixed instruction text), call_site. End-user text only with TOKENHERON_SEND_TEXT=true,
 * redacted. Optional `task("name", fn)` sets the job explicitly. No API key: nothing is patched, one log line.
 * Bundlers that inline the SDKs cannot be patched from outside: call `wrap(client)` on the client instead.
 */
import { AsyncLocalStorage } from "node:async_hooks";
import { createRequire } from "node:module";
import { cleanTaskName, createEngine, createSender, setSdkScope } from "./core.js";
import { createFetchObserver } from "./rawhttp.js";
import { loadConfig } from "./config.js";
import { createRulesClient } from "./rules.js";

const taskStore = new AsyncLocalStorage();
const state = { engine: null, sender: null, config: null, active: false, warned: false, observer: null, rules: null };

// Exact "an SDK wrapper is running" marker for the raw-fetch observer: it follows the call through awaits and retries.
const sdkStore = new AsyncLocalStorage();
setSdkScope({ run: (fn) => sdkStore.run(true, fn), active: () => sdkStore.getStore() === true });

/** Run `fn` with calls inside it sent under this explicit job name (the name must already exist in the dashboard). Without `fn`,
 *  returns a function decorator. */
export function task(name, fn) {
  const label = cleanTaskName(name);
  if (typeof fn !== "function") return (f) => (...args) => taskStore.run(label, () => f(...args));
  return taskStore.run(label, fn);
}

const PROBE_KEY = "mcm-probe-key";

async function loadSdk(name) {
  const found = [];
  try { found.push(await import(name)); } catch { /* not installed, or not resolvable from here */ }
  try { found.push(createRequire(import.meta.url)(name)); } catch { /* no CommonJS build */ }
  return found;
}

/** Builds a throwaway client from each installed SDK (no network) only to reach the classes behind it, and patches those. */
async function patchInstalledSdks(engine) {
  let n = 0;
  const probe = (make) => {
    try {
      n += engine.patchClient(make(), { prototypes: true });
    } catch { /* this SDK shape is not recognised: leave it alone */ }
  };
  for (const mod of await loadSdk("openai")) {
    const C = mod.default ?? mod.OpenAI;
    if (typeof C === "function") probe(() => new C({ apiKey: PROBE_KEY }));
  }
  for (const mod of await loadSdk("@anthropic-ai/sdk")) {
    const C = mod.default ?? mod.Anthropic;
    if (typeof C === "function") probe(() => new C({ apiKey: PROBE_KEY }));
  }
  for (const mod of await loadSdk("@google/genai")) {
    const C = mod.GoogleGenAI ?? mod.default?.GoogleGenAI;
    if (typeof C === "function") probe(() => new C({ apiKey: PROBE_KEY }));
  }
  for (const mod of await loadSdk("@google/generative-ai")) {
    const C = mod.GoogleGenerativeAI ?? mod.default?.GoogleGenerativeAI;
    if (typeof C === "function") probe(() => new C(PROBE_KEY).getGenerativeModel({ model: "mcm-probe" }));
  }
  return n;
}

function ensureEngine(options) {
  const config = loadConfig(options);
  state.config = config;
  if (!config.apiKey && !options.sender) {
    if (!state.warned) console.warn("TokenHeron has no project key, so your AI calls are not being counted.\nNext: npx tokenheron login");
    state.warned = true;
    return null;
  }
  state.sender = options.sender ?? createSender({ apiUrl: config.apiUrl, apiKey: config.apiKey, fetch: typeof options.fetch === "function" ? options.fetch : undefined });
  // Rule checks: the rules are fetched lazily in the background and judged here, on the answer already in memory (see rules.js).
  // options.rules: a rules client (tests) or false (off). Without it, a real project key turns it on.
  state.rules = options.rules === false ? null : options.rules && typeof options.rules.judge === "function" ? options.rules
    : options.sender ? null : state.rules ?? createRulesClient({ apiUrl: config.apiUrl, apiKey: config.apiKey, fetch: typeof options.fetch === "function" ? options.fetch : undefined });
  state.engine ??= createEngine({
    get rules() { return state.rules; },
    getConfig: () => (state.active ? state.config : null),
    submit: (payload) => (typeof state.sender.send === "function" ? state.sender.send(payload) : state.sender(payload)),
    getTask: () => taskStore.getStore(),
    cwd: process.cwd(),
  });
  state.observer ??= createFetchObserver(state.engine, { getConfig: () => (state.active ? state.config : null), getTask: () => taskStore.getStore(), cwd: process.cwd() });
  state.active = true;
  return state.engine;
}

/**
 * Start recording every AI call of this app. Safe to call twice. Resolves to the number of SDK methods patched (0 without an API key).
 * options: { apiUrl, apiKey, sendText, normalise, fetch, sender } (arguments beat environment and config files).
 * Raw HTTP: `fetch: true` (or TOKENHERON_CAPTURE_FETCH=true) also wraps globalThis.fetch, so apps that call Gemini, OpenAI or Anthropic with a
 * plain fetch and no SDK are recorded too (see rawhttp.js). A function in `fetch` is still the function used to send runs.
 */
export async function instrument(options = {}) {
  try {
    const engine = ensureEngine(options);
    if (!engine) return 0;
    if (options.fetch === true || state.config.captureFetch) state.observer.patchGlobal();
    return await patchInstalledSdks(engine);
  } catch {
    return 0;
  }
}

/** Explicit fallback for bundled apps: patches this one client instance and returns it. */
export function wrap(client, options = {}) {
  try {
    const engine = ensureEngine(options);
    if (engine) engine.patchClient(client);
  } catch { /* never into the app */ }
  return client;
}

/** Wrap one fetch function (an app that injects its own) for raw-HTTP capture. Returns it unchanged when no API key is set. */
export function wrapFetch(fetchFn, options = {}) {
  try {
    const engine = ensureEngine(options);
    return engine ? state.observer.wrapFetch(fetchFn, options) : fetchFn;
  } catch {
    return fetchFn;
  }
}

/** Put the original globalThis.fetch back after `instrument({ fetch: true })`. Mainly for tests. */
export function restoreFetch() {
  try { state.observer?.restoreGlobal(); } catch { /* ignore */ }
}

/** Stop recording (patched methods pass straight through). Mainly for tests. */
export function stop() {
  state.active = false;
}

/** Wait for runs that are still being sent (call before a short-lived script ends). */
export async function flush() {
  try { await Promise.all([...(state.observer?.pending ?? [])]); } catch { /* ignore */ }
  try { await state.sender?.flush?.(); } catch { /* ignore */ }
}
