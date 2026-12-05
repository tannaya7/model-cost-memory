import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { request } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { gzipSync } from "node:zlib";
import { main } from "../src/cli.js";
import { makeServer } from "../src/capture.js";
import {
  CODEX_BEGIN, CODEX_PREVIEW, codexPath, codexRecordPath, connectCodex, connectGemini, geminiPath, geminiRecordPath, undoCodex, undoGemini,
} from "../src/connect-tools.js";
// A developer's own TOKENHERON_ settings must never reach these tests.
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const URL_ = "http://127.0.0.1:8000";
const KEY = "mcm_secretkey123";
const home = () => mkdtempSync(join(tmpdir(), "mcm-tools-"));
const sink = () => {
  const lines = [];
  return { lines, out: (l) => lines.push(l) };
};
const gread = (h) => JSON.parse(readFileSync(geminiPath(h), "utf8"));
const gseed = (h, data) => {
  mkdirSync(join(h, ".gemini"), { recursive: true });
  writeFileSync(geminiPath(h), JSON.stringify(data));
};
const cseed = (h, text) => {
  mkdirSync(join(h, ".codex"), { recursive: true });
  writeFileSync(codexPath(h), text);
};

test("gemini: merges the telemetry block, keeps other keys, backs up, masks the key", async () => {
  const h = home();
  gseed(h, { theme: "dark", telemetry: { useCollector: true } });
  const s = sink();
  assert.equal(await connectGemini(URL_, KEY, { home: h, out: s.out }), 0);
  assert.deepEqual(gread(h), {
    theme: "dark",
    telemetry: { useCollector: true, enabled: true, target: "local", otlpEndpoint: URL_ + "/v1/otlp", otlpProtocol: "http", otlpHeaders: "x-api-key=" + KEY, logPrompts: false },
  });
  assert.deepEqual(JSON.parse(readFileSync(geminiPath(h) + ".tokenheron-backup", "utf8")), { theme: "dark", telemetry: { useCollector: true } });
  const text = s.lines.join("\n");
  assert.ok(!text.includes(KEY) && text.includes(geminiPath(h)) && text.includes("slightly off"));
  assert.ok(!readFileSync(geminiRecordPath(h), "utf8").includes(KEY));
});

test("gemini: send-text is the only way to log prompts; dry run and a second run change nothing", async () => {
  const h = home();
  assert.equal(await connectGemini(URL_, KEY, { home: h, dryRun: true, out: () => {} }), 0);
  assert.equal(existsSync(geminiPath(h)), false);
  assert.equal(await connectGemini(URL_, KEY, { home: h, sendText: true, out: () => {} }), 0);
  assert.equal(gread(h).telemetry.logPrompts, true);
  assert.equal(gread(h).telemetry.otlpHeaders, `x-api-key=${KEY},x-mcm-send-text=true`);
  const s = sink();
  assert.equal(await connectGemini(URL_, KEY, { home: h, sendText: true, out: s.out }), 0);
  assert.ok(s.lines[0].includes("Already connected"));
});

test("gemini: a conflicting telemetry value is refused without --force, then undo restores the user's own value", async () => {
  const h = home();
  gseed(h, { theme: "dark", telemetry: { enabled: false, keep: 1 } });
  assert.equal(await connectGemini(URL_, KEY, { home: h, out: () => {} }), 1);
  assert.equal(gread(h).telemetry.enabled, false);
  assert.equal(await connectGemini(URL_, KEY, { home: h, force: true, out: () => {} }), 0);
  assert.equal(undoGemini({ home: h, out: () => {} }), 0);
  assert.deepEqual(gread(h), { theme: "dark", telemetry: { enabled: false, keep: 1 } });
  const f = home();
  assert.equal(await connectGemini(URL_, KEY, { home: f, out: () => {} }), 0);
  assert.equal(undoGemini({ home: f, out: () => {} }), 0);
  assert.equal(existsSync(geminiPath(f)), false);
});

test("codex: appends a marked block, records it, and undo removes exactly that", async () => {
  const h = home();
  const original = 'model = "gpt-5"\r\n\r\n[profiles.fast]\r\nmodel = "x"\r\n';
  cseed(h, original);
  const s = sink();
  assert.equal(await connectCodex(URL_, KEY, { home: h, out: s.out }), 0);
  const text = readFileSync(codexPath(h), "utf8");
  assert.ok(text.startsWith(original) && text.includes(CODEX_BEGIN) && text.includes("[otel]"));
  assert.ok(text.includes(`endpoint = "${URL_}/v1/otlp/v1/logs"`) && text.includes(`"x-api-key" = "${KEY}"`));
  assert.ok(!s.lines.join("\n").includes(KEY) && s.lines.includes(CODEX_PREVIEW));
  assert.equal(JSON.parse(readFileSync(codexRecordPath(h), "utf8")).appended, text.slice(original.length));
  assert.equal(undoCodex({ home: h, out: () => {} }), 0);
  assert.equal(readFileSync(codexPath(h), "utf8"), original);
  assert.equal(existsSync(codexRecordPath(h)), false);
});

test("codex: refuses when an otel table exists, deletes a file it created, leaves an edited block alone", async () => {
  for (const existing of ['[otel]\nexporter = "none"\n', 'a = 1\n[otel.exporter]\nx = 1\n', 'otel = { exporter = "none" }\n']) {
    const h = home();
    cseed(h, existing);
    const s = sink();
    assert.equal(await connectCodex(URL_, KEY, { home: h, out: s.out }), 1);
    assert.equal(readFileSync(codexPath(h), "utf8"), existing);
    assert.ok(s.lines.join("\n").includes("otlp-http") && !s.lines.join("\n").includes(KEY));
  }
  const h = home();
  assert.equal(await connectCodex(URL_, KEY, { home: h, dryRun: true, out: () => {} }), 0);
  assert.equal(existsSync(codexPath(h)), false);
  assert.equal(await connectCodex(URL_, KEY, { home: h, out: () => {} }), 0);
  writeFileSync(codexPath(h), readFileSync(codexPath(h), "utf8").replace('"json"', '"binary"'));
  assert.equal(undoCodex({ home: h, out: () => {} }), 1);
  assert.ok(readFileSync(codexPath(h), "utf8").includes('"binary"'));
  writeFileSync(codexPath(h), readFileSync(codexPath(h), "utf8").replace('"binary"', '"json"'));
  assert.equal(undoCodex({ home: h, out: () => {} }), 0);
  assert.equal(existsSync(codexPath(h)), false);
});

test("main dispatches gemini-cli and codex with the same flags", async () => {
  const h = home();
  const env = { TOKENHERON_API_KEY: KEY, TOKENHERON_API_URL: URL_ };
  assert.equal(await main(["connect", "gemini-cli", "--dry-run"], { env, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(existsSync(geminiPath(h)), false);
  assert.equal(await main(["connect", "gemini-cli"], { env, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(await main(["connect", "gemini-cli", "--undo"], { env, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(await main(["connect", "codex"], { env: {}, home: h, out: () => {}, interactive: false }), 1);
  assert.equal(await main(["connect", "codex", "--api-key", KEY, "--api-url", URL_], { env: {}, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(await main(["connect", "codex", "--undo"], { env: {}, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(await main(["connect", "nope"], { env, home: h, out: () => {}, interactive: false }), 2);
});

test("capture-otlp: lines without secret headers, email blanked, protobuf kept raw", async () => {
  const dir = mkdtempSync(join(tmpdir(), "mcm-cap-"));
  const file = join(dir, "cap.jsonl");
  const server = makeServer(file);
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const port = server.address().port;
  const post = (path, body, headers) =>
    new Promise((resolve, reject) => {
      const req = request({ host: "127.0.0.1", port, path, method: "POST", headers }, (res) => {
        res.resume();
        res.on("end", () => resolve(res.statusCode));
      });
      req.on("error", reject);
      req.end(body);
    });
  try {
    const email = { resourceLogs: [{ resource: { attributes: [{ key: "user.email", value: { stringValue: "me@example.com" } }] } }] };
    assert.equal(await post("/v1/logs", gzipSync(JSON.stringify(email)), { "content-type": "application/json", "content-encoding": "gzip", "x-api-key": "SECRETVALUE", authorization: "Bearer SECRETVALUE" }), 200);
    assert.equal(await post("/v1/metrics", Buffer.from([1, 2, 3]), { "content-type": "application/x-protobuf" }), 200);
  } finally {
    await new Promise((r) => server.close(r));
  }
  const text = readFileSync(file, "utf8");
  assert.ok(!text.includes("SECRETVALUE") && !text.includes("me@example.com") && !text.includes("x-api-key"));
  const [a, b] = text.trim().split("\n").map((l) => JSON.parse(l));
  assert.deepEqual(a.decoded.resourceLogs[0].resource.attributes[0].value, { stringValue: "[removed]" });
  assert.equal(Buffer.from(b.body_base64, "base64").toString("hex"), "010203");
});
