/**
 * The TokenHeron recorder for JavaScript and TypeScript apps (Node 18 or newer, no dependencies).
 *
 *   import { createRecorder } from "tokenheron";
 *   const heron = createRecorder(); // reads TOKENHERON_API_URL and TOKENHERON_API_KEY
 *   const response = await openai.chat.completions.create({ model: "my-model", messages });
 *   void mcm.record("read-invoices", { prompt, response, provider: "openai" }); // never throws, never waits for the network
 *
 * It copies one finished call to POST /v1/runs. It reads usage the same way the Python recorder does (the two are compared on
 * shared test cases in sdk/fixtures/usage_cases.json), sends in the background and never throws into your app.
 * Tool calls and raw usage blocks are not sent by this version.
 */
import { randomUUID } from "node:crypto";

import { legacyColumns, readOutput, readUsage } from "./usage.js";

export { SHAPES, legacyColumns, readOutput, readUsage } from "./usage.js";

const get = (obj, ...path) => path.reduce((cur, name) => (cur === null || cur === undefined ? undefined : cur[name]), obj);

const clip = (value, n) => (typeof value === "string" && value ? value.slice(0, n) : undefined);

/** The optional feature label, made safe for the server's rules: letters, digits, spaces and . _ - only, at most 100 characters,
 *  starting with a letter or digit. Anything else becomes an underscore; nothing usable left means no label, never a refused call. */
export function cleanFeature(value) {
  if (value === undefined || value === null) return undefined;
  const text = String(value).trim().replace(/[^A-Za-z0-9._ -]/g, "_").slice(0, 100).replace(/^[ ._-]+|[ ._-]+$/g, "");
  return text || undefined;
}

export function buildPayload(job, call) {
  const response = call.response;
  const usage = get(response, "usage") ?? get(response, "usageMetadata") ?? get(response, "usage_metadata");
  const ledger = readUsage(usage);
  const resolved = call.modelVersion ?? get(response, "model") ?? get(response, "modelVersion") ?? call.model ?? "unknown";
  const body = {
    run_id: randomUUID(),
    job,
    prompt: call.prompt,
    output: call.output ?? readOutput(response),
    model: call.model ?? resolved,
    model_version: resolved,
    provider: call.provider,
    prompt_version: call.promptVersion,
    effort: call.effort,
    agent: clip(call.agent, 100),
    feature: cleanFeature(call.feature),
    trace_id: clip(call.traceId, 200),
    span_id: clip(call.spanId, 200),
    parent_span_id: clip(call.parentSpanId, 200),
    latency_ms: call.latencyMs,
    usage_shape: response === undefined || response === null ? undefined : ledger.shape, // "none" = the response carried no usage block
    reasoning_tokens: ledger.fields.reasoning,
    tool_use_input_tokens: ledger.fields.tool_use_input,
    ...legacyColumns(ledger),
    ...Object.fromEntries(Object.entries(call.explicit ?? {}).filter(([, v]) => v !== undefined && v !== null)),
  };
  return Object.fromEntries(Object.entries(body).filter(([, v]) => v !== undefined && v !== null));
}

/**
 * @param {{ apiUrl?: string, apiKey?: string, fetch?: typeof fetch, timeoutMs?: number, retries?: number, onError?: (e: Error) => void }} [options]
 */
export function createRecorder(options = {}) {
  const env = typeof process !== "undefined" ? process.env : {};
  const apiUrl = (options.apiUrl ?? env.TOKENHERON_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
  const apiKey = options.apiKey ?? env.TOKENHERON_API_KEY ?? "";
  const send = options.fetch ?? globalThis.fetch;
  const timeoutMs = options.timeoutMs ?? 5000;
  const retries = options.retries ?? 2;
  const onError = options.onError ?? (() => {});

  /** Copies one finished call to the dashboard. Resolves when done; never rejects, so `void mcm.record(...)` is safe. */
  async function record(job, call) {
    try {
      const body = JSON.stringify(buildPayload(job, call));
      for (let attempt = 0; attempt <= retries; attempt += 1) {
        try {
          const controller = new AbortController();
          const timer = setTimeout(() => controller.abort(), timeoutMs);
          let reply;
          try {
            reply = await send(`${apiUrl}/v1/runs`, {
              method: "POST", headers: { "X-API-Key": apiKey, "Content-Type": "application/json" }, body, signal: controller.signal,
            });
          } finally {
            clearTimeout(timer);
          }
          if (reply.ok) return true;
          if (reply.status !== 429 && reply.status < 500) return false; // rejected: retrying will not help
        } catch (error) {
          onError(error);
        }
        if (attempt < retries) await new Promise((r) => setTimeout(r, 200 * (attempt + 1)));
      }
      return false;
    } catch (error) {
      onError(error);
      return false;
    }
  }

  return { record, apiUrl };
}
