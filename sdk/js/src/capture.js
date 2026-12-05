/**
 * `npx tokenheron sample-usage --port 4318 --out FILE` (older name: capture-otlp): a tiny local OTLP/HTTP sink for catching one real payload.
 * Same idea as `python -m tokenheron capture-otlp`: listens on 127.0.0.1 only, never forwards anything, appends one JSON line per
 * request (time, path, content-type, headers without any authorization/key/token/cookie/secret header, and the body: JSON decoded,
 * otherwise the raw bytes in base64; this Node tool does not decode protobuf, the Python one does). `user.email` values are blanked.
 */
import { appendFileSync } from "node:fs";
import { createServer } from "node:http";
import { gunzipSync } from "node:zlib";

const MAX_BODY = 16 * 1024 * 1024;
const SECRET = ["authorization", "key", "token", "cookie", "secret"];

function clean(v) {
  if (Array.isArray(v)) return v.map(clean);
  if (v && typeof v === "object") {
    if (v.key === "user.email" && v.value && typeof v.value === "object") return { ...v, value: { stringValue: "[removed]" } };
    return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, clean(x)]));
  }
  return v;
}

export function entry(path, headers, body) {
  const kind = String(headers["content-type"] || "").split(";")[0].trim().toLowerCase();
  const kept = Object.fromEntries(Object.entries(headers).filter(([k]) => !SECRET.some((s) => k.toLowerCase().includes(s))));
  const out = { time: new Date().toISOString().replace(/\.\d+Z$/, "Z"), path, content_type: kind, headers: kept, bytes: body.length };
  let raw = body;
  if (String(headers["content-encoding"] || "").toLowerCase() === "gzip") {
    try {
      raw = gunzipSync(body);
    } catch {
      /* keep the bytes as they came */
    }
  }
  let decoded;
  if (kind === "application/json") {
    try {
      decoded = JSON.parse(raw.toString("utf8"));
    } catch {
      /* saved raw below */
    }
  }
  if (decoded !== undefined) out.decoded = clean(decoded);
  else out.body_base64 = raw.toString("base64");
  return out;
}

export function makeServer(outPath, onRequest = null) {
  return createServer((req, res) => {
    const chunks = [];
    let size = 0;
    req.on("data", (c) => {
      size += c.length;
      if (size <= MAX_BODY) chunks.push(c);
    });
    req.on("end", () => {
      if (size > MAX_BODY) {
        res.writeHead(413).end();
        return;
      }
      const item = entry(req.url || "/", req.headers, Buffer.concat(chunks));
      appendFileSync(outPath, JSON.stringify(item) + "\n", "utf8");
      if (onRequest) onRequest(item);
      res.writeHead(200, { "content-type": "application/json" }).end("{}");
    });
  });
}

export async function captureMain(argv, { out = console.log, details = false } = {}) {
  const opt = (name, dflt) => {
    const i = argv.findIndex((a) => a === name || a.startsWith(name + "="));
    if (i < 0) return dflt;
    return argv[i].includes("=") ? argv[i].slice(name.length + 1) : argv[i + 1];
  };
  const port = Number(opt("--port", "4318"));
  const file = opt("--out", "otlp-capture.jsonl");
  const server = makeServer(file, (item) => out(`Got a sample (${Number(item.bytes).toLocaleString("en-US")} bytes).`));
  const base = await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(port, "127.0.0.1", () => resolve(`http://127.0.0.1:${server.address().port}`));
  }).catch((e) => {
    out(`Another program is using port ${port}.`);
    out(`Next: npx tokenheron sample-usage --port ${port + 1}`);
    if (details) out(`Technical detail: ${e.message}`);
    return null;
  });
  if (!base) return 1;
  out(`Waiting for one sample from your tool (on this computer only). Nothing leaves it. Saving to ${file}. Press Ctrl+C when done.`);
  out(`For developers: Gemini CLI can send to ${base}; Codex can send to ${base}/v1/logs.`);
  out("Then use the tool once, stop this, and look at the file (it may contain what you typed if the tool sends it).");
  return await new Promise(() => {});
}
