/**
 * `npx tokenheron join <code>` and `npx tokenheron undo`: the terminal side of joining a company. The full text and the rules are in
 * docs/company_portal/07_glossary.md section 8; the server side is described in src/join-contract.md.
 *
 * It says what it will do and asks first, exchanges the code, finds the AI tools on this computer, shows each change in plain words, and
 * writes only after the person agrees. It never writes into a code folder (a git repository you are standing in) and never prints the key.
 * `--look-only` shows everything and changes nothing. `undo` puts every tool's settings file back byte for byte.
 */
import { createHash } from "node:crypto";
import { chmodSync, existsSync, mkdirSync, readFileSync, readdirSync, rmdirSync, unlinkSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, parse, resolve } from "node:path";
import { loadConfig, DEFAULT_API_URL } from "./config.js";
import { connect as connectClaude, recordPath as claudeRecord, settingsPath as claudeSettings, undo as undoClaude } from "./connect-claude.js";
import {
  codexPath, codexRecordPath, connectCodex, connectGemini, geminiPath, geminiRecordPath, undoCodex, undoGemini,
} from "./connect-tools.js";
import { undo as undoInit } from "./init.js";
import { isInside, normalisePath } from "./plain.js";

export const HOSTED_ADDRESS = "https://app.tokenheron.com";
const BACKUP_SUFFIX = ".tokenheron-backup";
const JOIN_RECORD = "join.json";
const sha = (buf) => createHash("sha256").update(buf).digest("hex");

export const joinRecordPath = (home = homedir()) => join(home, ".tokenheron", JOIN_RECORD);

const TOOLS = [
  { id: "claude-code", label: "Claude Code", dir: ".claude", path: claudeSettings, record: claudeRecord, connect: connectClaude, undo: undoClaude },
  { id: "gemini-cli", label: "Gemini CLI", dir: ".gemini", path: geminiPath, record: geminiRecordPath, connect: connectGemini, undo: undoGemini },
  { id: "codex", label: "Codex", dir: ".codex", path: codexPath, record: codexRecordPath, connect: connectCodex, undo: undoCodex },
];
export const toolById = (id) => TOOLS.find((t) => t.id === id);

/** Which AI tools are on this computer: a tool is found when its own folder exists in the home folder. */
export function detectTools(home = homedir()) {
  return TOOLS.map((t) => ({ ...t, found: existsSync(join(home, t.dir)) }));
}

/** The folder of the git repository that `cwd` is in (a code folder), or null. */
export function repoRoot(cwd) {
  let dir = resolve(cwd);
  for (;;) {
    if (existsSync(join(dir, ".git"))) return dir;
    const up = dirname(dir);
    if (up === dir || parse(dir).root === dir) return null;
    dir = up;
  }
}

/** True when writing `target` would put a file inside the code folder `cwd` is in (the home folder itself does not count). */
export function insideCodeFolder(target, cwd, home) {
  const root = repoRoot(cwd);
  if (!root) return false;
  if (normalisePath(root) === normalisePath(home)) return false;
  return isInside(root, target);
}

export function normaliseCode(raw) {
  return String(raw ?? "").trim().toUpperCase();
}
const codeLooksRight = (code) => /^[A-Z0-9]{2,}(-[A-Z0-9]{2,}){1,5}$/.test(code);

export function resolveAddress({ address, env = process.env, home = homedir() } = {}) {
  const cfg = loadConfig({ apiUrl: address || undefined }, { env, home, cwd: home });
  return address || cfg.apiUrl !== DEFAULT_API_URL ? cfg.apiUrl : HOSTED_ADDRESS;
}

/** One POST to the server. Returns { ok, status, body } or throws { kind: "down", detail }. */
async function post(base, path, payload, { fetchImpl = globalThis.fetch, timeoutMs = 6000 } = {}) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  try {
    const r = await fetchImpl(base.replace(/\/+$/, "") + path, {
      method: "POST", headers: { "content-type": "application/json", "user-agent": "tokenheron-cli" }, body: JSON.stringify(payload), signal: ctl.signal,
    });
    let body = null;
    try { body = await r.json(); } catch { /* no body */ }
    return { ok: r.ok, status: r.status, body };
  } catch (e) {
    throw { kind: "down", timedOut: e?.name === "AbortError", detail: `${e?.name || "Error"}: ${e?.cause?.code || e?.message || "no connection"}` };
  } finally {
    clearTimeout(timer);
  }
}

const CODE_PROBLEM = {
  invalid: ["This code did not work: it is not valid.", "check you copied all of it, or ask your admin for a new one."],
  used: ["This code did not work: it was already used.", "ask your admin for a new code. Each code works once."],
  expired: ["This code did not work: it expired (codes last 7 days).", "ask your admin for a new code."],
};

function codeProblem(out, kind) {
  const [what, next] = CODE_PROBLEM[kind] || CODE_PROBLEM.invalid;
  out(what);
  out(`Next: ${next}`);
}

function serverDown(out, { base, code, details, err, timeoutMs }) {
  const secs = Math.round(timeoutMs / 1000);
  out("We could not reach TokenHeron. Nothing was changed.");
  if (err?.kind === "down") out(`Why: ${err.timedOut ? `no answer from ${base} in ${secs} seconds` : `we could not connect to ${base}`}. Check your internet.`);
  else out("Why: TokenHeron had a problem on its side.");
  out(`Next: npx tokenheron join ${code}`);
  if (details && err?.detail) out(`Technical detail: ${err.detail}`);
  else out("(For technical detail, add --details.)");
}

/** Maps a non-ok answer to a code problem kind, or "down" for server trouble. */
function kindOf(r) {
  if (r.status >= 500) return "down";
  const e = r.body?.error;
  return ["invalid", "used", "expired"].includes(e) ? e : "invalid";
}

function writeSecret(path, text) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, text, "utf8");
  try { chmodSync(path, 0o600); } catch { /* Windows keeps it in your own user folder */ }
}

function readRecord(home) {
  try { return JSON.parse(readFileSync(joinRecordPath(home), "utf8")); } catch { return null; }
}

/**
 * The join conversation. Returns an exit code (0 done or nothing changed on purpose, 1 something went wrong, 2 wrong use).
 * `ask(question)` -> Promise<boolean>; null when nobody can be asked (then --yes is needed to change anything).
 */
export async function joinMain({
  code: rawCode, home = homedir(), cwd = process.cwd(), out = console.log, ask = null, yes = false, lookOnly = false, details = false,
  replace = false, address = null, env = process.env, fetchImpl = globalThis.fetch, timeoutMs = 6000,
} = {}) {
  const code = normaliseCode(rawCode);
  if (!code) {
    out("We need your join code.");
    out("Next: npx tokenheron join <code>   (your admin can give you one)");
    return 2;
  }
  if (!codeLooksRight(code)) {
    codeProblem(out, "invalid");
    return 1;
  }
  const base = resolveAddress({ address, env, home });
  const net = { fetchImpl, timeoutMs };
  out("Checking your code...");
  let info;
  try {
    const r = await post(base, "/v1/join/check", { code }, net);
    if (!r.ok) {
      const kind = kindOf(r);
      if (kind === "down") { serverDown(out, { base, code, details, err: { kind: "server" }, timeoutMs }); return 1; }
      codeProblem(out, kind);
      return 1;
    }
    info = r.body || {};
  } catch (err) {
    serverDown(out, { base, code, details, err, timeoutMs });
    return 1;
  }
  const company = info.company_name || "your company";
  const k = Number(info.min_group) > 0 ? Number(info.min_group) : 5;
  out(`Good: this code is for ${company}. It was made by ${info.made_by_name || "your admin"} for you${info.for_name ? ` (${info.for_name})` : ""}.`);
  out("");
  out("This command will:");
  out("  1. Sign you in with this code. We never see your password.");
  out("  2. Look for AI tools on this computer (for example Claude Code).");
  out("  3. Ask you, tool by tool, before changing anything.");
  out("");
  out("What your company can see about you:");
  out(`  YES  Team totals, only when ${k} or more people are counted together.`);
  out("  NO   What you type. What the AI answers. Your own numbers.");
  out(`Read the full notice any time: ${base.replace(/\/+$/, "")}/privacy`);
  out("");
  if (lookOnly) {
    out("Here is what we WOULD do. Nothing will be changed.");
  } else if (!yes) {
    if (!ask) {
      out("Nothing was changed. To go ahead without questions, add --yes.");
      return 0;
    }
    if (!(await ask("Continue? [y/N] "))) {
      out("Nothing was changed.");
      out(`You can join later with: npx tokenheron join ${code}`);
      return 0;
    }
  }

  // Step 1: the code is the proof of who this is, so signing in is the exchange.
  out("");
  out("Step 1 of 3: signing in");
  let person = { person_name: "", email: "", project_key: "th_live_preview_000000000000" };
  if (lookOnly) {
    out("Skipped in a preview: we would sign you in with your code.");
  } else {
    out("Signing you in with your code...");
    try {
      const tools = detectTools(home).filter((t) => t.found).map((t) => t.id);
      const r = await post(base, "/v1/join/exchange", { code, device: { platform: process.platform, tools } }, net);
      if (!r.ok) {
        const kind = kindOf(r);
        if (kind === "down") { serverDown(out, { base, code, details, err: { kind: "server" }, timeoutMs }); return 1; }
        codeProblem(out, kind);
        return 1;
      }
      person = r.body || {};
    } catch (err) {
      serverDown(out, { base, code, details, err, timeoutMs });
      return 1;
    }
    if (!person.project_key) {
      out("TokenHeron did not send everything we need. Nothing was changed on this computer.");
      out(`Next: npx tokenheron join ${code}`);
      return 1;
    }
    out(`Done: signed in${person.email ? ` as ${person.email}` : ""}.`);
  }
  const key = person.project_key;

  out("");
  out("Step 2 of 3: looking for AI tools");
  const tools = detectTools(home);
  const found = tools.filter((t) => t.found);
  const missing = tools.filter((t) => !t.found);
  const record = {
    company, person_name: person.person_name || "", address: base, joined_at: new Date().toISOString().replace(/\.\d+Z$/, "Z"), key, tools: [],
  };
  if (!found.length) {
    out("We did not find any AI tools we know on this computer.");
    out("That is fine. You can connect one later with: npx tokenheron connect claude-code");
  } else {
    out(`Found: ${found.map((t) => t.label).join(", ")}`);
    if (missing.length) out(`Not found: ${missing.map((t) => t.label).join(", ")} (skipped)`);
  }

  const connected = [];
  for (const t of found) {
    out("");
    out(`Step 3 of 3: connecting ${t.label}`);
    const target = t.path(home);
    if (insideCodeFolder(target, cwd, home)) {
      out(`Skipped: ${t.label}. Its settings file is inside your code folder, and we never write there.`);
      out(`You can connect it later from another folder with: npx tokenheron connect ${t.id}`);
      continue;
    }
    const existed = existsSync(target);
    const original = existed ? readFileSync(target) : null;
    const report = {};
    const rc = await t.connect(base, key, { home, dryRun: lookOnly, force: replace, yes, details, ask, out, join: true, offerExact: true, report });
    if (rc !== 0) {
      out(`Skipped: ${t.label}. Nothing was changed.`);
      continue;
    }
    if (report.outcome === "connected") {
      connected.push(t);
      record.tools.push({ tool: t.id, path: target, existed, original_b64: original ? original.toString("base64") : null, after_sha256: sha(readFileSync(target)) });
    }
  }

  out("");
  if (lookOnly) {
    out("That was a preview. Nothing was changed.");
    out(`Next: npx tokenheron join ${code}`);
    return 0;
  }
  writeSecret(joinRecordPath(home), JSON.stringify(record, null, 2) + "\n");
  out(`Done: ${person.person_name ? `${person.person_name}, you` : "You"} joined ${company}.`);
  out("");
  if (connected.length) {
    out(`Next: restart ${connected.map((t) => t.label).join(" and ")}, then use ${connected.length > 1 ? "them" : "it"} once.`);
    out("Then check that it works:  npx tokenheron check");
    out("To stop counting any time:  npx tokenheron undo");
  } else {
    out(`You are still in ${company}.`);
    out("Next: connect a tool later with: npx tokenheron connect claude-code");
  }
  return 0;
}

const quiet = () => {
  const lines = [];
  return { lines, out: (l) => lines.push(l) };
};

/** Puts one tool back from the join record: byte for byte when the file is still as we left it, else by the tool's own record. */
function restoreTool(entry, tool, home, { replace, out }) {
  const path = entry.path;
  const current = existsSync(path) ? readFileSync(path) : null;
  if (current && sha(current) === entry.after_sha256) {
    if (entry.original_b64 === null) unlinkIfThere(path);
    else writeFileSync(path, Buffer.from(entry.original_b64, "base64"));
    unlinkIfThere(path + BACKUP_SUFFIX);
    unlinkIfThere(tool.record(home));
    return 0;
  }
  if (!current && entry.original_b64 === null) {
    unlinkIfThere(tool.record(home));
    return 0;
  }
  // You changed the file after we did: take out only what we added, so your own changes stay.
  const q = quiet();
  const rc = tool.undo({ home, out: q.out });
  if (rc !== 0) q.lines.forEach((l) => out(l));
  return rc;
}
function unlinkIfThere(path) {
  if (existsSync(path)) unlinkSync(path);
  const dir = dirname(path);
  try { if (dir.endsWith(".tokenheron") && !readdirSync(dir).length) rmdirSync(dir); } catch { /* leave it */ }
}

/** `undo`, `undo <tool>`. Returns an exit code. */
export async function undoMain({ tool = null, home = homedir(), cwd = process.cwd(), out = console.log, ask = null, yes = false, lookOnly = false, replace = false, details = false } = {}) {
  const rec = readRecord(home);
  if (tool && !toolById(tool)) {
    out(`We do not know a tool called ${tool}.`);
    out("Next: npx tokenheron undo claude-code   (or gemini-cli, or codex)");
    return 2;
  }
  const wanted = tool ? [toolById(tool)] : TOOLS;
  const entries = (rec?.tools || []).filter((e) => wanted.some((t) => t.id === e.tool));
  if (rec && entries.length) {
    if (!tool) {
      out("This will stop counting your AI calls and put your tool settings back as before.");
      out(`It does NOT remove you from ${rec.company || "your company"} (ask your admin for that).`);
    } else {
      out(`This will put ${toolById(tool).label} back as before.`);
    }
    if (lookOnly) { out("That was a preview. Nothing was changed."); return 0; }
    if (!yes && ask && !(await ask("Undo now? [y/N] "))) { out("Nothing was changed."); return 0; }
    let bad = 0;
    for (const e of entries) {
      const t = toolById(e.tool);
      if (restoreTool(e, t, home, { replace, out }) === 0) out(`Done: ${t.label} settings are back as before.`);
      else bad = 1;
    }
    rec.tools = rec.tools.filter((e) => !entries.includes(e));
    if (!rec.tools.length) {
      unlinkIfThere(joinRecordPath(home));
      out("Done: counting is off.");
    } else {
      writeSecret(joinRecordPath(home), JSON.stringify(rec, null, 2) + "\n");
    }
    out(`Next: restart ${entries.map((e) => toolById(e.tool).label).join(" and ")}.`);
    return bad;
  }
  // No join record: undo what an earlier connect command did, tool by tool.
  const withRecord = wanted.filter((t) => existsSync(t.record(home)));
  if (withRecord.length) {
    let bad = 0;
    for (const t of withRecord) bad = Math.max(bad, t.undo({ home, dryRun: lookOnly, out }));
    if (rec && !rec.tools?.length) unlinkIfThere(joinRecordPath(home));
    return bad;
  }
  if (!tool && existsSync(join(cwd, ".tokenheron-init.json"))) return undoInit(cwd, { out, force: replace });
  if (rec && !rec.tools?.length) {
    unlinkIfThere(joinRecordPath(home));
    out("Done: counting is off.");
    return 0;
  }
  out(tool ? "Nothing to undo: TokenHeron has not changed this tool." : "Nothing to undo: TokenHeron has not changed this computer.");
  return 0;
}
