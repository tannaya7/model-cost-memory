/**
 * `npx tokenheron init`: connects your app to TokenHeron WITHOUT you writing any code. It shows what it would change, asks, makes a backup,
 * and can undo it. `npx tokenheron doctor` checks the two settings and that the dashboard accepts your key.
 *
 * Cloudflare Worker (any module Worker, any handler shape, frameworks included): it creates one small generated file, tokenheron.worker.js,
 * next to your wrangler config that wraps your whole Worker, and changes the single `main` line in the config to start through it, and adds your dashboard address under [vars]. Your own
 * code is not touched and nothing about its shape is guessed. It looks in sub-folders for the wrangler config, so you do not have to.
 * Node app: ES-module entry gets one import; otherwise the `start` script gets `--import tokenheron/register`.
 * Anything else (the older addEventListener Worker style, several `main` lines, a start script that is not plain `node file.js`): it changes
 * nothing and says why. It never writes a key and never touches a file it does not list.
 */
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, unlinkSync, writeFileSync } from "node:fs";
import { basename, dirname, join, relative, resolve } from "node:path";

export const BACKUP_SUFFIX = ".tokenheron-backup";
export const RECORD_NAME = ".tokenheron-init.json";
export const WRAPPER_NAME = "tokenheron.worker.js";
const WRAPPER_MARK = "Added by `npx tokenheron add-to-app`";
const OLD_WRAPPER_MARK = "Added by `npx tokenheron init`"; // wrappers made before the rename are still ours
const NODE_IMPORT = 'import "tokenheron/register";';
const SKIP_DIRS = new Set(["node_modules", ".git", "dist", "build", ".wrangler", ".next", "coverage", ".turbo"]);
const WRANGLER_FILES = ["wrangler.toml", "wrangler.json", "wrangler.jsonc"];

const sha = (text) => createHash("sha256").update(text).digest("hex");
const eolOf = (text) => (text.includes("\r\n") ? "\r\n" : "\n");
const read = (path) => readFileSync(path, "utf8");

const refuse = (reason, manual, already = false) => ({ ok: false, reason, manual, already });
const workerSettings = (addressAdded = false) => addressAdded
  ? [
      "Last step: save your project key for the live app. In your app's folder, type:",
      "  npx wrangler secret put TOKENHERON_API_KEY",
      "(paste your project key when asked; it is never written to a file)",
      "Then put your app live, and check it with: npx tokenheron check",
    ]
  : [
      "Two last steps, once. Your project key is never written to a file.",
      "  1. In wrangler.toml, under [vars], add your dashboard address:",
      '       TOKENHERON_API_URL = "https://your-dashboard-address"',
      "  2. Save your project key by typing:  npx wrangler secret put TOKENHERON_API_KEY",
      "Then put your app live, and check it with: npx tokenheron check",
    ];
const nodeSettings = () => [
  "Last step: save your dashboard address and project key with: npx tokenheron login",
  "Then check it with: npx tokenheron check",
];
const nodeManual = () => ["Next: run your app like this instead, with no change to your code:", "  npx tokenheron run app.js"];
const workerManual = () => [
  "Next: you can wrap your app by hand. Make a new file with these three lines,",
  "point the start setting in your wrangler file at it, and replace ./src/index.js",
  "with your current start file:",
  '  import { wrapWorker } from "tokenheron/edge";',
  '  import worker from "./src/index.js";',
  "  export default wrapWorker(worker);",
];

/** { config, path, dir, main } for a folder that has a wrangler config, else null. */
function wranglerIn(dir) {
  for (const name of WRANGLER_FILES) {
    const path = join(dir, name);
    if (existsSync(path)) {
      const text = read(path);
      const m = name.endsWith(".toml") ? text.match(/^\s*main\s*=\s*["']([^"']+)["']/m) : text.match(/"main"\s*:\s*"([^"]+)"/);
      return { config: name, path, dir, text, main: m ? m[1] : null };
    }
  }
  return null;
}

/** The folder itself, or else every sub-folder (two levels down at most) that holds a wrangler config. */
export function findWorkers(root) {
  const here = wranglerIn(root);
  if (here) return [here];
  const found = [];
  const walk = (dir, depth) => {
    if (depth > 2) return;
    let entries = [];
    try { entries = readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      if (!e.isDirectory() || SKIP_DIRS.has(e.name) || e.name.startsWith(".")) continue;
      const sub = join(dir, e.name);
      const w = wranglerIn(sub);
      if (w) found.push(w);
      else walk(sub, depth + 1);
    }
  };
  walk(root, 1);
  return found;
}

const wrapperText = (importPath) => [
  `// ${WRAPPER_MARK} so TokenHeron can record your AI calls. Your own code is not changed.`,
  "// Undo any time with: npx tokenheron undo",
  'import { wrapWorker } from "tokenheron/edge";',
  `import worker from "${importPath}";`,
  `export * from "${importPath}";`,
  "export default wrapWorker(worker);",
  "",
].join("\n");

const VAR = "TOKENHERON_API_URL";

/** An address the user typed or passed: https, or http only for this computer. Returns the cleaned address, or null. */
export function cleanApiUrl(value) {
  if (typeof value !== "string") return null;
  const v = value.trim().replace(/\/+$/, "");
  if (!/^https?:\/\/[^\s"'\\]+$/.test(v)) return null;
  if (v.startsWith("http://") && !/^http:\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d+)?(\/|$)/.test(v)) return null;
  return v;
}

/** Adds TOKENHERON_API_URL under the top-level [vars] of a wrangler.toml, or a new [vars] at the end. null when it is already set. */
export function addVarToml(text, url) {
  if (new RegExp(`^\\s*${VAR}\\s*=`, "m").test(text)) return null;
  const eol = eolOf(text);
  const line = `${VAR} = "${url}"`;
  const header = text.match(/^[ \t]*\[vars\][ \t]*(#.*)?$/m);
  if (header) return text.slice(0, header.index + header[0].length) + eol + line + text.slice(header.index + header[0].length);
  return text.replace(/\s*$/, "") + eol + eol + "[vars]" + eol + line + eol;
}

/** The same for wrangler.json (no comments). null when already set or when the file has comments or is not plain JSON. */
export function addVarJson(text, url) {
  try { JSON.parse(text); } catch { return null; }
  if (text.includes(`"${VAR}"`)) return null;
  const eol = eolOf(text);
  const vars = text.match(/"vars"\s*:\s*\{/);
  if (vars) {
    const at = vars.index + vars[0].length;
    const hasKeys = /^\s*"/.test(text.slice(at));
    return text.slice(0, at) + eol + `    "${VAR}": "${url}"` + (hasKeys ? "," : "") + text.slice(at);
  }
  const end = text.lastIndexOf("}");
  const before = text.slice(0, end).replace(/\s*$/, "");
  const comma = before.endsWith("{") ? "" : ",";
  return before + comma + eol + `  "vars": { "${VAR}": "${url}" }` + eol + text.slice(end);
}

function workerPlan(root, entry, apiUrl) {
  const found = findWorkers(root);
  if (found.length === 0) return null;
  if (found.length > 1) {
    const where = found.map((w) => `  ${relative(root, w.dir) || "."}`).join("\n");
    return refuse(`We found ${found.length} apps and cannot tell which is yours:\n${where}\nNext: npx tokenheron add-to-app --folder ${relative(root, found[0].dir) || "."}   (use the folder you mean)`, null);
  }
  const w = found[0];
  const wrapperPath = join(w.dir, WRAPPER_NAME);
  if (w.main && basename(w.main) === WRAPPER_NAME) {
    const later = apiUrl && !w.text.includes(VAR) ? `\nTo add your dashboard address, run: npx tokenheron undo\nthen run this again with --address, or add ${VAR} = "${apiUrl}" under [vars] yourself.` : "";
    return refuse(`Already set up: this app already starts through tokenheron.worker.js. Nothing to do.${later}`, null, true);
  }
  const main = entry || w.main;
  if (!main) return refuse(`We could not tell which file starts your app (${w.config} has no "main" line), so we changed nothing.`, workerManual());
  const mainPath = resolve(w.dir, main);
  if (!existsSync(mainPath)) return refuse(`We could not find ${main} (named in ${w.config}), so we changed nothing.\nNext: build or create that file first, then run this again.`, workerManual());
  if (!/export\s+default\b/.test(read(mainPath))) return refuse("We could not find a safe place to add the line in this app, so we changed nothing.\nWhy: it uses an older style that cannot be wrapped.", workerManual());
  if (existsSync(wrapperPath) && !(read(wrapperPath).includes(WRAPPER_MARK) || read(wrapperPath).includes(OLD_WRAPPER_MARK))) return refuse(`A file named ${WRAPPER_NAME} is already here and we did not make it, so we changed nothing.`, workerManual());
  // exactly one top-level `main` to change: several (environments) would need a decision of yours
  const isToml = w.config.endsWith(".toml");
  const mainLines = isToml ? w.text.match(/^\s*main\s*=\s*["'][^"']+["']/gm) || [] : w.text.match(/"main"\s*:\s*"[^"]+"/g) || [];
  if (mainLines.length !== 1) return refuse(`${w.config} has ${mainLines.length} start lines (for example one per environment), and we will not guess which to change.`, workerManual());
  let importPath = relative(w.dir, mainPath).split("\\").join("/");
  if (!importPath.startsWith(".")) importPath = "./" + importPath;
  let newMain = isToml ? w.text.replace(/^(\s*main\s*=\s*)["'][^"']+["']/m, `$1"${WRAPPER_NAME}"`) : w.text.replace(/("main"\s*:\s*)"[^"]+"/, `$1"${WRAPPER_NAME}"`);
  let addressNote = null;
  if (apiUrl) {
    const withUrl = isToml ? addVarToml(newMain, apiUrl) : addVarJson(newMain, apiUrl);
    if (withUrl) newMain = withUrl;
    else addressNote = w.text.includes(VAR) ? `Your dashboard address is already in ${w.config}: we left it as it is.` : `We could not add your dashboard address to ${w.config} safely, so add this line under "vars" yourself: ${VAR} = "${apiUrl}"`;
  }
  return {
    ok: true, kind: "worker", label: `Cloudflare app${relative(root, w.dir) ? ` (in ${relative(root, w.dir).split("\\").join("/")})` : ""}`, root: w.dir,
    plain: [
      `We will make one small file, ${WRAPPER_NAME}, and point your app's start setting in ${w.config} at it.`,
      ...(apiUrl && !addressNote ? [`We will also save your dashboard address in ${w.config}.`] : []),
    ],
    changes: [
      { path: wrapperPath, before: existsSync(wrapperPath) ? read(wrapperPath) : null, after: wrapperText(importPath) },
      { path: w.path, before: w.text, after: newMain },
    ],
    settings: workerSettings(Boolean(apiUrl) && !addressNote),
    addressNote,
  };
}

function nodePlan(root, entry) {
  const pkgPath = join(root, "package.json");
  if (!existsSync(pkgPath)) return null;
  let pkg;
  try { pkg = JSON.parse(read(pkgPath)); } catch { return refuse("We could not read package.json, so we changed nothing.\nWhy: the file looks damaged. Fix it, then run this again.", nodeManual()); }
  let entryName = entry || pkg.main;
  if (!entryName && typeof pkg.scripts?.start === "string") entryName = pkg.scripts.start.match(/\bnode\s+(?:--[\w-]+\s+)*([^\s]+\.(?:m?js|cjs))/)?.[1];
  if (!entryName) return refuse("We could not tell which file starts your app, so we changed nothing.", nodeManual());
  const file = resolve(root, entryName);
  if (!existsSync(file)) return refuse(`We could not find ${entryName}, so we changed nothing.`, nodeManual());
  const before = read(file);
  if (/tokenheron\/(register|auto)/.test(before) || /--import\s+tokenheron\/register/.test(pkg.scripts?.start || "")) return refuse("Already set up: this app already starts TokenHeron. Nothing to do.", null, true);
  const esm = pkg.type === "module" || file.endsWith(".mjs");
  if (esm) {
    const eol = eolOf(before);
    const shebang = before.startsWith("#!") ? before.slice(0, before.indexOf("\n") + 1) : "";
    return { ok: true, kind: "node", label: "Node app", plain: [`We will add ONE line to ${relative(root, file).split("\\").join("/")} so TokenHeron can count your AI calls.`], root, changes: [{ path: file, before, after: shebang + NODE_IMPORT + eol + before.slice(shebang.length) }], settings: nodeSettings() };
  }
  // CommonJS or anything else: start it through the package instead, by changing the start script (a command, not code)
  const start = pkg.scripts?.start;
  if (typeof start === "string" && /^node\s+(?!--import)[^|&;]+$/.test(start.trim())) {
    const raw = read(pkgPath);
    const edited = raw.replace(/("start"\s*:\s*")node\s+/, "$1node --import tokenheron/register ");
    if (edited !== raw) return { ok: true, kind: "node-script", label: "Node app", plain: ["We will change the start line in package.json so your app starts through TokenHeron."], root, changes: [{ path: pkgPath, before: raw, after: edited }], settings: nodeSettings() };
  }
  return refuse("We could not find a safe place to add the line in this app, so we changed nothing.", nodeManual());
}

/** Returns { ok:true, kind, label, root, changes, settings } or { ok:false, reason, manual }. Reads files, writes nothing. */
export function plan(dir, { entry, apiUrl } = {}) {
  dir = resolve(dir);
  const w = workerPlan(dir, entry, apiUrl ? cleanApiUrl(apiUrl) : null);
  if (w) return w;
  const n = nodePlan(dir, entry);
  if (n) return n;
  return refuse("This folder does not look like an app we know (we look for Node apps, Cloudflare apps and Python apps).\nNext: open the app's folder and run this again, or for a Python app: python -m tokenheron add-to-app", null);
}

/** What changes, as lines: a new file's lines, or the removed and added lines of an edit. */
export function describeChange(c, dir) {
  const name = relative(dir, c.path).split("\\").join("/") || basename(c.path);
  const after = c.after.split(/\r?\n/);
  if (c.before === null) return [`  + new file ${name}:`, ...after.filter((l, i) => l !== "" || i < after.length - 1).map((l) => `      ${l}`)];
  const before = c.before.split(/\r?\n/);
  // a plain line diff (longest common subsequence), so only the lines that really change are shown
  const n = before.length, m = after.length;
  const table = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) table[i][j] = before[i] === after[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
  const lines = [`  ~ ${name}:`];
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && before[i] === after[j]) { i++; j++; }
    else if (i < n && (j >= m || table[i + 1][j] >= table[i][j + 1])) { lines.push(`      - line ${i + 1}: ${before[i].trim()}`); i++; }
    else { lines.push(`      + line ${j + 1}: ${after[j].trim()}`); j++; }
  }
  return lines;
}

export function apply(p, dir) {
  dir = resolve(dir);
  const record = { kind: p.kind, files: [] };
  for (const c of p.changes) {
    const entry = { path: c.path, created: c.before === null, after_sha256: sha(c.after) };
    if (c.before !== null) { entry.backup = c.path + BACKUP_SUFFIX; writeFileSync(entry.backup, c.before, "utf8"); }
    writeFileSync(c.path, c.after, "utf8");
    record.files.push(entry);
  }
  writeFileSync(join(p.root || dir, RECORD_NAME), JSON.stringify(record, null, 2) + "\n", "utf8");
}

function findRecord(dir) {
  dir = resolve(dir);
  if (existsSync(join(dir, RECORD_NAME))) return join(dir, RECORD_NAME);
  const found = findWorkers(dir).map((w) => join(w.dir, RECORD_NAME)).filter(existsSync);
  return found[0] || null;
}

export function undo(dir, { out = console.log, force = false } = {}) {
  const recordPath = findRecord(dir);
  if (!recordPath) { out("Nothing to undo: TokenHeron has not changed this app."); return 0; }
  let rec;
  try { rec = JSON.parse(read(recordPath)); } catch {
    out("Our note of what we changed is damaged.");
    out("Next: copy each file ending in .tokenheron-backup over the file it belongs to, yourself.");
    return 1;
  }
  const files = rec.files || [];
  for (const f of files) if (f.backup && !existsSync(f.backup)) {
    out(`The saved copy ${basename(f.backup)} is missing, so we changed nothing.`);
    out("Next: ask us for help and send us this file name.");
    return 1;
  }
  for (const f of files) {
    if (existsSync(f.path) && sha(read(f.path)) !== f.after_sha256 && !force) {
      out(`You edited ${basename(f.path)} after we did, so we did not undo it (your edits would be lost).`);
      out("Next: to undo anyway, run: npx tokenheron undo --replace");
      return 1;
    }
  }
  for (const f of files) {
    if (f.created) { if (existsSync(f.path)) unlinkSync(f.path); }
    else { writeFileSync(f.path, read(f.backup), "utf8"); unlinkSync(f.backup); }
  }
  unlinkSync(recordPath);
  out(`Undone. ${files.map((f) => basename(f.path)).join(", ")} ${files.length > 1 ? "are" : "is"} back as before.`);
  return 0;
}

/** `add-to-app` (was `init`): preview, ask, apply. Returns an exit code. `ask` is null when there is nobody to ask. */
export async function initMain({ dir = ".", entry, print = false, yes = false, doUndo = false, force = false, details = false, out = console.log, ask = null, askText = null, apiUrl = null } = {}) {
  if (doUndo) return undo(dir, { out, force });
  let url = apiUrl ? cleanApiUrl(apiUrl) : null;
  if (apiUrl && !url) {
    out("That is not a web address we can use.");
    out("Use the one in your TokenHeron dashboard, like https://my-dashboard.example.com");
    out("Next: run the same command again with the right address after --address");
    return 1;
  }
  let p = plan(dir, { entry, apiUrl: url });
  if (p.ok && p.kind === "worker" && !url && askText && !print) {
    const typed = (await askText("Your dashboard address (for example https://my-dashboard.example.com), or press Enter to skip: ")).trim();
    if (typed) {
      url = cleanApiUrl(typed);
      if (!url) {
        out("That is not a web address we can use, so we changed nothing.");
        out("Use the one in your TokenHeron dashboard, like https://my-dashboard.example.com");
        out("Next: run the same command again.");
        return 1;
      }
      p = plan(dir, { entry, apiUrl: url });
    }
  }
  if (!p.ok) {
    if (!p.already) out("We did not change anything.");
    p.reason.split("\n").forEach((l) => out(l));
    if (p.manual) { out(""); p.manual.forEach((l) => out(l)); }
    return p.already ? 0 : 1;
  }
  const root = resolve(dir);
  out(`We found a ${p.label}.`);
  p.plain.forEach((l) => out(l));
  out("Your own code stays as it is.");
  if (p.addressNote) out(`Note: ${p.addressNote}`);
  out("A copy of each file is saved first. To undo: npx tokenheron undo");
  if (details || print) {
    out("");
    out("The exact change:");
    for (const c of p.changes) describeChange(c, root).forEach((l) => out(l));
  }
  if (print) { out(""); p.settings.forEach((l) => out(l)); out("(Preview only. Nothing was changed.)"); return 0; }
  let go = yes;
  if (!go && ask) go = await ask("Go ahead? [y/N] ");
  if (!go) { out("Nothing was changed. To go ahead without questions, add --yes."); return 0; }
  apply(p, dir);
  out("Done: your app will now count its AI calls.");
  out("");
  p.settings.forEach((l) => out(l));
  return 0;
}

/** `check` (was `doctor`): are the two settings present, is the dashboard reachable, and does it accept the key? Sends no records. */
export async function doctorMain({ cfg, fetchImpl = globalThis.fetch, out = console.log, timeoutMs = 6000, details = false } = {}) {
  let bad = 0;
  const say = (ok, text) => { out(`${ok ? "OK:" : "Needs fixing:"} ${text}`); if (!ok) bad++; };
  const raw = (e) => { if (details && e) out(`Technical detail: ${e?.name || ""} ${e?.message || ""}`.trim()); };
  say(Boolean(cfg.apiUrl), cfg.apiUrl ? "dashboard address saved" : "no dashboard address saved.\nNext: npx tokenheron login");
  say(Boolean(cfg.apiKey), cfg.apiKey ? "project key saved (never shown)" : "no project key saved.\nNext: npx tokenheron login");
  if (!cfg.apiUrl) return 1;
  const base = cfg.apiUrl.replace(/\/+$/, "");
  const secs = Math.round(timeoutMs / 1000);
  const get = async (path, headers = {}) => {
    const ctl = new AbortController();
    const t = setTimeout(() => ctl.abort(), timeoutMs);
    try { return await fetchImpl(base + path, { headers, signal: ctl.signal }); } finally { clearTimeout(t); }
  };
  try {
    const r = await get("/healthz");
    say(r.ok, r.ok ? "we can reach your dashboard" : "the dashboard did not answer properly.\nTry again in a minute, or check the address.");
    if (!r.ok && details) out(`Technical detail: answered ${r.status}`);
  } catch (e) {
    say(false, `we could not reach ${base} (${e?.name === "AbortError" ? `no answer in ${secs} seconds` : "no connection"}).\nNext: check your internet, then run: npx tokenheron check`);
    raw(e);
    return 1;
  }
  if (cfg.apiKey) {
    try {
      const r = await get("/v1/jobs", { Authorization: `Bearer ${cfg.apiKey}` });
      say(r.ok, r.ok ? "your project key works" : r.status === 401 || r.status === 403
        ? "the dashboard does not accept this key.\nIt may be mistyped or was replaced. Next: npx tokenheron login"
        : "the key check did not finish.\nTry again. If it keeps happening, run with --details and send us the output.");
      if (!r.ok && details) out(`Technical detail: answered ${r.status}`);
    } catch (e) {
      say(false, "the key check did not finish.\nTry again. If it keeps happening, run with --details and send us the output.");
      raw(e);
    }
  }
  out(bad ? "Something needs fixing. See the lines marked Needs fixing above." : "All good. Use your app once. Its AI calls will show on the dashboard under AI tasks within a minute.");
  return bad ? 1 : 0;
}
