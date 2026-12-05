import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, mkdtempSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { connect, main, recordPath, settingsPath, undo } from "../src/cli.js";
// A developer's own TOKENHERON_ settings must never reach these tests.
for (const name of Object.keys(process.env)) if (name.startsWith("TOKENHERON_")) delete process.env[name];

const URL_ = "http://127.0.0.1:8000";
const KEY = "mcm_secretkey123";
const home = () => mkdtempSync(join(tmpdir(), "mcm-cli-"));
const read = (h) => JSON.parse(readFileSync(settingsPath(h), "utf8"));
const seed = (h, data) => {
  mkdirSync(join(h, ".claude"), { recursive: true });
  writeFileSync(settingsPath(h), JSON.stringify(data));
};
const sink = () => {
  const lines = [];
  return { lines, out: (l) => lines.push(l) };
};

test("merges the telemetry settings, keeps every other key, backs up first", async () => {
  const h = home();
  seed(h, { theme: "dark", env: { FOO: "1" } });
  const s = sink();
  assert.equal(await connect(URL_, KEY, { home: h, out: s.out }), 0);
  const got = read(h);
  assert.equal(got.theme, "dark");
  assert.equal(got.env.FOO, "1");
  assert.equal(got.env.CLAUDE_CODE_ENABLE_TELEMETRY, "1");
  assert.equal(got.env.OTEL_EXPORTER_OTLP_PROTOCOL, "http/json");
  assert.equal(got.env.OTEL_EXPORTER_OTLP_ENDPOINT, URL_ + "/v1/otlp");
  assert.equal(got.env.OTEL_EXPORTER_OTLP_HEADERS, "x-api-key=" + KEY);
  assert.deepEqual(JSON.parse(readFileSync(settingsPath(h) + ".tokenheron-backup", "utf8")), { theme: "dark", env: { FOO: "1" } });
  const text = s.lines.join("\n");
  assert.ok(text.includes("restart Claude Code") && !text.includes(KEY) && !text.includes("OTEL"));
});

test("dry run writes nothing", async () => {
  const h = home();
  assert.equal(await connect(URL_, KEY, { home: h, dryRun: true, out: () => {} }), 0);
  assert.equal(existsSync(settingsPath(h)), false);
});

test("an OTEL key that points elsewhere is refused without force, replaced with force, and undo puts it back", async () => {
  const h = home();
  seed(h, { env: { OTEL_EXPORTER_OTLP_ENDPOINT: "http://elsewhere:4318" } });
  assert.equal(await connect(URL_, KEY, { home: h, out: () => {} }), 1);
  assert.equal(read(h).env.OTEL_EXPORTER_OTLP_ENDPOINT, "http://elsewhere:4318");
  assert.equal(await connect(URL_, KEY, { home: h, force: true, out: () => {} }), 0);
  assert.equal(read(h).env.OTEL_EXPORTER_OTLP_ENDPOINT, URL_ + "/v1/otlp");
  assert.equal(undo({ home: h, out: () => {} }), 0);
  assert.deepEqual(read(h), { env: { OTEL_EXPORTER_OTLP_ENDPOINT: "http://elsewhere:4318" } });
});

test("undo removes only what was added and deletes a file it created", async () => {
  const h = home();
  seed(h, { env: { FOO: "1" }, other: true });
  await connect(URL_, KEY, { home: h, out: () => {} });
  assert.equal(undo({ home: h, out: () => {} }), 0);
  assert.deepEqual(read(h), { env: { FOO: "1" }, other: true });
  const fresh = home();
  await connect(URL_, KEY, { home: fresh, out: () => {} });
  undo({ home: fresh, out: () => {} });
  assert.equal(existsSync(settingsPath(fresh)), false);
});

test("a settings file that is not JSON is left alone", async () => {
  const h = home();
  mkdirSync(join(h, ".claude"), { recursive: true });
  writeFileSync(settingsPath(h), "{ not json");
  assert.equal(await connect(URL_, KEY, { home: h, out: () => {} }), 1);
  assert.equal(readFileSync(settingsPath(h), "utf8"), "{ not json");
});

test("main reads the key from the environment and refuses without one when not interactive", async () => {
  const h = home();
  assert.equal(await main(["connect", "claude-code"], { env: {}, home: h, out: () => {}, interactive: false }), 1);
  assert.equal(existsSync(settingsPath(h)), false);
  const env = { TOKENHERON_API_URL: "http://x.test", TOKENHERON_API_KEY: KEY };
  assert.equal(await main(["connect", "claude-code"], { env, home: h, out: () => {}, interactive: false }), 0);
  assert.equal(read(h).env.OTEL_EXPORTER_OTLP_ENDPOINT, "http://x.test/v1/otlp");
  assert.equal(await main(["connect", "claude-code", "--undo"], { env, home: h, out: () => {}, interactive: false }), 0);
});

test("Claude's own settings file gets only the telemetry variables; the record of what changed lives in ~/.tokenheron", async () => {
  const h = home();
  seed(h, { theme: "dark" });
  assert.equal(await connect(URL_, KEY, { home: h, out: () => {} }), 0);
  assert.deepEqual(Object.keys(read(h)).sort(), ["env", "theme"]);
  assert.equal(existsSync(recordPath(h)), true);
  assert.equal(undo({ home: h, out: () => {} }), 0);
  assert.equal(existsSync(recordPath(h)), false);
  assert.deepEqual(read(h), { theme: "dark" });
});

test("a marker written inside settings.json by an earlier version is moved out", async () => {
  const h = home();
  seed(h, { env: { CLAUDE_CODE_ENABLE_TELEMETRY: "1" }, _mcm: { added: ["CLAUDE_CODE_ENABLE_TELEMETRY"], replaced: {}, created_env: true, created_file: false } });
  assert.equal(await connect(URL_, KEY, { home: h, out: () => {} }), 0);
  assert.equal("_mcm" in read(h), false);
  assert.ok(JSON.parse(readFileSync(recordPath(h), "utf8")).added.includes("CLAUDE_CODE_ENABLE_TELEMETRY"));
});
