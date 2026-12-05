/**
 * `npx tokenheron login`: saves your dashboard address and project key, so you never edit a settings file or an environment variable.
 * The key is typed at a hidden prompt (never on the command line, never printed, never written to your code or to git).
 *
 *   npx tokenheron login                 saves them for every project on this computer: ~/.tokenheron/config (owner-only on macOS/Linux)
 *   npx tokenheron login --for-worker    for a Cloudflare app you run locally (wrangler dev): sets TOKENHERON_API_KEY in the app's .dev.vars
 *   npx tokenheron login --undo          removes what login saved (add --for-worker for the app's file)
 *
 * A deployed Worker takes its key from Cloudflare instead: `npx wrangler secret put TOKENHERON_API_KEY`.
 */
import { chmodSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { cleanApiUrl, findWorkers } from "./init.js";

const KEYS = ["TOKENHERON_API_URL", "TOKENHERON_API_KEY"];

/** Sets KEY=value lines in a settings file text, keeping every other line (comments included). */
export function setLines(text, values) {
  const eol = text.includes("\r\n") ? "\r\n" : "\n";
  const lines = text === "" ? [] : text.split(/\r?\n/);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  for (const [key, value] of Object.entries(values)) {
    const at = lines.findIndex((l) => new RegExp(`^\\s*${key}\\s*=`).test(l));
    const line = `${key}=${value}`;
    if (at >= 0) lines[at] = line;
    else lines.push(line);
  }
  return lines.join(eol) + eol;
}

export function removeLines(text, keys = KEYS) {
  const eol = text.includes("\r\n") ? "\r\n" : "\n";
  const kept = text.split(/\r?\n/).filter((l) => !keys.some((k) => new RegExp(`^\\s*${k}\\s*=`).test(l)));
  const out = kept.join(eol);
  return out.trim() === "" ? "" : out.replace(/\s*$/, "") + eol;
}

function writeSecretFile(path, text) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, text, "utf8");
  try { chmodSync(path, 0o600); } catch { /* Windows has no such modes: the file stays in your own user folder */ }
}

const keyLooksRight = (key) => typeof key === "string" && /^[A-Za-z0-9_\-]{12,200}$/.test(key.trim());

/** A prompt that does not echo what you type. `input` is the TTY, or a stream of lines in tests and pipes. */
export async function askHidden(question, { input = process.stdin, output = process.stdout } = {}) {
  if (!input.isTTY) {
    const chunks = [];
    for await (const c of input) chunks.push(c);
    return Buffer.concat(chunks.map((c) => (typeof c === "string" ? Buffer.from(c) : c))).toString("utf8").split(/\r?\n/)[0].trim();
  }
  output.write(question);
  return await new Promise((resolveKey) => {
    let value = "";
    input.setRawMode?.(true);
    input.resume();
    input.setEncoding("utf8");
    const onData = (ch) => {
      for (const c of ch) {
        if (c === "\r" || c === "\n" || c === "\u0004") { input.setRawMode?.(false); input.pause(); input.off("data", onData); output.write("\n"); resolveKey(value.trim()); return; }
        if (c === "\u0003") { input.setRawMode?.(false); output.write("\n"); process.exit(130); }
        if (c === "\u007f" || c === "\b") value = value.slice(0, -1);
        else value += c;
      }
    };
    input.on("data", onData);
  });
}

export async function loginMain({ apiUrl = null, devVars = false, dir = ".", doUndo = false, home = homedir(), out = console.log, askKey = null, askUrl = null, env = process.env } = {}) {
  let target;
  if (devVars) {
    const found = findWorkers(resolve(dir));
    if (found.length === 0) {
      out("No Cloudflare app found here.");
      out("Next: open your app's folder and run this again.");
      return 1;
    }
    if (found.length > 1) {
      out(`We found ${found.length} apps and cannot tell which is yours.`);
      out("Next: run this again with --folder and the folder you mean.");
      return 1;
    }
    target = join(found[0].dir, ".dev.vars");
  } else {
    target = join(home, ".tokenheron", "config");
  }
  if (doUndo) {
    if (!existsSync(target)) { out("Nothing to remove here."); return 0; }
    writeSecretFile(target, removeLines(readFileSync(target, "utf8"), devVars ? ["TOKENHERON_API_KEY"] : KEYS));
    out(`Done: removed what login saved from ${target}.`);
    return 0;
  }
  let url = null;
  if (!devVars) {
    url = cleanApiUrl(apiUrl || env.TOKENHERON_API_URL || "");
    if (!url && askUrl) url = cleanApiUrl(await askUrl("Your dashboard address (for example https://my-dashboard.example.com): "));
    if (!url) {
      out("We need your dashboard address.");
      out("Next: npx tokenheron login --address https://my-dashboard.example.com");
      return 1;
    }
  }
  const key = askKey ? (await askKey("Paste your project key (typing is hidden, this is normal): ")).trim() : "";
  if (!keyLooksRight(key)) {
    out("That does not look like a project key. Nothing was saved.");
    out("Find it in the dashboard: Settings, then Project key.");
    out("Next: npx tokenheron login");
    return 1;
  }
  const before = existsSync(target) ? readFileSync(target, "utf8") : "";
  writeSecretFile(target, setLines(before, devVars ? { TOKENHERON_API_KEY: key } : { TOKENHERON_API_URL: url, TOKENHERON_API_KEY: key }));
  out(`Done: saved on this computer in ${target}. We never show your key.`);
  if (devVars) {
    const ignore = join(dirname(target), ".gitignore");
    const root = join(dirname(target), "..", ".gitignore");
    const ignored = [ignore, root].some((p) => existsSync(p) && /(^|\n)\s*\.dev\.vars\s*($|\n)/.test(readFileSync(p, "utf8")));
    if (!ignored) {
      out("Warning: the file holding your key could end up in your code history.");
      out("Add the line .dev.vars to a file named .gitignore.");
    }
    out("Next: start your app with: npx wrangler dev");
  } else {
    out("Next: npx tokenheron join <code>   (or, for your own app: npx tokenheron add-to-app)");
  }
  return 0;
}
