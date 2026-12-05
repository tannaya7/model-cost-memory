/**
 * Settings for the Node recorder, read once. Order (first one that sets a value wins): arguments, environment (TOKENHERON_API_URL,
 * TOKENHERON_API_KEY, TOKENHERON_SEND_TEXT, TOKENHERON_NORMALISE), ./.tokenheron/config, ~/.tokenheron/config. The files hold KEY=value lines (# comments allowed).
 * No API key means the recorder does nothing, quietly. Same rules as src/agent_memory/recorder_config.py. Node only (reads files).
 */
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

export const DEFAULT_API_URL = "http://127.0.0.1:8000";
const KEYS = ["TOKENHERON_API_URL", "TOKENHERON_API_KEY", "TOKENHERON_SEND_TEXT", "TOKENHERON_NORMALISE", "TOKENHERON_CAPTURE_FETCH"];
// The names and folder this product used before it was called TokenHeron. They still work, after the new ones.
const LEGACY_KEYS = KEYS.map((k) => k.replace("TOKENHERON_", "MCM_"));

export function parseConfigText(text) {
  const values = {};
  for (const raw of String(text).split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#") || !line.includes("=")) continue;
    const i = line.indexOf("=");
    const key = line.slice(0, i).replace(/^export\s+/, "").trim().toUpperCase();
    if (KEYS.includes(key) || LEGACY_KEYS.includes(key)) values[key] = line.slice(i + 1).trim().replace(/^["']|["']$/g, "");
  }
  return values;
}

function readConfigFile(path) {
  try {
    return parseConfigText(readFileSync(path, "utf8"));
  } catch {
    return {};
  }
}

export const truthy = (v) => ["1", "true", "yes", "on"].includes(String(v).trim().toLowerCase());

/** args: { apiUrl, apiKey, sendText, normalise } (undefined = not set). */
export function loadConfig(args = {}, { env = process.env, cwd = process.cwd(), home = homedir() } = {}) {
  const files = [readConfigFile(join(cwd, ".tokenheron", "config")), readConfigFile(join(home, ".tokenheron", "config")),
                 readConfigFile(join(cwd, ".mcm", "config")), readConfigFile(join(home, ".mcm", "config"))];
  const pick = (arg, key) => {
    if (arg !== undefined && arg !== null) return arg;
    for (const name of [key, key.replace("TOKENHERON_", "MCM_")]) {
      if (env[name]) return env[name];
      for (const f of files) if (f[name]) return f[name];
    }
    return undefined;
  };
  const sendText = pick(args.sendText, "TOKENHERON_SEND_TEXT");
  const mode = String(pick(args.normalise, "TOKENHERON_NORMALISE") ?? "full").trim().toLowerCase();
  return {
    apiUrl: String(pick(args.apiUrl, "TOKENHERON_API_URL") ?? DEFAULT_API_URL).replace(/\/+$/, ""),
    apiKey: String(pick(args.apiKey, "TOKENHERON_API_KEY") ?? ""),
    sendText: sendText === true || (sendText !== undefined && sendText !== false && truthy(sendText)),
    normalise: mode === "whitespace" ? "whitespace" : "full",
    captureFetch: args.captureFetch === true || (args.captureFetch === undefined && truthy(pick(undefined, "TOKENHERON_CAPTURE_FETCH") ?? "")),
  };
}
