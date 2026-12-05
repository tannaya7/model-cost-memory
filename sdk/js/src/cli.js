#!/usr/bin/env node
/**
 * The `tokenheron` command. Plain verbs: `join <code>`, `connect <tool>`, `check`, `login`, `run <file>`, `undo`, `add-to-app`.
 * The older names keep working (`init` = add-to-app, `doctor` = check, `capture-otlp` = sample-usage) and so do the older flags
 * (--dry-run, --print = --look-only; --api-url = --address; --api-key = --key; --dir = --folder; --entry = --file; --dev-vars = --for-worker;
 * --send-text = --include-text; --force = --replace). Words follow docs/company_portal/07_glossary.md section 8.
 * Errors say what went wrong, why, and what to type next; the technical detail is shown only with --details.
 * The Claude Code settings logic is in connect-claude.js, Gemini CLI and Codex in connect-tools.js, the join conversation in join.js.
 */
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { homedir } from "node:os";
import { join, resolve } from "node:path";
import { createInterface } from "node:readline/promises";
import { fileURLToPath, pathToFileURL } from "node:url";
import { captureMain } from "./capture.js";
import { DEFAULT_API_URL, loadConfig } from "./config.js";
import { connect, NOTICE, recordPath, settingsPath, undo, wantedEnv } from "./connect-claude.js";
import { connectCodex, connectGemini } from "./connect-tools.js";
import { doctorMain, initMain } from "./init.js";
import { joinMain, joinRecordPath, undoMain } from "./join.js";
import { askHidden, loginMain } from "./login.js";
import { fail, HELP, HELP_MAIN, SHORT_USAGE } from "./plain.js";

export { connect, NOTICE, recordPath, settingsPath, undo, wantedEnv };

const ALIASES = {
  "--dry-run": "--look-only", "--print": "--look-only", "--api-url": "--address", "--api-key": "--key", "--dir": "--folder",
  "--entry": "--file", "--dev-vars": "--for-worker", "--send-text": "--include-text", "--force": "--replace",
};
const VALUE_FLAGS = new Set(["--address", "--key", "--folder", "--file", "--port", "--out"]);
const COMMAND_ALIASES = { init: "add-to-app", doctor: "check", "capture-otlp": "sample-usage" };
const TOOL_IDS = ["claude-code", "gemini-cli", "codex"];

/** Old flag names become the new ones, in both `--flag value` and `--flag=value` forms. */
export function normaliseArgs(argv) {
  return argv.map((a) => {
    const eq = a.indexOf("=");
    const name = eq > 0 && a.startsWith("--") ? a.slice(0, eq) : a;
    const to = ALIASES[name];
    return to ? to + (eq > 0 && a.startsWith("--") ? a.slice(eq) : "") : a;
  });
}

function readJoinRecord(home) {
  try { return JSON.parse(readFileSync(joinRecordPath(home), "utf8")); } catch { return null; }
}

async function runApp(file, args, { out }) {
  if (!file || !existsSync(resolve(file))) {
    out(`We cannot find ${file || "your app"} in this folder. Check the file name and folder.`);
    return 1;
  }
  const register = pathToFileURL(join(fileURLToPath(new URL(".", import.meta.url)), "register.js")).href;
  return await new Promise((done) => {
    const child = spawn(process.execPath, ["--import", register, resolve(file), ...args], { stdio: "inherit" });
    child.on("exit", (code) => done(code ?? 1));
    child.on("error", () => { out("We could not start your app."); done(1); });
  });
}

export async function main(argv = process.argv.slice(2), { env = process.env, home = homedir(), out = console.log, interactive = process.stdin.isTTY, cwd = process.cwd(), fetchImpl = globalThis.fetch } = {}) {
  const args = normaliseArgs(argv);
  const flags = new Set(args.filter((a) => a.startsWith("--") && !a.includes("=")));
  const opt = (name) => {
    const i = args.findIndex((a) => a === name || a.startsWith(name + "="));
    if (i < 0) return undefined;
    return args[i].includes("=") ? args[i].slice(name.length + 1) : args[i + 1];
  };
  const words = args.filter((a, i) => !a.startsWith("--") && !VALUE_FLAGS.has(args[i - 1]));
  const command = COMMAND_ALIASES[words[0]] || words[0];
  const details = flags.has("--details");
  const yes = flags.has("--yes");
  const lookOnly = flags.has("--look-only");
  const replace = flags.has("--replace");

  if (!command) {
    if (flags.has("--help")) { HELP_MAIN.forEach((l) => out(l)); return 0; }
    SHORT_USAGE.forEach((l) => out(l));
    return 2;
  }
  if (command === "help" || (flags.has("--help") && !HELP[command])) { HELP_MAIN.forEach((l) => out(l)); return 0; }
  if (flags.has("--help")) {
    (HELP[command] || HELP_MAIN).forEach((l) => out(l));
    return 0;
  }
  if (!HELP[command]) {
    out(`We do not know a command called ${words[0]}.`);
    SHORT_USAGE.forEach((l) => out(l));
    return 2;
  }

  try {
    if (command === "sample-usage") return await captureMain(args.slice(1), { out, details });
    if (command === "run") return await runApp(words[1], words.slice(2), { out });

    // connect asks for a missing key at a hidden prompt first, so that no question prompt is open at the same time
    let key = null;
    let tool = null;
    let cfg = null;
    if (command === "connect") {
      tool = words[1];
      if (!TOOL_IDS.includes(tool)) {
        out(tool ? `We do not know a tool called ${tool}.` : "Which tool? Pick one of: claude-code, gemini-cli, codex (preview).");
        out("Next: npx tokenheron connect claude-code");
        return 2;
      }
      if (!flags.has("--undo")) {
        cfg = loadConfig({ apiUrl: opt("--address"), apiKey: opt("--key") }, { env, home });
        key = cfg.apiKey;
        if (!key) {
          if (!interactive) {
            out("We need your project key and did not find one.");
            out("Next: npx tokenheron login");
            return 1;
          }
          key = (await askHidden("Paste your project key (it is hidden as you type): ")).trim();
          if (!key) return 1;
        }
      }
    }
    const rl = interactive && !lookOnly ? createInterface({ input: process.stdin, output: process.stdout }) : null;
    const ask = rl ? async (q) => ["y", "yes"].includes((await rl.question(q)).trim().toLowerCase()) : null;
    try {
      if (command === "join" && flags.has("--undo")) return await undoMain({ home, cwd, out, ask, yes, lookOnly, replace, details });
      if (command === "join") {
        return await joinMain({ code: words[1], home, cwd, out, ask, yes, lookOnly, details, replace, address: opt("--address") || null, env, fetchImpl });
      }
      if (command === "undo") {
        return await undoMain({ tool: words[1] || null, home, cwd, out, ask, yes, lookOnly, replace, details });
      }
      if (command === "add-to-app") {
        const askText = rl ? (q) => rl.question(q) : null;
        return await initMain({ dir: opt("--folder") || ".", entry: opt("--file"), print: lookOnly, yes, doUndo: flags.has("--undo"), force: replace, details, out, ask, askText, apiUrl: opt("--address") || env.TOKENHERON_API_URL || null });
      }
      if (command === "login") {
        const askLine = (q) => new Promise((done) => { const i = createInterface({ input: process.stdin, output: process.stdout }); i.question(q, (a) => { i.close(); done(a); }); });
        return await loginMain({
          apiUrl: opt("--address") || null, devVars: flags.has("--for-worker"), dir: opt("--folder") || ".", doUndo: flags.has("--undo"), home, out, env,
          askUrl: interactive ? askLine : null, askKey: (q) => askHidden(q),
        });
      }
      if (command === "check") {
        const cfg = loadConfig({ apiUrl: opt("--address"), apiKey: opt("--key") }, { env, home });
        const joined = readJoinRecord(home);
        if (!cfg.apiKey && joined?.key && !opt("--key")) cfg.apiKey = joined.key;
        if (joined?.address && cfg.apiUrl === DEFAULT_API_URL) cfg.apiUrl = joined.address;
        return await doctorMain({ cfg, out, details });
      }
      if (flags.has("--undo")) return await undoMain({ tool, home, cwd, out, ask: null, yes: true, lookOnly, replace, details });
      const connectors = { "claude-code": connect, "gemini-cli": connectGemini, codex: connectCodex };
      return await connectors[tool](cfg.apiUrl, key, { home, dryRun: lookOnly, force: replace, yes, sendText: flags.has("--include-text"), details, ask, out });
    } finally {
      rl?.close();
    }
  } catch (e) {
    fail(out, {
      what: "Something went wrong, and nothing more was changed.", why: "an unexpected problem on this computer.",
      next: "run the same command again with --details and send us the output.", detail: e?.stack || e?.message || e, details,
    });
    return 1;
  }
}

if (process.argv[1] && resolve(fileURLToPath(import.meta.url)) === resolve(process.argv[1])) {
  main().then((code) => { process.exitCode = code; }); // let Node close its own network handles (a hard exit can crash on Windows)
}
