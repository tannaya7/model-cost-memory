import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { Readable } from "node:stream";
import { loadConfig } from "../src/config.js";
import { askHidden, loginMain, removeLines, setLines } from "../src/login.js";
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const dir = () => mkdtempSync(join(tmpdir(), "th-login-"));
const KEY = "th_live_ABCDEFGH12345678abcdefgh";
const URL_ = "https://dash.example.com";
const sink = () => { const lines = []; return { lines, out: (l) => lines.push(l), text: () => lines.join("\n") }; };

test("login saves the address and key where the package already looks, and the package then reads them", async () => {
  const home = dir();
  const s = sink();
  const code = await loginMain({ apiUrl: URL_, home, out: s.out, env: {}, askKey: async () => KEY });
  assert.equal(code, 0);
  const file = join(home, ".tokenheron", "config");
  assert.equal(readFileSync(file, "utf8"), `TOKENHERON_API_URL=${URL_}\nTOKENHERON_API_KEY=${KEY}\n`);
  const cfg = loadConfig({}, { env: {}, home });
  assert.equal(cfg.apiUrl, URL_);
  assert.equal(cfg.apiKey, KEY);
  assert.ok(!s.text().includes(KEY), "the key is never printed");
  assert.match(s.text(), /npx tokenheron join/);
});

test("login keeps your other settings and comments, and replaces an older key", async () => {
  const home = dir();
  mkdirSync(join(home, ".tokenheron"));
  writeFileSync(join(home, ".tokenheron", "config"), "# mine\nTOKENHERON_SEND_TEXT=false\nTOKENHERON_API_KEY=old_old_old_old_1\n");
  await loginMain({ apiUrl: URL_, home, out: () => {}, env: {}, askKey: async () => KEY });
  assert.equal(readFileSync(join(home, ".tokenheron", "config"), "utf8"), `# mine\nTOKENHERON_SEND_TEXT=false\nTOKENHERON_API_KEY=${KEY}\nTOKENHERON_API_URL=${URL_}\n`);
});

test("a missing or unusable address is explained, and nothing is saved", async () => {
  const home = dir();
  const s = sink();
  assert.equal(await loginMain({ home, out: s.out, env: {}, askKey: async () => KEY }), 1);
  assert.match(s.text(), /need your dashboard address/);
  assert.equal(await loginMain({ apiUrl: "dash.example.com", home, out: () => {}, env: {}, askKey: async () => KEY }), 1);
  assert.equal(existsSync(join(home, ".tokenheron", "config")), false);
  const typed = await loginMain({ home, out: () => {}, env: {}, askUrl: async () => URL_ + "/", askKey: async () => KEY });
  assert.equal(typed, 0, "typed at the prompt is fine");
});

test("something that is not a key is refused and nothing is saved", async () => {
  const home = dir();
  for (const bad of ["", "short", "has spaces in it ok ok ok", 'quote"key_1234567890']) {
    const s = sink();
    assert.equal(await loginMain({ apiUrl: URL_, home, out: s.out, env: {}, askKey: async () => bad }), 1, bad);
    assert.match(s.text(), /does not look like a project key/);
  }
  assert.equal(existsSync(join(home, ".tokenheron", "config")), false);
});

test("--undo removes only what login saved", async () => {
  const home = dir();
  mkdirSync(join(home, ".tokenheron"));
  writeFileSync(join(home, ".tokenheron", "config"), "TOKENHERON_SEND_TEXT=false\n");
  await loginMain({ apiUrl: URL_, home, out: () => {}, env: {}, askKey: async () => KEY });
  const s = sink();
  assert.equal(await loginMain({ doUndo: true, home, out: s.out, env: {} }), 0);
  assert.equal(readFileSync(join(home, ".tokenheron", "config"), "utf8"), "TOKENHERON_SEND_TEXT=false\n");
});

test("--dev-vars sets only the key, in the Worker's .dev.vars (found in a sub-folder), keeps other lines and warns about .gitignore", async () => {
  const d = dir();
  mkdirSync(join(d, "worker", "src"), { recursive: true });
  writeFileSync(join(d, "worker", "wrangler.toml"), 'name = "w"\nmain = "src/index.js"\n');
  writeFileSync(join(d, "worker", ".dev.vars"), "GEMINI_API_KEY=abc\n");
  const s = sink();
  const code = await loginMain({ devVars: true, dir: d, out: s.out, env: {}, askKey: async () => KEY });
  assert.equal(code, 0);
  assert.equal(readFileSync(join(d, "worker", ".dev.vars"), "utf8"), `GEMINI_API_KEY=abc\nTOKENHERON_API_KEY=${KEY}\n`);
  assert.ok(!s.text().includes(KEY));
  assert.match(s.text(), /Add the line \.dev\.vars to a file named \.gitignore/);
  assert.match(s.text(), /npx wrangler dev/);
  writeFileSync(join(d, ".gitignore"), "node_modules\n.dev.vars\n");
  const s2 = sink();
  await loginMain({ devVars: true, dir: d, out: s2.out, env: {}, askKey: async () => KEY });
  assert.ok(!/gitignore/.test(s2.text()), "no warning when it is already ignored");
  assert.equal(await loginMain({ devVars: true, dir: d, doUndo: true, out: () => {}, env: {} }), 0);
  assert.equal(readFileSync(join(d, "worker", ".dev.vars"), "utf8"), "GEMINI_API_KEY=abc\n");
});

test("--dev-vars with no Worker, or several, is explained", async () => {
  const s = sink();
  assert.equal(await loginMain({ devVars: true, dir: dir(), out: s.out, env: {}, askKey: async () => KEY }), 1);
  assert.match(s.text(), /No Cloudflare app found/);
  const d = dir();
  for (const w of ["a", "b"]) { mkdirSync(join(d, w)); writeFileSync(join(d, w, "wrangler.toml"), 'main = "x.js"\n'); }
  const t = sink();
  assert.equal(await loginMain({ devVars: true, dir: d, out: t.out, env: {}, askKey: async () => KEY }), 1);
  assert.match(t.text(), /cannot tell which is yours/);
});

test("the hidden prompt reads one line from a pipe and never echoes it", async () => {
  const written = [];
  const input = Readable.from([`${KEY}\nnext line\n`]);
  const value = await askHidden("Key: ", { input, output: { write: (t) => written.push(t) } });
  assert.equal(value, KEY);
  assert.ok(!written.join("").includes(KEY));
});

test("setLines and removeLines keep line endings and leave an empty file empty", () => {
  assert.equal(setLines("A=1\r\n", { B: "2" }), "A=1\r\nB=2\r\n");
  assert.equal(setLines("", { B: "2" }), "B=2\n");
  assert.equal(removeLines("TOKENHERON_API_KEY=x\n"), "");
  assert.equal(removeLines("A=1\nTOKENHERON_API_URL=y\n"), "A=1\n");
});
