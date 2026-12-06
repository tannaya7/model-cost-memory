/**
 * Rule checks on one answer, run inside the app. The same rules and the same reason codes as src/agent_memory/rules_eval.py (the shared
 * cases in sdk/fixtures/rules_cases.json run against both). Only `{ passed, reasons, rules_version }` leaves the app, never the text.
 *
 * `createRulesClient` keeps the task rules in memory. It fetches GET /v1/check-rules lazily in the background on first use, again
 * every 5 minutes and when it meets a group it has not asked about, and keeps the last good copy. Judging never waits for the network
 * and never throws: offline, a failed fetch or an unknown group simply give no result, and the run stays unknown on the server.
 */

const MAX_RULES = 20;
const MAX_REASONS = 8;
const EVAL_CAP = 262144;
const REGEX_CAP = 20000;
const MAX_ITEMS_CHECKED = 100;
const RULE_TYPES = new Set(["non_empty", "json_valid", "json_schema", "required_keys", "regex", "length", "forbidden", "finish_ok"]);
const FENCE = /^```[a-zA-Z0-9_-]*\s*\n([\s\S]*?)\n?```\s*$/;
const WS_EDGE = /^[ \t\n\r\x0b\x0c]+|[ \t\n\r\x0b\x0c]+$/g;
const CODE_BAD = /[^A-Za-z0-9_.-]/g;
const SURROGATE = /[\ud800-\udfff]/;

const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const strip = (s) => s.replace(WS_EDGE, "");

function code(prefix, detail = "") {
  if (!detail) return prefix.slice(0, 64);
  const room = 64 - prefix.length - 1;
  return `${prefix}:${detail.replace(CODE_BAD, "_").toLowerCase().slice(0, room)}`.slice(0, 64);
}

function codePoints(s) {
  if (!SURROGATE.test(s)) return s.length;
  let n = 0;
  for (const _ of s) n += 1; // eslint-disable-line no-unused-vars
  return n;
}

export function parseJson(text) {
  if (typeof text !== "string") return [false, undefined];
  let candidate = strip(text);
  if (!candidate) return [false, undefined];
  const fenced = FENCE.exec(candidate);
  if (fenced) candidate = strip(fenced[1]);
  try {
    return [true, JSON.parse(candidate)];
  } catch { /* try the object inside prose */ }
  const start = candidate.indexOf("{");
  const end = candidate.lastIndexOf("}");
  if (start !== -1 && end > start) {
    try {
      return [true, JSON.parse(candidate.slice(start, end + 1))];
    } catch { /* not JSON */ }
  }
  return [false, undefined];
}

function kindOf(v) {
  if (v === null) return "null";
  if (Array.isArray(v)) return "array";
  const t = typeof v;
  return t === "object" ? "object" : t;
}

function jsonEqual(a, b) {
  const ka = kindOf(a);
  if (ka !== kindOf(b)) return false;
  if (ka === "array") return a.length === b.length && a.every((x, i) => jsonEqual(x, b[i]));
  if (ka === "object") {
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every((k) => has(b, k) && jsonEqual(a[k], b[k]));
  }
  return a === b;
}

function isType(value, name) {
  if (name === "integer") return kindOf(value) === "number" && Number.isInteger(value);
  return kindOf(value) === name;
}

const where = (path) => (path.length ? path.join(".") : "root");

function schemaErrors(schema, value, path, out) {
  const t = schema.type;
  if (t !== undefined && t !== null) {
    const names = Array.isArray(t) ? t : [t];
    if (!names.some((n) => isType(value, n))) {
      out.add(code("schema_type", where(path)));
      return;
    }
  }
  if (Array.isArray(schema.enum) && !schema.enum.some((e) => jsonEqual(value, e))) out.add(code("schema_enum", where(path)));
  if (typeof value === "string") {
    const size = codePoints(value);
    if (Number.isInteger(schema.minLength) && size < schema.minLength) out.add(code("schema_short", where(path)));
    if (Number.isInteger(schema.maxLength) && size > schema.maxLength) out.add(code("schema_long", where(path)));
  }
  if (kindOf(value) === "object") {
    for (const key of schema.required ?? []) if (!has(value, key)) out.add(code("schema_missing", where([...path, String(key)])));
    for (const [key, sub] of Object.entries(schema.properties ?? {})) {
      if (has(value, key) && sub && typeof sub === "object") schemaErrors(sub, value[key], [...path, key], out);
    }
  }
  if (Array.isArray(value) && schema.items && typeof schema.items === "object" && !Array.isArray(schema.items)) {
    value.slice(0, MAX_ITEMS_CHECKED).forEach((item, i) => schemaErrors(schema.items, item, [...path, String(i)], out));
  }
}

const compiled = new WeakMap();
function regexFor(rule) {
  let re = compiled.get(rule);
  if (re === undefined) {
    try { re = new RegExp(rule.pattern); } catch { re = null; }
    compiled.set(rule, re);
  }
  return re;
}

/**
 * `{ passed, reasons }` for the answer, or `null` when a rule is not understood (nothing is then decided or sent).
 * `truncated`: the provider cut the answer at its token limit (only `finish_ok` reads it).
 */
export function evaluate(rules, text, { truncated = false } = {}) {
  if (!Array.isArray(rules) || rules.length === 0 || rules.length > MAX_RULES) return null;
  if (rules.some((r) => !r || typeof r !== "object" || !RULE_TYPES.has(r.type))) return null;
  const body = (typeof text === "string" ? text : "").slice(0, EVAL_CAP);
  const head = body.slice(0, REGEX_CAP);
  const reasons = [];
  let parsed;
  const jsonOf = () => (parsed ??= parseJson(body));
  for (const rule of rules) {
    switch (rule.type) {
      case "non_empty":
        if (!strip(body)) reasons.push("empty");
        break;
      case "json_valid":
        if (!jsonOf()[0]) reasons.push("not_json");
        break;
      case "json_schema": {
        if (!rule.schema || typeof rule.schema !== "object" || Array.isArray(rule.schema)) return null;
        const [ok, value] = jsonOf();
        if (!ok) reasons.push("not_json");
        else {
          const found = new Set();
          schemaErrors(rule.schema, value, [], found);
          reasons.push(...[...found].sort());
        }
        break;
      }
      case "required_keys": {
        if (!Array.isArray(rule.keys)) return null;
        const [ok, value] = jsonOf();
        if (!ok) reasons.push("not_json");
        else if (kindOf(value) !== "object") reasons.push("not_object");
        else for (const k of rule.keys) if (!has(value, String(k))) reasons.push(code("missing_key", String(k)));
        break;
      }
      case "regex": {
        if (typeof rule.pattern !== "string" || rule.pattern.length > 200) return null;
        const re = regexFor(rule);
        if (!re) return null;
        const hit = re.test(head);
        if (rule.must === "not_match") {
          if (hit) reasons.push("regex_matched");
        } else if (!hit) reasons.push("regex_no_match");
        break;
      }
      case "length": {
        const size = codePoints(body);
        if (Number.isInteger(rule.min) && size < rule.min) reasons.push("too_short");
        if (Number.isInteger(rule.max) && size > rule.max) reasons.push("too_long");
        break;
      }
      case "forbidden": {
        if (!Array.isArray(rule.strings)) return null;
        const low = head.toLowerCase();
        rule.strings.forEach((bad, i) => {
          if (typeof bad === "string" && bad && low.includes(bad.toLowerCase())) reasons.push(code("forbidden", String(i)));
        });
        break;
      }
      case "finish_ok":
        if (truncated === null) return null; // a streamed answer: whether it was cut off is not known here
        if (truncated) reasons.push("cut_off");
        break;
      default:
        return null;
    }
  }
  const unique = [...new Set(reasons)];
  return { passed: unique.length === 0, reasons: unique.slice(0, MAX_REASONS) };
}

/** True when the provider cut the answer at its output limit (OpenAI, Anthropic and Gemini response shapes). */
export function wasCutOff(response) {
  try {
    if (response?.stop_reason === "max_tokens") return true;
    if (response?.choices?.[0]?.finish_reason === "length") return true;
    const reason = response?.candidates?.[0]?.finishReason ?? response?.candidates?.[0]?.finish_reason;
    if (reason === "MAX_TOKENS" || reason === "FinishReason.MAX_TOKENS") return true;
    return response?.status === "incomplete" && response?.incomplete_details?.reason === "max_output_tokens";
  } catch {
    return false;
  }
}

/**
 * Keeps the rules for this project in memory. `judge(kind, key, text, truncated)`: kind is "group" (key = the group_key the package
 * sends) or "job" (a task name). Returns `{ passed, reasons, rules_version }`, or undefined when there is nothing to send.
 */
export function createRulesClient({ apiUrl, apiKey, fetch: fetchImpl, now = Date.now, refreshMs = 300000, missRefreshMs = 10000, timeoutMs = 3000, keepAlive, onError = () => {}, failedBackoffMs = 30000 } = {}) {
  const base = String(apiUrl ?? "").replace(/\/+$/, "");
  const state = { byGroup: {}, byJob: {}, etag: null, last: -Infinity, inflight: null, asked: new Set(), wanted: new Set(), failedAt: -Infinity, loaded: false };

  async function fetchRules() {
    const f = fetchImpl ?? globalThis.fetch;
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const groups = [...state.wanted].slice(-50);
      const url = `${base}/v1/check-rules${groups.length ? `?groups=${groups.join(",")}` : ""}`;
      const headers = { "X-API-Key": apiKey };
      if (state.etag) headers["If-None-Match"] = state.etag;
      const reply = await f(url, { method: "GET", headers, signal: controller.signal });
      if (reply.status === 304) {
        for (const g of groups) state.asked.add(g);
        return;
      }
      if (!reply.ok) { state.failedAt = now(); return; }
      const data = await reply.json();
      if (data && typeof data === "object" && data.by_group && data.by_job) {
        state.byGroup = data.by_group;
        state.byJob = data.by_job;
        state.etag = reply.headers?.get?.("etag") ?? null;
        state.loaded = true;
        for (const g of groups) state.asked.add(g);
      }
    } finally {
      clearTimeout(timer);
    }
  }

  function refresh() {
    if (state.inflight || !apiKey || !base) return;
    state.last = now();
    state.inflight = fetchRules()
      .catch((error) => { state.failedAt = now(); try { onError(error); } catch { /* ignore */ } })
      .finally(() => { state.inflight = null; });
    try { keepAlive?.(state.inflight); } catch { /* ignore */ }
  }

  function judge(kind, key, text, truncated = false) {
    try {
      if (typeof text !== "string" || !key) return undefined;
      const age = now() - state.last;
      const entry = (kind === "job" ? state.byJob : state.byGroup)[key];
      if (kind === "group" && !state.asked.has(key)) state.wanted.add(key);
      if (state.last === -Infinity || age > refreshMs || (!entry && kind === "group" && !state.asked.has(key) && age > missRefreshMs)) refresh();
      if (!entry || !Array.isArray(entry.rules)) return undefined;
      const verdict = evaluate(entry.rules, text, { truncated });
      if (!verdict) return undefined;
      return { passed: verdict.passed, reasons: verdict.reasons, rules_version: String(entry.check_version) };
    } catch {
      return undefined;
    }
  }

  /** True when judging this key now would find no rules because none were fetched yet (a cold start: a fresh Worker isolate, a new process). */
  function isCold(kind, key) {
    try {
      if (!apiKey || !base || !key) return false;
      if (now() - state.failedAt < failedBackoffMs) return false; // the server was just unreachable: do not wait again and again
      const known = (kind === "job" ? state.byJob : state.byGroup)[key];
      if (known) return false;
      return !state.loaded || (kind === "group" && !state.asked.has(key));
    } catch {
      return false;
    }
  }

  /**
   * Resolves (never rejects) once the rules for this key are in memory or after `ms` milliseconds, whichever is first. It only waits
   * when the cache is cold, and starts the fetch itself. Resolves true when the rules are now there.
   */
  async function whenReady(kind, key, ms = 1500) {
    try {
      if (!isCold(kind, key)) return state.loaded;
      if (kind === "group") state.wanted.add(key);
      refresh();
      const pending = state.inflight;
      if (pending) {
        let timer;
        const limit = new Promise((resolve) => { timer = setTimeout(resolve, ms); });
        await Promise.race([pending, limit]);
        clearTimeout(timer);
      }
      return state.loaded && !isCold(kind, key);
    } catch {
      return false;
    }
  }

  return { judge, refresh, isCold, whenReady, whenIdle: () => state.inflight ?? Promise.resolve() };
}
