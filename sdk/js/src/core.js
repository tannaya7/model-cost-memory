/**
 * The shared engine of the zero-code recorder (auto.js for Node, edge.js for Cloudflare Workers). It imports no Node modules, so it
 * runs on Workers. It wraps provider SDK methods so the app gets the original result, stream or error back untouched, and it never
 * throws into the app. What is sent per call: usage and model, `group_key` (fingerprint of the fixed instruction text), `call_site`,
 * and `job` only when the developer set an explicit label. End-user text is not sent unless sendText is on, and then only redacted.
 */
import { callSiteFromStack, fingerprint, sha256Hex, systemText, textOf } from "./fingerprint.js";
import { legacyColumns, readOutput, readUsage } from "./usage.js";
import { wasCutOff } from "./rules.js";

export const PATCHED = Symbol.for("mcm.patched");
const ORIGINAL = Symbol.for("mcm.original");
export const PROMPT_PLACEHOLDER = "[instruction fingerprint only]";
export const OUTPUT_WITHHELD = "[withheld]";
const MAX_TEXT = 4000;

const KNOWN_HOSTS = {
  "api.openai.com": "openai", "api.anthropic.com": "anthropic", "generativelanguage.googleapis.com": "gemini", "api.groq.com": "groq",
  "api.together.xyz": "together_ai", "api.mistral.ai": "mistral", "api.deepseek.com": "deepseek", "api.fireworks.ai": "fireworks_ai",
  "api.cerebras.ai": "cerebras", "api.x.ai": "xai", "api.deepinfra.com": "deepinfra",
};

export function providerFor(baseUrl) {
  try {
    const u = new URL(String(baseUrl));
    const host = u.hostname.toLowerCase();
    if (KNOWN_HOSTS[host]) return KNOWN_HOSTS[host];
    if ((host === "localhost" || host === "127.0.0.1") && u.port === "11434") return "ollama";
  } catch {
    // not a URL
  }
  return undefined;
}

const REDACT = [
  [/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g, "[email]"],
  [/\b(?:sk|pk|rk|key|token|ghp|xox[bp])[-_][A-Za-z0-9_-]{16,}\b/g, "[secret]"],
  [/\bbearer\s+[A-Za-z0-9._~+/=-]{16,}/gi, "Bearer [secret]"],
  [/\b(?:[0-9][ -]?){12,19}\b/g, "[number]"],
];

/** Masks emails, secret-looking tokens and long digit runs and caps the length. Used only when sendText is on. */
export function redact(text) {
  let t = String(text);
  for (const [pattern, replacement] of REDACT) t = t.replace(pattern, replacement);
  return t.slice(0, MAX_TEXT);
}

function userText(flavour, params) {
  const key = flavour === "openai_chat" || flavour === "anthropic" ? "messages" : flavour === "openai_responses" ? "input" : "contents";
  const items = params?.[key] ?? (flavour === "gemini_legacy" ? params : undefined);
  if (typeof items === "string") return items;
  if (!Array.isArray(items)) return textOf(items) ?? "";
  return items
    .filter((i) => !(i && (i.role === "system" || i.role === "developer")))
    .map((i) => textOf(i?.content ?? i))
    .filter(Boolean)
    .join("\n");
}

function getUuid() {
  const c = globalThis.crypto;
  if (c && typeof c.randomUUID === "function") return c.randomUUID();
  const hex = (n) => Array.from({ length: n }, () => Math.floor(Math.random() * 16).toString(16)).join("");
  return `${hex(8)}-${hex(4)}-4${hex(3)}-${"89ab"[Math.floor(Math.random() * 4)]}${hex(3)}-${hex(12)}`;
}

/**
 * A sender that never rejects and never blocks the app. Posts to `${apiUrl}/v1/runs` with X-API-Key, an AbortController timeout,
 * retries on 429/5xx, and a breaker (drops runs for a while after repeated failures).
 */
export function createSender({ apiUrl, apiKey, fetch: fetchImpl, timeoutMs = 3000, retries = 2, backoffMs = 200, breakerThreshold = 5, breakerCooldownMs = 30000, onError = () => {} }) {
  const base = String(apiUrl).replace(/\/+$/, "");
  let failures = 0;
  let openUntil = 0;
  const pending = new Set();

  async function post(body) {
    const f = fetchImpl ?? globalThis.fetch;
    for (let attempt = 0; attempt <= retries; attempt += 1) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const reply = await f(`${base}/v1/runs`, { method: "POST", headers: { "X-API-Key": apiKey, "Content-Type": "application/json" }, body, signal: controller.signal });
        if (reply.ok) return true;
        if (reply.status !== 429 && reply.status < 500) return "rejected"; // a rejection will not improve on retry; the API is up
      } catch (error) {
        onError(error);
      } finally {
        clearTimeout(timer);
      }
      if (attempt < retries && backoffMs > 0) await new Promise((r) => setTimeout(r, backoffMs * (attempt + 1)));
    }
    return false;
  }

  /** Returns a promise (for ctx.waitUntil or flush) that never rejects. */
  function send(payload) {
    const run = (async () => {
      try {
        if (Date.now() < openUntil) return false;
        const outcome = await post(JSON.stringify(payload));
        if (outcome === false) {
          failures += 1;
          if (failures >= breakerThreshold) openUntil = Date.now() + breakerCooldownMs;
          return false;
        }
        failures = 0;
        return outcome === true;
      } catch (error) {
        try { onError(error); } catch { /* ignore */ }
        return false;
      }
    })();
    pending.add(run);
    run.finally(() => pending.delete(run));
    return run;
  }

  return { send, flush: () => Promise.all([...pending]), apiUrl: base };
}

const noop = () => {};
const TEXT_KEPT = 262144; // characters of a streamed answer kept for rule checks

/**
 * Marks "an SDK-class wrapper is running" so the raw-fetch observer (rawhttp.js) does not record the same call a second time (OpenAI
 * and Anthropic SDKs call fetch inside). Node: auto.js swaps in an AsyncLocalStorage scope, which follows the call through retries
 * and awaits exactly. Workers: a counter of SDK calls still pending (no AsyncLocalStorage without Node modules); while one is
 * pending, a raw call to a provider host that starts at the same moment is not recorded either (an under-count, never a double).
 */
let scopeImpl = null;
let pendingSdkCalls = 0;
export function setSdkScope(impl) { scopeImpl = impl; }
export const sdkScope = {
  run(fn) {
    if (scopeImpl) return scopeImpl.run(fn);
    pendingSdkCalls += 1;
    let done = false;
    const end = () => { if (!done) { done = true; pendingSdkCalls -= 1; } };
    let result;
    try {
      result = fn();
    } catch (error) {
      end();
      throw error;
    }
    // A promise that can hand out the raw response is lazy: calling .then here would read the body before the app chose how.
    if (result && typeof result.then === "function" && typeof result.asResponse !== "function") result.then(end, end);
    else setTimeout(end, 0);
    return result;
  },
  active() { return scopeImpl ? scopeImpl.active() : pendingSdkCalls > 0; },
};

function readModel(flavour, params, instance) {
  if (typeof params?.model === "string") return params.model;
  if (flavour === "gemini_legacy" && typeof instance?.model === "string") return instance.model.replace(/^models\//, "");
  return undefined;
}

function safeLength(params) {
  try {
    return JSON.stringify({ ...params, stream_options: undefined }).length;
  } catch {
    return 0;
  }
}

/**
 * deps: { getConfig(): {sendText, normalise} | null, submit(payload): any (may return a promise), getTask(): string|undefined, cwd?: string,
 *         rules?: a client from rules.js (rule checks run locally; only pass/fail and reason codes are sent) }
 */
const RULES_WAIT_MS = 1500;

export function createEngine(deps) {
  const seen = new WeakSet();

  function begin(instance, spec, args) {
    try {
      const cfg = deps.getConfig();
      if (!cfg) return null;
      const params = args[0] && typeof args[0] === "object" ? args[0] : {};
      const { flavour } = spec;
      const stream = spec.kind === "gstream" || params.stream === true;
      let provider = "gemini";
      if (flavour.startsWith("openai")) provider = providerFor(instance?._client?.baseURL ?? instance?.client?.baseURL) ?? "openai";
      else if (flavour === "anthropic") provider = "anthropic";
      const group = fingerprint(systemText(flavour, params, instance), cfg.normalise);
      const site = callSiteFromStack(new Error().stack, deps.cwd);
      const task = deps.getTask ? deps.getTask(instance) : undefined;
      return { started: Date.now(), flavour, kind: spec.kind, params, model: readModel(flavour, params, instance), provider, group, site, task, stream, cfg };
    } catch {
      return null;
    }
  }

  function finish(ctx, response, extra = {}) {
    try {
      if (response && typeof response === "object") {
        if (seen.has(response)) return;
        seen.add(response);
      }
      const usage = response?.usage ?? response?.usageMetadata ?? response?.usage_metadata;
      const ledger = readUsage(usage);
      const resolved = response?.model ?? response?.modelVersion ?? ctx.model ?? "unknown";
      const body = {
        run_id: getUuid(),
        model: ctx.model ?? resolved,
        model_version: resolved,
        provider: ctx.provider,
        prompt: PROMPT_PLACEHOLDER,
        output: OUTPUT_WITHHELD,
        latency_ms: Date.now() - ctx.started,
        usage_shape: response === undefined || response === null ? "none" : ledger.shape,
        reasoning_tokens: ledger.fields.reasoning,
        tool_use_input_tokens: ledger.fields.tool_use_input,
        ...legacyColumns(ledger),
        call_site: ctx.site,
      };
      if (ledger.shape === "none" && ctx.stream) { // a stream that reported no usage: estimate, 4 characters per token
        body.tokens_in = Math.floor(safeLength(ctx.params) / 4);
        body.tokens_out = Math.floor((extra.chars ?? 0) / 4);
      }
      if (ctx.task) body.job = ctx.task; // an explicit label: the only way a job name is ever sent
      else body.group_key = ctx.group ?? sha256Hex(`call_site:${ctx.site ?? "unknown"}`);
      const text = extra.text || (response ? readOutput(response) : undefined);
      const kind = ctx.task ? "job" : "group";
      const key = ctx.task ?? body.group_key;
      const truncated = extra.chars === undefined ? wasCutOff(response) : null;
      const complete = () => {
        try {
          if (deps.rules && typeof text === "string") { // rule checks run here, on the text already in memory; only the verdict is sent
            const verdict = deps.rules.judge(kind, key, text, truncated);
            if (verdict) body.check_result = verdict;
            else body.check_unavailable = true; // no verdict could be made here: the server may fall back to what it can judge without the text
          }
          if (ctx.cfg.sendText) {
            const user = userText(ctx.flavour, ctx.params);
            if (user) body.prompt = redact(user);
            if (typeof text === "string" && text) body.output = redact(text);
          }
          const clean = Object.fromEntries(Object.entries(body).filter(([, v]) => v !== undefined && v !== null));
          const r = deps.submit(clean);
          if (r && typeof r.catch === "function") r.catch(noop);
        } catch {
          // never into the app
        }
      };
      // A cold rules cache (first call of a fresh process or Worker isolate): fetch the rules BEFORE the record is sent, for at most
      // RULES_WAIT_MS. This runs after the app's own AI call has returned, so the app is never held up by it.
      if (deps.rules && typeof text === "string" && typeof deps.rules.whenReady === "function" && deps.rules.isCold?.(kind, key)) {
        const waiting = Promise.resolve(deps.rules.whenReady(kind, key, RULES_WAIT_MS)).catch(noop).then(complete);
        try { deps.keepAlive?.(waiting); } catch { /* the request has ended: best-effort */ }
        return waiting;
      }
      complete();
    } catch {
      // never into the app
    }
  }

  /** Collects usage and text length from stream chunks without altering them. */
  function accumulator(ctx) {
    const a = { usage: undefined, model: undefined, chars: 0, texts: [] };
    const text = (piece) => {
      if (typeof piece === "string") {
        a.chars += piece.length;
        if ((ctx.cfg.sendText || deps.rules) && a.chars <= TEXT_KEPT) a.texts.push(piece);
      }
    };
    a.feed = (c) => {
      try {
        if (ctx.flavour === "openai_chat") {
          a.model = c?.model ?? a.model;
          if (c?.usage) a.usage = c.usage;
          text(c?.choices?.[0]?.delta?.content);
        } else if (ctx.flavour === "openai_responses") {
          if (c?.type === "response.output_text.delta") text(c.delta);
          if (c?.response?.usage) { a.usage = c.response.usage; a.model = c.response.model ?? a.model; }
        } else if (ctx.flavour === "anthropic") {
          if (c?.type === "message_start") {
            a.model = c.message?.model ?? a.model;
            a.usage = { ...(c.message?.usage ?? {}) };
          } else if (c?.type === "message_delta") {
            const merged = { ...(a.usage ?? {}) };
            for (const [k, v] of Object.entries(c.usage ?? {})) if (v !== null && v !== undefined) merged[k] = v;
            a.usage = merged;
          } else if (c?.type === "content_block_delta") text(c.delta?.text);
        } else {
          if (c?.usageMetadata) a.usage = c.usageMetadata;
          a.model = c?.modelVersion ?? a.model;
          if (ctx.cfg.sendText || deps.rules) text(readOutput(c));
        }
      } catch {
        // ignore a chunk we cannot read
      }
    };
    a.done = () => finish(ctx, a.usage ? { model: a.model, usage: a.usage } : undefined, { chars: a.chars, text: a.texts.join("") });
    return a;
  }

  /** Observe a stream without consuming or changing it: the same object comes back, only its iteration hooks are wrapped. */
  function watchStream(stream, ctx) {
    const acc = accumulator(ctx);
    let ended = false;
    const end = (failed) => {
      if (!ended) {
        ended = true;
        if (!failed) acc.done();
      }
    };
    try {
      if (typeof stream.next === "function") { // an async generator (Gemini)
        const next = stream.next.bind(stream);
        stream.next = async (...a) => {
          try {
            const r = await next(...a);
            if (r.done) end(false); else acc.feed(r.value);
            return r;
          } catch (error) {
            end(true);
            throw error;
          }
        };
        for (const name of ["return", "throw"]) {
          if (typeof stream[name] === "function") {
            const orig = stream[name].bind(stream);
            stream[name] = async (...a) => {
              end(name === "throw");
              return orig(...a);
            };
          }
        }
      } else if (typeof stream[Symbol.asyncIterator] === "function") { // an SDK Stream class (OpenAI, Anthropic)
        const orig = stream[Symbol.asyncIterator].bind(stream);
        stream[Symbol.asyncIterator] = async function* observed() {
          let failed = false;
          try {
            for await (const chunk of { [Symbol.asyncIterator]: orig }) {
              acc.feed(chunk);
              yield chunk;
            }
          } catch (error) {
            failed = true;
            throw error;
          } finally {
            end(failed);
          }
        };
      }
    } catch {
      // leave the stream exactly as it was
    }
    return stream;
  }

  function onResolved(ctx, value) {
    try {
      const isStream = value && (typeof value[Symbol.asyncIterator] === "function" || typeof value.next === "function");
      if (ctx.stream && isStream) {
        watchStream(value, ctx);
      } else if (value && typeof value === "object" && value.stream && value.response && typeof value.response.then === "function") {
        value.response.then((r) => finish(ctx, r), noop); // @google/generative-ai streaming: {stream, response}
      } else if (ctx.flavour === "gemini_legacy" && value && typeof value === "object" && value.response && typeof value.response === "object") {
        finish(ctx, value.response);
      } else {
        finish(ctx, value);
      }
    } catch {
      // never into the app
    }
  }

  function observe(ctx, result) {
    try {
      if (ctx.kind === "manager") { // @anthropic-ai/sdk messages.stream(): an event emitter that ends with the final message
        if (result && typeof result.on === "function") result.on("finalMessage", (m) => finish(ctx, m));
        return;
      }
      if (result && typeof result.then === "function") {
        if (typeof result.asResponse === "function") {
          // An SDK promise that can hand out the raw response: do not read it before the app has decided how it will.
          let used = false;
          for (const name of ["asResponse", "withResponse"]) {
            if (typeof result[name] === "function") {
              const o = result[name];
              result[name] = function marked(...a) { used = true; return o.apply(this, a); };
            }
          }
          queueMicrotask(() => { if (!used) result.then((v) => onResolved(ctx, v), noop); });
        } else {
          result.then((v) => onResolved(ctx, v), noop);
        }
      } else {
        onResolved(ctx, result);
      }
    } catch {
      // never into the app
    }
  }

  function makeWrapper(orig, spec) {
    const wrapper = function mcmWrapped(...args) {
      const ctx = begin(this, spec, args);
      const result = sdkScope.run(() => orig.apply(this, args));
      if (ctx) observe(ctx, result);
      return result;
    };
    Object.defineProperty(wrapper, PATCHED, { value: true });
    Object.defineProperty(wrapper, ORIGINAL, { value: orig });
    return wrapper;
  }

  /** Wrap owner[name] (a prototype or an instance). Idempotent. */
  function patch(owner, name, spec, { force = false } = {}) {
    try {
      const current = owner?.[name];
      if (typeof current !== "function" || (current[PATCHED] && !force)) return false;
      const orig = current[ORIGINAL] ?? current; // force: replace our own wrapper instead of stacking a second one
      owner[name] = makeWrapper(orig, spec);
      return true;
    } catch {
      return false;
    }
  }

  /**
   * For SDKs whose constructor assigns the method onto each new client (`this.generateContent = async (...) => ...`, as the
   * real @google/genai does), there is no prototype method to wrap. Put a setter on the class prototype instead: the
   * constructor's assignment lands in the setter, which stores the wrapped function on that instance. Clients created before
   * instrument() are not covered (use wrap(client) for those).
   */
  function patchAssigned(proto, name, spec) {
    try {
      if (!proto || typeof proto !== "object") return false;
      const own = Object.getOwnPropertyDescriptor(proto, name);
      if (own && (own.set || typeof own.value === "function")) return false; // already a setter of ours, or a real prototype method
      Object.defineProperty(proto, name, {
        configurable: true,
        enumerable: false,
        get() { return undefined; },
        set(value) {
          let stored = value;
          try { if (typeof value === "function" && !value[PATCHED]) stored = makeWrapper(value, spec); } catch { /* keep the original */ }
          Object.defineProperty(this, name, { value: stored, writable: true, configurable: true, enumerable: true });
        },
      });
      return true;
    } catch {
      return false;
    }
  }

  const SPECS = {
    openaiChat: ["create", { flavour: "openai_chat", kind: "call" }],
    openaiResponses: ["create", { flavour: "openai_responses", kind: "call" }],
    anthropicCreate: ["create", { flavour: "anthropic", kind: "call" }],
    anthropicStream: ["stream", { flavour: "anthropic", kind: "manager" }],
    genai: ["generateContent", { flavour: "gemini", kind: "call" }],
    genaiStream: ["generateContentStream", { flavour: "gemini", kind: "gstream" }],
    legacy: ["generateContent", { flavour: "gemini_legacy", kind: "call" }],
    legacyStream: ["generateContentStream", { flavour: "gemini_legacy", kind: "gstream" }],
  };

  /** Patch the resource objects of one client (an instance, or the instance whose prototypes you want patched). Returns how many methods. */
  function patchClient(client, { prototypes = false, force = false } = {}) {
    let n = 0;
    if (!client || typeof client !== "object") return 0;
    const add = (owner, key) => {
      const target = owner && prototypes ? Object.getPrototypeOf(owner) : owner;
      if (target && patch(target, ...SPECS[key], { force })) n += 1;
      else if (prototypes && owner && target && typeof target[SPECS[key][0]] !== "function" && typeof owner[SPECS[key][0]] === "function"
        && patchAssigned(target, SPECS[key][0], SPECS[key][1])) n += 1; // the constructor assigns it on each instance
    };
    add(client.chat?.completions, "openaiChat");
    add(client.responses, "openaiResponses");
    add(client.messages, "anthropicCreate");
    add(client.messages, "anthropicStream");
    add(client.models, "genai");
    add(client.models, "genaiStream");
    if (typeof client.generateContent === "function") {
      add(client, "legacy");
      add(client, "legacyStream");
    }
    return n;
  }

  return { patch, patchClient, SPECS, finish, accumulator };
}

export function cleanTaskName(name) {
  const t = String(name ?? "").trim().slice(0, 100);
  return t || undefined;
}
