import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { main } from "../src/cli.js";
import { joinMain } from "../src/join.js";
import { loginMain } from "../src/login.js";
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

// From docs/company_portal/07_glossary.md section 2 ("words we never show"), the ones that can appear in terminal text.
const BANNED = [
  /\bOTLP\b/i, /OpenTelemetry/i, /\bOTEL/, /fingerprint/i, /telemetry/i, /\bendpoint/i, /env(ironment)? var/i, /\bDSN\b/, /^(?!.*(wrangler|API_URL = )).*TOKENHERON_API_(KEY|URL)/,
  /\bJSON\b/i, /stack trace/i, /\bpayload/i, /\bschema\b/i, /\bSDK\b/, /\bsnippet/i, /\bwebhook/i, /capture-otlp/, /--dry-run/, /--api-url/, /--api-key/,
  /--force\b/, /--print\b/, /--send-text/, /--dev-vars/, /--dir\b/, /--entry\b/, /\btenant/i, /\bingest/i, /\bpipeline/i, /ETIMEDOUT|ECONN|ENOTFOUND|EADDRINUSE/,
  /AbortError/, /^\s+at .*\(.*:\d+/, /\binit\b/, /\bdoctor\b/, /\bWorker\b/, /backup suffix/i,
];
const MAX_WORDS = 25;

const sink = () => { const lines = []; return { lines, out: (l) => String(l).split("\n").forEach((x) => lines.push(x)) }; };
const check = (name, lines) => {
  assert.ok(lines.length > 0, `${name} printed nothing`);
  for (const raw of lines) {
    const line = raw.replace(/\S*[\\/]\S*/g, "PATH").replace(/[\w.-]+\.(json|toml|jsonl)\b/g, "FILE"); // a file name the person must open is allowed
    if (!line.startsWith("Technical detail")) for (const re of BANNED) assert.ok(!re.test(line), `${name}: banned ${re} in: ${line}`);
    assert.ok(line.trim().split(/\s+/).filter(Boolean).length <= MAX_WORDS, `${name}: line over ${MAX_WORDS} words: ${line}`);
  }
};
const home = (...dirs) => { const h = mkdtempSync(join(tmpdir(), "th-plain-")); for (const d of dirs) mkdirSync(join(h, d), { recursive: true }); return h; };
const KEY = "th_live_ABCDEFGH12345678abcdefgh";
const run = async (argv, extra = {}) => { const s = sink(); const code = await main(argv, { env: {}, home: home(".claude"), interactive: false, out: s.out, cwd: home(), ...extra }); return { code, lines: s.lines }; };

test("the banned-word check itself catches a bad line and a long line", () => {
  assert.throws(() => check("x", ["Sets OTEL_EXPORTER_OTLP_ENDPOINT"]));
  assert.throws(() => check("x", [Array(30).fill("word").join(" ")]));
  assert.throws(() => check("x", []));
});

test("--help for every command is plain, has an example, and is short-lined", async () => {
  for (const c of ["join", "connect", "check", "login", "run", "undo", "add-to-app", "sample-usage"]) {
    const r = await run([c, "--help"]);
    check(`${c} --help`, r.lines);
    assert.ok(r.lines.join("\n").includes("Example:"), `${c} has an example`);
  }
  check("main --help", (await run(["--help"])).lines);
  check("no command", (await run([])).lines);
  check("unknown command", (await run(["frobnicate"])).lines);
});

test("old command names and flag names still work (hidden aliases)", async () => {
  const h = home(".claude");
  const a = await run(["connect", "claude-code", "--dry-run", "--api-key", KEY, "--api-url", "http://127.0.0.1:1"], { home: h });
  assert.equal(a.code, 0);
  check("connect --dry-run", a.lines);
  assert.equal((await run(["doctor"], { home: h })).code, 1);
  assert.equal((await run(["init", "--print", "--dir", h], { home: h, cwd: h })).code, 1);
});

test("connect, for each tool: preview, written, already connected, undo, errors", async () => {
  for (const tool of ["claude-code", "gemini-cli", "codex"]) {
    const h = home();
    const base = ["connect", tool, "--key", KEY, "--address", "http://127.0.0.1:1"];
    check(`connect ${tool} look-only`, (await run([...base, "--look-only"], { home: h })).lines);
    const done = await run([...base, "--yes"], { home: h });
    check(`connect ${tool}`, done.lines);
    assert.ok(!done.lines.join("\n").includes(KEY));
    check(`connect ${tool} again`, (await run([...base, "--yes"], { home: h })).lines);
    check(`undo ${tool}`, (await run(["undo", tool, "--yes"], { home: h })).lines);
    check(`undo ${tool} twice`, (await run(["undo", tool, "--yes"], { home: h })).lines);
  }
  const noKey = await run(["connect", "claude-code"]);
  assert.equal(noKey.code, 1);
  check("connect without key", noKey.lines);
  const h = home(".claude");
  writeFileSync(join(h, ".claude", "settings.json"), "{ nope");
  check("damaged settings", (await run(["connect", "claude-code", "--key", KEY, "--yes"], { home: h })).lines);
  const h2 = home(".claude");
  writeFileSync(join(h2, ".claude", "settings.json"), JSON.stringify({ env: { OTEL_EXPORTER_OTLP_ENDPOINT: "http://elsewhere" } }));
  check("settings point elsewhere", (await run(["connect", "claude-code", "--key", KEY], { home: h2 })).lines);
});

test("check, login and add-to-app print plain words", async () => {
  const h = home();
  check("check without settings", (await run(["check"], { home: h })).lines);
  const l1 = sink();
  await loginMain({ apiUrl: "https://dash.example.com", home: h, out: l1.out, env: {}, askKey: async () => "short" });
  check("login bad key", l1.lines);
  const l2 = sink();
  await loginMain({ home: h, out: l2.out, env: {}, askKey: async () => KEY });
  check("login without address", l2.lines);
  const l3 = sink();
  await loginMain({ apiUrl: "https://dash.example.com", home: h, out: l3.out, env: {}, askKey: async () => KEY });
  check("login saved", l3.lines);
  const l4 = sink();
  await loginMain({ home: h, out: l4.out, env: {}, doUndo: true });
  check("login undo", l4.lines);
  const d = home();
  check("add-to-app in an empty folder", (await run(["add-to-app", "--folder", d])).lines);
  mkdirSync(join(d, "src"));
  writeFileSync(join(d, "wrangler.toml"), 'name = "w"\nmain = "src/index.js"\n');
  writeFileSync(join(d, "src", "index.js"), "export default { fetch() {} };\n");
  check("add-to-app preview", (await run(["add-to-app", "--folder", d, "--look-only"])).lines);
  check("add-to-app asks", (await run(["add-to-app", "--folder", d])).lines);
  check("add-to-app done", (await run(["add-to-app", "--folder", d, "--yes"])).lines);
  check("add-to-app undo", (await run(["add-to-app", "--folder", d, "--undo"])).lines);
  const l5 = sink();
  await loginMain({ devVars: true, dir: home(), out: l5.out, env: {}, askKey: async () => KEY });
  check("login for-worker without app", l5.lines);
});

test("check against a live dashboard and an unreachable one", async () => {
  const server = createServer((req, res) => res.writeHead(req.url === "/healthz" ? 200 : 401).end("[]"));
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const addr = `http://127.0.0.1:${server.address().port}`;
  check("check wrong key", (await run(["check", "--address", addr, "--key", KEY])).lines);
  await new Promise((r) => { server.closeAllConnections?.(); server.close(r); });
  const down = await run(["check", "--address", addr, "--key", KEY]);
  assert.equal(down.code, 1);
  check("check unreachable", down.lines);
});

test("join, every path, in plain words", async () => {
  let mode = "ok";
  const server = createServer((req, res) => {
    const send = (c, d) => res.writeHead(c, { "content-type": "application/json" }).end(JSON.stringify(d));
    req.resume();
    req.on("end", () => {
      if (mode !== "ok") return send(410, { error: mode });
      send(200, req.url.endsWith("check") ? { company_name: "Acme Studio", made_by_name: "Priya", for_name: "Ana", min_group: 5 } : { person_name: "Ana", email: "ana@acme.com", project_key: KEY });
    });
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  const address = `http://127.0.0.1:${server.address().port}`;
  const go = async (extra = {}) => { const s = sink(); await joinMain({ code: "ACME-4F7K-92QX", home: home(".claude", ".gemini", ".codex"), cwd: home(), out: s.out, address, env: {}, ...extra }); return s.lines; };
  check("join", await go({ yes: true }));
  check("join asked", await go({ ask: async (q) => !q.startsWith("Show") }));
  check("join declined", await go({ ask: async () => false }));
  check("join look-only", await go({ lookOnly: true }));
  check("join nobody to ask", await go());
  check("join no tools", await go({ yes: true, home: home() }));
  for (const m of ["invalid", "used", "expired"]) { mode = m; check(`join ${m}`, await go({ yes: true })); }
  await new Promise((r) => { server.closeAllConnections?.(); server.close(r); });
  check("join server down", await go({ yes: true }));
  check("join server down details", await go({ yes: true, details: true }));
  const none = sink();
  await joinMain({ code: "", home: home(), out: none.out });
  check("join no code", none.lines);
});

test("sample-usage reports a busy port in plain words", async () => {
  const busy = createServer();
  await new Promise((r) => busy.listen(0, "127.0.0.1", r));
  const r = await run(["sample-usage", "--port", String(busy.address().port)]);
  busy.close();
  assert.equal(r.code, 1);
  check("sample-usage", r.lines);
  assert.ok(r.lines.join("\n").includes("Next: npx tokenheron sample-usage --port"));
});
