import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { main } from "../src/cli.js";
import { wrapWorker } from "../src/edge.js";
import { BACKUP_SUFFIX, RECORD_NAME, WRAPPER_NAME, addVarJson, addVarToml, cleanApiUrl, doctorMain, initMain, plan } from "../src/init.js";
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const dir = () => mkdtempSync(join(tmpdir(), "th-init-"));
const sink = () => { const lines = []; return { lines, out: (l) => lines.push(l) }; };
const run = async (argv, d, extra = {}) => { const s = sink(); const code = await main([...argv, "--folder", d], { interactive: false, out: s.out, home: d, env: {}, ...extra }); return { code, text: s.lines.join("\n") }; };
const TOML = 'name = "w"\nmain = "src/index.js"\n\n[vars]\nA = "1"\n';
const worker = (d, source, { main_ = "src/index.js", config = TOML, where = "" } = {}) => {
  const root = join(d, where);
  mkdirSync(join(root, "src"), { recursive: true });
  writeFileSync(join(root, "wrangler.toml"), config.replace("src/index.js", main_));
  writeFileSync(join(root, main_), source);
  return { root, file: join(root, main_), config: join(root, "wrangler.toml") };
};
// the exact shape that defeated line-by-line editing: two parameters, an arrow, a scheduled arrow
const WEATHER = 'import { handle } from "./h.js";\nexport default {\n  fetch: (request, env) => handle(request, env),\n  scheduled: (event, env, ctx) => ctx.waitUntil(sendDueReminders(env)),\n};\n';

test("--print shows what would change and changes nothing", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  const r = await run(["init", "--look-only"], d);
  assert.equal(r.code, 0);
  assert.match(r.text, /Your own code stays as it is/);
  assert.match(r.text, /new file tokenheron\.worker\.js/);
  assert.match(r.text, /import \{ wrapWorker \} from "tokenheron\/edge";/);
  assert.match(r.text, /main = "tokenheron\.worker\.js"/);
  assert.match(r.text, /Nothing was changed/);
  assert.equal(readFileSync(w.config, "utf8"), TOML);
  assert.equal(existsSync(join(w.root, WRAPPER_NAME)), false);
});

test("without --yes and with nobody to ask, nothing is changed", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  const r = await run(["init"], d);
  assert.equal(r.code, 0);
  assert.match(r.text, /Nothing was changed/);
  assert.equal(readFileSync(w.config, "utf8"), TOML);
});

test("--yes creates the wrapper, points main at it, never touches the user's own code, and --undo puts everything back", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 0);
  assert.equal(readFileSync(join(w.root, WRAPPER_NAME), "utf8").includes('import worker from "./src/index.js";'), true);
  assert.match(readFileSync(join(w.root, WRAPPER_NAME), "utf8"), /export default wrapWorker\(worker\);/);
  assert.equal(readFileSync(w.config, "utf8"), TOML.replace('main = "src/index.js"', 'main = "tokenheron.worker.js"'));
  assert.equal(readFileSync(w.file, "utf8"), WEATHER, "the user's own code is byte-for-byte unchanged");
  assert.equal(readFileSync(w.config + BACKUP_SUFFIX, "utf8"), TOML);
  assert.ok(existsSync(join(w.root, RECORD_NAME)));
  assert.match(r.text, /wrangler secret put TOKENHERON_API_KEY/);
  const u = await run(["init", "--undo"], d);
  assert.equal(u.code, 0);
  assert.equal(readFileSync(w.config, "utf8"), TOML);
  assert.equal(existsSync(join(w.root, WRAPPER_NAME)), false);
  assert.equal(existsSync(w.config + BACKUP_SUFFIX), false);
  assert.equal(existsSync(join(w.root, RECORD_NAME)), false);
  assert.equal(readFileSync(w.file, "utf8"), WEATHER);
});

test("any module Worker shape works, because nothing about its shape is read: arrow, method, two arguments, TypeScript, a framework app, a class instance", () => {
  const shapes = [
    WEATHER,
    'export default {\n  async fetch(request, env, ctx) { return new Response("x"); },\n};\n',
    'export default {\n  async fetch(request: Request, env: Env): Promise<Response> { return new Response("x"); },\n} satisfies ExportedHandler<Env>;\n',
    'import { Hono } from "hono";\nconst app = new Hono();\napp.get("/", (c) => c.text("hi"));\nexport default app;\n',
    'class W { fetch(request, env) { return new Response("x"); } }\nexport default new W();\n',
    'export class Room {}\nexport default { fetch: () => new Response("x") };\n',
  ];
  for (const source of shapes) {
    const d = dir();
    const w = worker(d, source, { main_: "src/index.ts" });
    const p = plan(d);
    assert.equal(p.ok, true, source);
    assert.equal(p.changes.length, 2);
    assert.match(p.changes[0].after, /import worker from "\.\/src\/index\.ts";/);
    assert.match(p.changes[0].after, /export \* from "\.\/src\/index\.ts";/, "named exports such as Durable Objects stay exported");
    assert.equal(readFileSync(w.file, "utf8"), source, "reading the plan never touches the user's code");
  }
});

test("a Worker in a sub-folder is found without being told where it is, and --undo finds it again from the top folder", async () => {
  const d = dir();
  writeFileSync(join(d, "package.json"), JSON.stringify({ name: "journal" }));
  const w = worker(d, WEATHER, { where: "worker" });
  mkdirSync(join(d, "frontend", "src"), { recursive: true });
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 0);
  assert.match(r.text, /Cloudflare app \(in worker\)/);
  assert.ok(existsSync(join(w.root, WRAPPER_NAME)));
  assert.match(readFileSync(w.config, "utf8"), /main = "tokenheron\.worker\.js"/);
  const u = await run(["init", "--undo"], d);
  assert.equal(u.code, 0);
  assert.equal(readFileSync(w.config, "utf8"), TOML);
});

test("two Workers: it lists them and will not guess", async () => {
  const d = dir();
  worker(d, WEATHER, { where: "api" });
  worker(d, WEATHER, { where: "admin" });
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 1);
  assert.match(r.text, /found 2 apps/);
  assert.match(r.text, /api/);
  assert.match(r.text, /admin/);
  assert.match(r.text, /--folder/);
});

test("wrangler.json and wrangler.jsonc are understood too", async () => {
  for (const name of ["wrangler.json", "wrangler.jsonc"]) {
    const d = dir();
    mkdirSync(join(d, "src"));
    writeFileSync(join(d, name), '{\n  "name": "w",\n  "main": "src/worker.js"\n}\n');
    writeFileSync(join(d, "src", "worker.js"), WEATHER);
    const r = await run(["init", "--yes"], d);
    assert.equal(r.code, 0, name);
    assert.match(readFileSync(join(d, name), "utf8"), /"main": "tokenheron\.worker\.js"/);
    assert.match(readFileSync(join(d, WRAPPER_NAME), "utf8"), /from "\.\/src\/worker\.js"/);
  }
});

test("the cases that cannot be wrapped are left alone with a plain reason and the manual lines", async () => {
  const cases = {
    "the older addEventListener style": { source: 'addEventListener("fetch", (event) => { event.respondWith(new Response("x")); });\n' },
    "a main line per environment": { source: WEATHER, config: 'name = "w"\nmain = "src/index.js"\n[env.staging]\nmain = "src/index.js"\n' },
    "a missing main file": { source: WEATHER, config: 'name = "w"\nmain = "src/missing.js"\n', missing: true },
  };
  for (const [name, c] of Object.entries(cases)) {
    const d = dir();
    const w = worker(d, c.source, { config: c.config || TOML });
    if (c.missing) writeFileSync(w.config, c.config);
    const before = readFileSync(w.config, "utf8");
    const r = await run(["init", "--yes"], d);
    assert.equal(r.code, 1, name);
    assert.match(r.text, /We did not change anything/, name);
    assert.match(r.text, /wrapWorker/, name);
    assert.equal(readFileSync(w.config, "utf8"), before, name);
    assert.equal(existsSync(join(w.root, WRAPPER_NAME)), false, name);
  }
});

test("already set up says so and changes nothing; a foreign file with the wrapper's name is never overwritten", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  await run(["init", "--yes"], d);
  const again = await run(["init", "--yes"], d);
  assert.equal(again.code, 0);
  assert.match(again.text, /already starts through tokenheron\.worker\.js/);
  const e = dir();
  const w2 = worker(e, WEATHER);
  writeFileSync(join(w2.root, WRAPPER_NAME), "// mine\n");
  const r = await run(["init", "--yes"], e);
  assert.equal(r.code, 1);
  assert.match(r.text, /we did not make it/);
  assert.equal(readFileSync(join(w2.root, WRAPPER_NAME), "utf8"), "// mine\n");
  assert.equal(readFileSync(w2.config, "utf8"), TOML);
});

test("--undo will not overwrite edits made after init unless --force is given", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  await run(["init", "--yes"], d);
  writeFileSync(w.config, readFileSync(w.config, "utf8") + "# my later edit\n");
  let u = await run(["init", "--undo"], d);
  assert.equal(u.code, 1);
  assert.match(u.text, /You edited wrangler\.toml|You edited tokenheron\.worker\.js/);
  assert.match(readFileSync(w.config, "utf8"), /my later edit/);
  u = await run(["init", "--undo", "--replace"], d);
  assert.equal(u.code, 0);
  assert.equal(readFileSync(w.config, "utf8"), TOML);
});

test("nothing to undo and an empty folder are explained, not crashed", async () => {
  const d = dir();
  assert.match((await run(["init", "--undo"], d)).text, /Nothing to undo/);
  const r = await run(["init", "--look-only"], d);
  assert.equal(r.code, 1);
  assert.match(r.text, /python -m tokenheron add-to-app/);
});

test("a plain ES-module Node app gets the one import; the shebang and Windows line endings are kept", async () => {
  const d = dir();
  writeFileSync(join(d, "package.json"), JSON.stringify({ name: "n", type: "module", main: "server.js" }));
  writeFileSync(join(d, "server.js"), '#!/usr/bin/env node\r\nimport http from "node:http";\r\nhttp.createServer().listen(3000);\r\n');
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 0);
  assert.equal(readFileSync(join(d, "server.js"), "utf8"), '#!/usr/bin/env node\r\nimport "tokenheron/register";\r\nimport http from "node:http";\r\nhttp.createServer().listen(3000);\r\n');
  assert.match(r.text, /npx tokenheron login/);
});

test("a CommonJS Node app is started through the package by changing its start script, not its code", async () => {
  const d = dir();
  const pkg = '{\n  "name": "n",\n  "main": "app.js",\n  "scripts": {\n    "start": "node app.js"\n  }\n}\n';
  writeFileSync(join(d, "package.json"), pkg);
  writeFileSync(join(d, "app.js"), 'const http = require("http");\n');
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 0);
  assert.match(readFileSync(join(d, "package.json"), "utf8"), /"start": "node --import tokenheron\/register app\.js"/);
  assert.equal(readFileSync(join(d, "app.js"), "utf8"), 'const http = require("http");\n', "the app's own code is untouched");
  assert.equal(readFileSync(join(d, "package.json") + BACKUP_SUFFIX, "utf8"), pkg);
  const u = await run(["init", "--undo"], d);
  assert.equal(u.code, 0);
  assert.equal(readFileSync(join(d, "package.json"), "utf8"), pkg);
});

test("a CommonJS app with no plain start script is left alone and told the launcher command", async () => {
  const d = dir();
  writeFileSync(join(d, "package.json"), JSON.stringify({ name: "n", main: "app.js", scripts: { start: "nodemon app.js" } }));
  writeFileSync(join(d, "app.js"), 'const http = require("http");\n');
  const r = await run(["init", "--yes"], d);
  assert.equal(r.code, 1);
  assert.match(r.text, /npx tokenheron run app\.js/);
  assert.equal(readFileSync(join(d, "app.js"), "utf8"), 'const http = require("http");\n');
});

test("init never writes a project key anywhere", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  await run(["init", "--yes", "--api-key", "th_live_SECRETSECRET1234"], d);
  for (const f of [join(w.root, WRAPPER_NAME), w.config, w.config + BACKUP_SUFFIX, join(w.root, RECORD_NAME)]) assert.ok(!readFileSync(f, "utf8").includes("SECRETSECRET"), f);
});

// ---- the wrapper itself ----
test("wrapWorker hands every handler the same arguments and returns the same result, and keeps the Worker's other properties", async () => {
  const seen = [];
  const original = {
    name: "journal",
    fetch: (request, env) => { seen.push(["fetch", request, env]); return "response"; },
    scheduled: async (event, env, ctx) => { seen.push(["scheduled", event, env, ctx]); return "done"; },
  };
  const w = wrapWorker(original);
  const env = {}, ctx = { waitUntil() {} };
  assert.equal(await w.fetch("req", env, ctx), "response");
  assert.equal(await w.scheduled("ev", env, ctx), "done");
  assert.deepEqual(seen[0], ["fetch", "req", env]);
  assert.deepEqual(seen[1], ["scheduled", "ev", env, ctx]);
  assert.equal(w.name, "journal");
  assert.notEqual(w, original, "a new plain object, so the original is untouched");
  assert.equal(Object.getPrototypeOf(w), Object.prototype);
});

test("wrapWorker keeps `this` for class-based and framework workers, and passes a non-object through unchanged", () => {
  class W { constructor() { this.n = 7; } fetch() { return this.n; } }
  const w = wrapWorker(new W());
  assert.equal(w.fetch({}, {}, {}), 7);
  const f = () => 1;
  assert.equal(wrapWorker(f), f);
  assert.equal(wrapWorker(null), null);
});

test("wrapWorker never lets TokenHeron stop the Worker: a missing env or ctx still reaches the handler", async () => {
  const w = wrapWorker({ fetch: () => "ok", queue: () => "q" });
  assert.equal(w.fetch(undefined, undefined, undefined), "ok");
  assert.equal(w.queue(undefined, null, null), "q");
});

const response = (status) => ({ ok: status >= 200 && status < 300, status });
test("doctor: settings present, dashboard reachable, key accepted", async () => {
  const s = sink();
  const calls = [];
  const fetchImpl = async (url, init) => { calls.push({ url, auth: init.headers?.Authorization }); return response(200); };
  const code = await doctorMain({ cfg: { apiUrl: "https://d.example/", apiKey: "k1" }, fetchImpl, out: s.out });
  assert.equal(code, 0);
  assert.deepEqual(calls.map((c) => c.url), ["https://d.example/healthz", "https://d.example/v1/jobs"]);
  assert.equal(calls[1].auth, "Bearer k1");
  assert.ok(!s.lines.join("\n").includes("k1"), "the key is never printed");
});

test("doctor: a missing key, a rejected key and an unreachable dashboard each get a plain message", async () => {
  let s = sink();
  assert.equal(await doctorMain({ cfg: { apiUrl: "https://d.example" }, fetchImpl: async () => response(200), out: s.out }), 1);
  assert.match(s.lines.join("\n"), /no project key saved/);
  s = sink();
  const fetchImpl = async (url) => (url.endsWith("/healthz") ? response(200) : response(401));
  assert.equal(await doctorMain({ cfg: { apiUrl: "https://d.example", apiKey: "bad" }, fetchImpl, out: s.out }), 1);
  assert.match(s.lines.join("\n"), /does not accept this key/);
  s = sink();
  assert.equal(await doctorMain({ cfg: { apiUrl: "https://d.example", apiKey: "k" }, fetchImpl: async () => { throw new Error("getaddrinfo ENOTFOUND"); }, out: s.out }), 1);
  assert.match(s.lines.join("\n"), /could not reach/);
  s = sink();
  assert.equal(await doctorMain({ cfg: {}, fetchImpl: async () => response(200), out: s.out }), 1);
  assert.match(s.lines.join("\n"), /no dashboard address saved/);
});

// ---- the dashboard address ----
const URL_ = "https://dash.example.com";

test("with an address, the same preview also adds it under [vars], leaves the staging variables alone, and --undo removes it", async () => {
  const d = dir();
  const toml = 'name = "w"\nmain = "src/index.js"\n\n[vars]\n# sites\nALLOWED_ORIGINS = "x"\n\n[env.staging.vars]\nALLOWED_ORIGINS = "y"\n';
  const w = worker(d, WEATHER, { config: toml });
  const printed = await run(["init", "--look-only", "--api-url", URL_], d);
  assert.match(printed.text, /\+ line \d+: TOKENHERON_API_URL = "https:\/\/dash\.example\.com"/);
  assert.match(printed.text, /Last step: save your project key/);
  assert.match(printed.text, /wrangler secret put TOKENHERON_API_KEY/);
  assert.equal(readFileSync(w.config, "utf8"), toml, "--print changes nothing");
  await run(["init", "--yes", "--api-url", URL_], d);
  const after = readFileSync(w.config, "utf8");
  assert.equal(after, 'name = "w"\nmain = "tokenheron.worker.js"\n\n[vars]\nTOKENHERON_API_URL = "https://dash.example.com"\n# sites\nALLOWED_ORIGINS = "x"\n\n[env.staging.vars]\nALLOWED_ORIGINS = "y"\n');
  assert.equal(after.match(/TOKENHERON_API_URL/g).length, 1, "only the main [vars], never the staging copy");
  await run(["init", "--undo"], d);
  assert.equal(readFileSync(w.config, "utf8"), toml);
});

test("the address comes from --api-url, from the environment, or from a question in a terminal; Enter skips it", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  const lines = [];
  const asked = [];
  const code = await initMain({ dir: d, yes: true, out: (l) => lines.push(l), askText: async (q) => { asked.push(q); return "dash.example.com"; } });
  assert.equal(code, 1);
  assert.match(asked[0], /dashboard address/);
  assert.match(lines.join("\n"), /not a web address we can use/, "a typed address without https is refused, never guessed");
  assert.equal(readFileSync(w.config, "utf8"), TOML, "a bad address stops everything: nothing is half-applied");
  assert.equal(existsSync(join(w.root, WRAPPER_NAME)), false);
  await initMain({ dir: d, yes: true, out: () => {}, askText: async () => "  https://dash.example.com/  " });
  assert.match(readFileSync(w.config, "utf8"), /\[vars\]\nTOKENHERON_API_URL = "https:\/\/dash\.example\.com"/);
  const e = dir();
  const w2 = worker(e, WEATHER);
  await run(["init", "--yes"], e, { env: { TOKENHERON_API_URL: URL_ } });
  assert.match(readFileSync(w2.config, "utf8"), /TOKENHERON_API_URL = "https:\/\/dash\.example\.com"/);
  const f = dir();
  const w3 = worker(f, WEATHER);
  await initMain({ dir: f, yes: true, out: () => {}, askText: async () => "" });
  assert.ok(!readFileSync(w3.config, "utf8").includes("TOKENHERON_API_URL"), "Enter skips it");
});

test("a file with no [vars] gets one; an address that is already there is left alone", () => {
  assert.equal(addVarToml('name = "w"\nmain = "a.js"\n', URL_), 'name = "w"\nmain = "a.js"\n\n[vars]\nTOKENHERON_API_URL = "https://dash.example.com"\n');
  assert.equal(addVarToml('[vars]\nTOKENHERON_API_URL = "https://old.example.com"\n', URL_), null);
  assert.equal(addVarToml('a = 1\r\n[vars]\r\nB = "x"\r\n', URL_), 'a = 1\r\n[vars]\r\nTOKENHERON_API_URL = "https://dash.example.com"\r\nB = "x"\r\n');
});

test("wrangler.json gets the address too, with or without an existing vars block, and a file with comments is left for you", async () => {
  assert.deepEqual(JSON.parse(addVarJson('{ "name": "w", "main": "a.js" }', URL_)), { name: "w", main: "a.js", vars: { TOKENHERON_API_URL: URL_ } });
  assert.deepEqual(JSON.parse(addVarJson('{ "name": "w", "vars": { "A": "1" } }', URL_)).vars, { TOKENHERON_API_URL: URL_, A: "1" });
  assert.deepEqual(JSON.parse(addVarJson('{ "name": "w", "vars": {} }', URL_)).vars, { TOKENHERON_API_URL: URL_ });
  assert.equal(addVarJson('{ // a comment\n "name": "w" }', URL_), null);
  const d = dir();
  mkdirSync(join(d, "src"));
  writeFileSync(join(d, "wrangler.jsonc"), '{\n  // my worker\n  "name": "w",\n  "main": "src/worker.js"\n}\n');
  writeFileSync(join(d, "src", "worker.js"), WEATHER);
  const r = await run(["init", "--yes", "--api-url", URL_], d);
  assert.equal(r.code, 0);
  assert.match(r.text, /could not add your dashboard address .* safely/);
  assert.match(r.text, /TOKENHERON_API_URL = "https:\/\/dash\.example\.com"/);
  assert.match(readFileSync(join(d, "wrangler.jsonc"), "utf8"), /"main": "tokenheron\.worker\.js"/);
});

test("only a real address is accepted: https, or http for this computer", () => {
  assert.equal(cleanApiUrl("https://dash.example.com/"), URL_);
  assert.equal(cleanApiUrl("http://localhost:8000"), "http://localhost:8000");
  assert.equal(cleanApiUrl("http://127.0.0.1:8000"), "http://127.0.0.1:8000");
  for (const bad of ["http://dash.example.com", "dash.example.com", "javascript:alert(1)", "https://a b.com", 'https://x.com"; drop', "", null, undefined]) assert.equal(cleanApiUrl(bad), null, String(bad));
});

test("running init again later with an address explains how to add it, and never half-edits", async () => {
  const d = dir();
  const w = worker(d, WEATHER);
  await run(["init", "--yes"], d);
  const again = await run(["init", "--yes", "--api-url", URL_], d);
  assert.equal(again.code, 0);
  assert.match(again.text, /already starts through tokenheron\.worker\.js/);
  assert.match(again.text, /npx tokenheron undo/);
  assert.ok(!readFileSync(w.config, "utf8").includes("TOKENHERON_API_URL"));
});
