/**
 * Fingerprint of the fixed instruction text (the system prompt) of an AI call, and the call site. No imports, so it also runs on
 * Cloudflare Workers. The rules are the same as src/agent_memory/fingerprint.py; both read sdk/fixtures/fingerprint_cases.json in
 * their tests, so Python and JavaScript give identical keys.
 *
 * Normalisation ("full"): Unicode NFC, CRLF/CR to LF, ISO dates and date-times to <date>, UUIDs to <uuid>, hex ids of 16+ characters
 * to <hex>, runs of whitespace to one space, trimmed. Case is kept. "whitespace" mode skips the placeholders (TOKENHERON_NORMALISE=whitespace).
 * No instruction text gives null (no key).
 */

const B = "(?<![0-9A-Za-z])";
const E = "(?![0-9A-Za-z])";
const UUID = new RegExp(`${B}[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}${E}`, "g");
const DATE = new RegExp(`${B}[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:?[0-9]{2})?)?${E}`, "g");
const HEX = new RegExp(`${B}[0-9a-fA-F]{16,}${E}`, "g");
const SPACE = /[\t\n\v\f\r \u00a0\u2028\u2029\u3000]+/g;

export function normalise(text, mode = "full") {
  let t = text.normalize("NFC").replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  if (mode !== "whitespace") t = t.replace(UUID, "<uuid>").replace(DATE, "<date>").replace(HEX, "<hex>");
  return t.replace(SPACE, " ").replace(/^ +| +$/g, "");
}

const K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
  0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
  0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
  0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
  0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
  0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

/** SHA-256 as lowercase hex, synchronous and dependency-free (Node's crypto is not available on Workers, subtle.digest is async). */
export function sha256Hex(text) {
  const data = new TextEncoder().encode(text);
  const total = (((data.length + 9 + 63) >> 6) << 6);
  const buf = new Uint8Array(total);
  buf.set(data);
  buf[data.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(total - 8, Math.floor((data.length * 8) / 2 ** 32));
  view.setUint32(total - 4, (data.length * 8) >>> 0);
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let off = 0; off < total; off += 64) {
    for (let i = 0; i < 16; i += 1) w[i] = view.getUint32(off + i * 4);
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i += 1) {
      const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) >>> 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0;
      hh = g; g = f; f = e; e = (d + t1) >>> 0; d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
  }
  return Array.from(h, (x) => x.toString(16).padStart(8, "0")).join("");
}

/** 64 lowercase hex characters, or null when there is no instruction text. */
export function fingerprint(text, mode = "full") {
  if (typeof text !== "string") return null;
  const n = normalise(text, mode);
  return n ? sha256Hex(n) : null;
}

/** Text of a string, a part/block with `text`, a Gemini Content with `parts`, or a list of those. */
export function textOf(value) {
  if (value === null || value === undefined) return undefined;
  if (typeof value === "string") return value;
  if (Array.isArray(value)) {
    const pieces = value.map(textOf).filter(Boolean);
    return pieces.length ? pieces.join("\n") : undefined;
  }
  if (typeof value.text === "string") return value.text;
  return value.parts !== undefined ? textOf(value.parts) : undefined;
}

/** The fixed instruction text of a request. flavour: openai_chat, openai_responses, anthropic, gemini, gemini_legacy (the model carries it). */
export function systemText(flavour, params, instance) {
  try {
    if (flavour === "anthropic") return textOf(params?.system);
    if (flavour === "gemini") return textOf(params?.config?.systemInstruction ?? params?.config?.system_instruction);
    if (flavour === "gemini_legacy") return textOf(instance?.systemInstruction);
    const pieces = [];
    if (flavour === "openai_responses" && typeof params?.instructions === "string") pieces.push(params.instructions);
    const items = flavour === "openai_chat" ? params?.messages : params?.input;
    if (Array.isArray(items)) {
      for (const item of items) {
        if (item && (item.role === "system" || item.role === "developer")) {
          const t = textOf(item.content);
          if (t) pieces.push(t);
        }
      }
    }
    return pieces.length ? pieces.join("\n") : undefined;
  } catch {
    return undefined;
  }
}

const siteCache = new Map();

/**
 * `relative/file.js:function` of the application frame that made the call, from an Error stack string. No line number. Skips
 * node_modules, node:internal and this package. `cwd` makes the path relative (Node); on Workers the bundle's own name is kept.
 */
export function callSiteFromStack(stack, cwd) {
  try {
    for (const raw of String(stack).split("\n").slice(1)) {
      const line = raw.trim();
      if (!line.startsWith("at ")) continue;
      if (/node_modules|node:internal|mcmFetch|mcmWrapped|\(native\)|\/tokenheron\/|\/@mcm\/recorder\/|[\\/]sdk[\\/]js[\\/]src[\\/]/.test(line)) continue;
      const hit = siteCache.get(line);
      if (hit !== undefined) return hit;
      const m = /^at (?:async )?(?:(.*?) \()?(.*?)(?::\d+)?(?::\d+)?\)?$/.exec(line);
      if (!m) continue;
      let file = m[2].replace(/^file:\/\//, "").replace(/^\/([A-Za-z]:)/, "$1").replace(/\\/g, "/");
      const base = cwd ? cwd.replace(/\\/g, "/").replace(/\/+$/, "") : "";
      if (base && file.toLowerCase().startsWith(`${base.toLowerCase()}/`)) file = file.slice(base.length + 1);
      else if (file.startsWith("/") || /^[A-Za-z]:\//.test(file)) {
        // an absolute path can hold a user name: keep only the last part (Node, outside the app folder) or the last two (no folder known)
        const parts = file.split("/");
        file = cwd ? parts[parts.length - 1] : parts.slice(-2).join("/");
      }
      const fn = (m[1] || "").replace(/^(?:async |new )/, "").split(" [as ")[0] || "<anonymous>";
      const site = `${file}:${fn}`.slice(0, 200);
      if (siteCache.size < 2000) siteCache.set(line, site);
      return site;
    }
  } catch {
    // fall through
  }
  return undefined;
}
