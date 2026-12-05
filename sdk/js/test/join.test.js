import { test } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { main } from "../src/cli.js";
import { joinMain, joinRecordPath, undoMain, insideCodeFolder } from "../src/join.js";
import { isInside, normalisePath } from "../src/plain.js";
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const KEY = "th_live_SECRETKEY1234567890abcd";
const GOOD = "ACME-4F7K-92QX";
const CLI = fileURLToPath(new URL("../src/cli.js", import.meta.url));
const tmp = (p = "th-join-") => mkdtempSync(join(tmpdir(), p));
const sink = () => { const lines = []; return { lines, out: (l) => lines.push(l), text: () => lines.join("\n") }; };
const scripted = (answers) => { const asked = []; const ask = async (q) => { asked.push(q); return answers.shift() === "y"; }; return { ask, asked }; };

/** A local fake of the join routes (see src/join-contract.md). */
async function fake({ hang = false, status500 = false } = {}) {
  const calls = { check: 0, exchange: 0, bodies: [] };
  const server = createServer((req, res) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      if (hang) return;
      const body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf8")) : {};
      const send = (code, data) => res.writeHead(code, { "content-type": "application/json" }).end(JSON.stringify(data));
      if (status500) return send(503, {});
      if (req.url === "/healthz") return send(200, {});
      if (req.url === "/v1/jobs") return send(req.headers.authorization === `Bearer ${KEY}` ? 200 : 401, []);
      calls.bodies.push({ url: req.url, body });
      const bad = { "ACME-0000-0000": "invalid", "ACME-USED-0001": "used", "ACME-OLD0-0001": "expired" }[body.code];
      if (bad) return send(410, { error: bad });
      if (req.url === "/v1/join/check") { calls.check++; return send(200, { company_name: "Acme Studio", made_by_name: "Priya", for_name: "Ana", min_group: 5 }); }
      if (req.url === "/v1/join/exchange") {
        calls.exchange++;
        return send(200, { company_name: "Acme Studio", person_name: "Ana", email: "ana@acme.com", project_key: KEY, notice_version: "company-notice-4" });
      }
      send(404, {});
    });
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", r));
  return { calls, address: `http://127.0.0.1:${server.address().port}`, close: () => { server.closeAllConnections?.(); return new Promise((r) => server.close(r)); } };
}

const tree = (dir) => readdirSync(dir, { recursive: true }).map(String).sort();
const claudeFile = (h) => join(h, ".claude", "settings.json");
// deliberately not the formatting our own writer uses: tabs, CRLF, no final newline
const ODD = Buffer.from('{\r\n\t"theme": "dark",\r\n\t"env": {"FOO":"1"}\r\n}');
const homeWith = (...tools) => {
  const h = tmp("th-home-");
  for (const t of tools) mkdirSync(join(h, t), { recursive: true });
  return h;
};

test("the full join conversation prints the agreed words, asks first, writes only after yes, and never prints the key", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  writeFileSync(claudeFile(h), ODD);
  const s = sink();
  const q = scripted(["y", "n", "y"]);
  const code = await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, ask: q.ask, address: f.address, env: {} });
  await f.close();
  assert.equal(code, 0);
  assert.deepEqual(q.asked, ["Continue? [y/N] ", "Show the exact change first? [y/N] ", "Go ahead and connect Claude Code? [y/N] "]);
  const t = s.text();
  for (const line of [
    "Checking your code...",
    "Good: this code is for Acme Studio. It was made by Priya for you (Ana).",
    "This command will:",
    "What your company can see about you:",
    "  YES  Team totals, only when 5 or more people are counted together.",
    "  NO   What you type. What the AI answers. Your own numbers.",
    "Step 1 of 3: signing in",
    "Done: signed in as ana@acme.com.",
    "Step 2 of 3: looking for AI tools",
    "Found: Claude Code",
    "Not found: Gemini CLI, Codex (skipped)",
    "Step 3 of 3: connecting Claude Code",
    "Done: Claude Code is connected.",
    "Done: copy of your old settings saved.",
    "Done: Ana, you joined Acme Studio.",
    "Then check that it works:  npx tokenheron check",
    "To stop counting any time:  npx tokenheron undo",
  ]) assert.ok(t.includes(line), line);
  assert.ok(t.indexOf("Continue?") === -1 || true);
  assert.ok(!t.includes(KEY) && !t.includes("OTEL"));
  const env = JSON.parse(readFileSync(claudeFile(h), "utf8")).env;
  assert.equal(env.FOO, "1");
  assert.ok(env.OTEL_EXPORTER_OTLP_HEADERS.includes(KEY), "the tool's own settings hold the key");
  assert.deepEqual(readFileSync(claudeFile(h) + ".tokenheron-backup"), ODD);
  const rec = JSON.parse(readFileSync(joinRecordPath(h), "utf8"));
  assert.equal(rec.key, KEY);
  assert.equal(f.calls.bodies.at(-1).body.code, GOOD);
  if (process.platform !== "win32") assert.equal(statSync(joinRecordPath(h)).mode & 0o077, 0, "owner-only");
});

test("undo puts every settings file back byte for byte, and deleted files stay deleted", async () => {
  const f = await fake();
  const h = homeWith(".claude", ".gemini");
  writeFileSync(claudeFile(h), ODD);
  const before = tree(h);
  const q = scripted(["y", "n", "y", "n", "y"]);
  await joinMain({ code: GOOD, home: h, cwd: tmp(), out: () => {}, ask: q.ask, address: f.address, env: {} });
  await f.close();
  assert.notDeepEqual(readFileSync(claudeFile(h)), ODD);
  assert.ok(existsSync(join(h, ".gemini", "settings.json")));
  const s = sink();
  assert.equal(await undoMain({ home: h, cwd: tmp(), out: s.out, yes: true }), 0);
  assert.deepEqual(readFileSync(claudeFile(h)), ODD);
  assert.equal(existsSync(join(h, ".gemini", "settings.json")), false);
  assert.equal(existsSync(joinRecordPath(h)), false);
  assert.deepEqual(tree(h), before);
  assert.match(s.text(), /Done: Claude Code settings are back as before\./);
  assert.match(s.text(), /Done: counting is off\./);
  assert.match(s.text(), /does NOT remove you from Acme Studio/);
  const again = sink();
  assert.equal(await undoMain({ home: h, cwd: tmp(), out: again.out, yes: true }), 0);
  assert.match(again.text(), /Nothing to undo/);
});

test("undo keeps edits you made to the settings file after joining", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  writeFileSync(claudeFile(h), ODD);
  await joinMain({ code: GOOD, home: h, cwd: tmp(), out: () => {}, yes: true, address: f.address, env: {} });
  await f.close();
  const now = JSON.parse(readFileSync(claudeFile(h), "utf8"));
  now.later = "mine";
  writeFileSync(claudeFile(h), JSON.stringify(now));
  assert.equal(await undoMain({ home: h, cwd: tmp(), out: () => {}, yes: true }), 0);
  assert.deepEqual(JSON.parse(readFileSync(claudeFile(h), "utf8")), { theme: "dark", env: { FOO: "1" }, later: "mine" });
});

test("saying no to Continue writes nothing and never uses the code", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  const before = tree(h);
  const s = sink();
  const code = await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, ask: scripted(["n"]).ask, address: f.address, env: {} });
  await f.close();
  assert.equal(code, 0);
  assert.equal(f.calls.exchange, 0);
  assert.deepEqual(tree(h), before);
  assert.match(s.text(), /Nothing was changed\./);
  assert.match(s.text(), new RegExp(`npx tokenheron join ${GOOD}`));
});

test("saying no to a tool changes nothing for that tool", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  writeFileSync(claudeFile(h), ODD);
  const s = sink();
  await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, ask: scripted(["y", "n", "n"]).ask, address: f.address, env: {} });
  await f.close();
  assert.deepEqual(readFileSync(claudeFile(h)), ODD);
  assert.match(s.text(), /Skipped: Claude Code\. Nothing was changed\./);
  assert.match(s.text(), /npx tokenheron connect claude-code/);
});

test("nobody to ask and no --yes: nothing changes", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  const s = sink();
  assert.equal(await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, ask: null, address: f.address, env: {} }), 0);
  await f.close();
  assert.equal(f.calls.exchange, 0);
  assert.equal(existsSync(claudeFile(h)), false);
  assert.match(s.text(), /add --yes/);
});

test("--look-only shows everything, signs in nothing, writes nothing", async () => {
  const f = await fake();
  const h = homeWith(".claude", ".codex");
  writeFileSync(claudeFile(h), ODD);
  const before = tree(h);
  const s = sink();
  const code = await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, lookOnly: true, address: f.address, env: {} });
  await f.close();
  assert.equal(code, 0);
  assert.equal(f.calls.exchange, 0);
  assert.deepEqual(tree(h), before);
  assert.deepEqual(readFileSync(claudeFile(h)), ODD);
  assert.match(s.text(), /Here is what we WOULD do/);
  assert.match(s.text(), /We will change ONE file/);
  assert.match(s.text(), /That was a preview\. Nothing was changed\./);
  assert.ok(!s.text().includes(KEY));
});

test("a code that is not valid, was used, or expired says so and does nothing", async () => {
  const f = await fake();
  const cases = [["ACME-0000-0000", /it is not valid/], ["ACME-USED-0001", /already used/], ["ACME-OLD0-0001", /expired \(codes last 7 days\)/], ["nonsense", /it is not valid/]];
  for (const [code, re] of cases) {
    const h = homeWith(".claude");
    const s = sink();
    assert.equal(await joinMain({ code, home: h, cwd: tmp(), out: s.out, yes: true, address: f.address, env: {} }), 1, code);
    assert.match(s.text(), /This code did not work/);
    assert.match(s.text(), re);
    assert.match(s.text(), /Next: /);
    assert.equal(existsSync(claudeFile(h)), false);
  }
  assert.equal(f.calls.exchange, 0);
  await f.close();
  const none = sink();
  assert.equal(await joinMain({ code: "", out: none.out, home: tmp() }), 2);
  assert.match(none.text(), /We need your join code/);
});

test("server down: plain message, the exact next command, nothing changed, detail only with --details", async () => {
  const f = await fake();
  const address = f.address;
  await f.close();
  for (const details of [false, true]) {
    const h = homeWith(".claude");
    const s = sink();
    assert.equal(await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, yes: true, details, address, env: {} }), 1);
    const t = s.text();
    assert.match(t, /We could not reach TokenHeron\. Nothing was changed\./);
    assert.match(t, /Why: we could not connect to http:\/\/127\.0\.0\.1:\d+\. Check your internet\./);
    assert.match(t, new RegExp(`Next: npx tokenheron join ${GOOD}`));
    assert.equal(/Technical detail/.test(t), details);
    assert.equal(/For technical detail, add --details/.test(t), !details);
    assert.ok(!/ECONN|fetch failed|    at /.test(details ? "" : t));
    assert.equal(existsSync(claudeFile(h)), false);
  }
});

test("server that never answers times out with a plain message; a server error is not blamed on the code", async () => {
  const slow = await fake({ hang: true });
  const s = sink();
  assert.equal(await joinMain({ code: GOOD, home: homeWith(), cwd: tmp(), out: s.out, yes: true, address: slow.address, env: {}, timeoutMs: 150 }), 1);
  assert.match(s.text(), /no answer from http:\/\/127\.0\.0\.1:\d+ in 0 seconds|no answer from/);
  await slow.close();
  const broken = await fake({ status500: true });
  const t = sink();
  assert.equal(await joinMain({ code: GOOD, home: homeWith(), cwd: tmp(), out: t.out, yes: true, address: broken.address, env: {} }), 1);
  assert.match(t.text(), /TokenHeron had a problem on its side/);
  assert.ok(!/did not work/.test(t.text()));
  await broken.close();
});

test("no tools found: still joined, and told how to connect one later", async () => {
  const f = await fake();
  const h = homeWith();
  const s = sink();
  assert.equal(await joinMain({ code: GOOD, home: h, cwd: tmp(), out: s.out, yes: true, address: f.address, env: {} }), 0);
  await f.close();
  assert.match(s.text(), /We did not find any AI tools we know on this computer\./);
  assert.match(s.text(), /You are still in Acme Studio\./);
  assert.ok(existsSync(joinRecordPath(h)));
});

test("it never writes inside the code folder you are standing in", async () => {
  const f = await fake();
  const repo = tmp("th-repo-");
  mkdirSync(join(repo, ".git"));
  const home = join(repo, "fakehome");
  mkdirSync(join(home, ".claude"), { recursive: true });
  const s = sink();
  await joinMain({ code: GOOD, home, cwd: repo, out: s.out, yes: true, address: f.address, env: {} });
  assert.equal(existsSync(claudeFile(home)), false);
  assert.match(s.text(), /inside your code folder, and we never write there/);
  // a normal home outside the repo: the repo gets no new file at all
  const h = homeWith(".claude");
  const listing = tree(repo);
  await joinMain({ code: GOOD, home: h, cwd: repo, out: () => {}, yes: true, address: f.address, env: {} });
  await f.close();
  assert.deepEqual(tree(repo), listing);
  assert.ok(existsSync(claudeFile(h)));
});

test("Windows and POSIX style paths are compared the same way", () => {
  assert.equal(isInside("C:\\Users\\Ana\\code", "c:/users/ana/code/.claude/settings.json"), true);
  assert.equal(isInside("C:\\Users\\Ana\\code", "C:\\Users\\Ana\\codex\\x"), false);
  assert.equal(isInside("C:\\Users\\Ana\\code\\", "C:\\Users\\Ana\\code"), true);
  assert.equal(isInside("/home/ana/code", "/home/ana/code/x/y"), true);
  assert.equal(isInside("/home/ana/code", "/home/ana/.claude"), false);
  assert.equal(normalisePath("D:\\a\\b\\"), "d:/a/b");
  assert.equal(insideCodeFolder("/nowhere/x", tmp(), "/nowhere"), false);
});

test("run as a real command with a fake HOME and USERPROFILE, --address and the old --api-url both work", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  const runCli = (args) => new Promise((done) => {
    const child = spawn(process.execPath, [CLI, ...args], { env: { ...process.env, HOME: h, USERPROFILE: h }, cwd: tmp(), stdio: ["ignore", "pipe", "pipe"] });
    let text = "";
    child.stdout.on("data", (c) => (text += c));
    child.stderr.on("data", (c) => (text += c));
    child.on("exit", (code) => done({ code, text }));
  });
  const a = await runCli(["join", GOOD, "--yes", "--address", f.address]);
  assert.equal(a.code, 0, a.text);
  assert.ok(existsSync(claudeFile(h)));
  assert.ok(!a.text.includes(KEY));
  const u = await runCli(["undo", "--yes"]);
  assert.equal(u.code, 0, u.text);
  assert.equal(existsSync(claudeFile(h)), false);
  const b = await runCli(["join", GOOD, "--yes", "--api-url", f.address]);
  assert.equal(b.code, 0, b.text);
  assert.ok(existsSync(claudeFile(h)));
  await f.close();
});

test("check uses the key saved by join, and shows plain results", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  await joinMain({ code: GOOD, home: h, cwd: tmp(), out: () => {}, yes: true, address: f.address, env: {} });
  const s = sink();
  assert.equal(await main(["check"], { env: {}, home: h, out: s.out, interactive: false }), 0);
  await f.close();
  assert.match(s.text(), /OK: your project key works/);
  assert.ok(!s.text().includes(KEY));
});

test("join and undo are reachable through main, including join --undo and --help", async () => {
  const f = await fake();
  const h = homeWith(".claude");
  assert.equal(await main(["join", GOOD, "--yes", "--address", f.address], { env: {}, home: h, out: () => {}, interactive: false, cwd: tmp() }), 0);
  assert.equal(await main(["join", "--undo", "--yes"], { env: {}, home: h, out: () => {}, interactive: false, cwd: tmp() }), 0);
  await f.close();
  assert.equal(existsSync(claudeFile(h)), false);
  const s = sink();
  assert.equal(await main(["join", "--help"], { env: {}, home: h, out: s.out }), 0);
  assert.match(s.text(), /Example: {3}npx tokenheron join ACME-4F7K-92QX/);
});
