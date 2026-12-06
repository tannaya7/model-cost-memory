/**
 * `connect gemini-cli` and `connect codex` (preview): same behaviour as src/agent_memory/connect_tools.py.
 * Gemini CLI: merges a `telemetry` block into ~/.gemini/settings.json (the official page names `.gemini/settings.json`; the CLI
 * commonly also reads the one in the home folder, so that is where this writes). logPrompts is false unless --send-text.
 * Backup first, masked diff, a differing existing value is refused without --force, every other key is kept; the record of what was
 * added or replaced is ~/.tokenheron/gemini-cli-connect.json, never inside Gemini's own file.
 * Codex (PREVIEW): TOML, no writer available, so a marked `[otel]` block is only APPENDED when the file has no otel table; the exact
 * appended text is recorded in ~/.tokenheron/codex-connect.json and --undo removes exactly that. Field names Codex emits are NOT CONFIRMED.
 */
import { existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { ALREADY, damaged, previewLines, review } from "./plain.js";

const BACKUP_SUFFIX = ".tokenheron-backup";
export const GEMINI_NOTICE = [
  "What is sent: call counts, model and timing. Never what you type.",
  "Some Gemini counts may be slightly off; we will say if so.",
];
export const CODEX_PREVIEW = "Codex support is a preview: your calls will arrive but may not be counted until we confirm the format.";
export const CODEX_BEGIN = "# >>> tokenheron (preview) >>>";
export const CODEX_END = "# <<< tokenheron (preview) <<<";
const OTEL_TABLE = /^\s*(\[\s*otel\s*[.\]]|otel\s*[.=])/m;

export const geminiPath = (home = homedir()) => join(home, ".gemini", "settings.json");
export const codexPath = (home = homedir()) => join(home, ".codex", "config.toml");
const record = (name, home = homedir()) => join(home, ".tokenheron", name);
export const geminiRecordPath = (home) => record("gemini-cli-connect.json", home);
export const codexRecordPath = (home) => record("codex-connect.json", home);

const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const dump = (data) => JSON.stringify(data, null, 2) + "\n";
const mask = (text, key) => (key ? text.split(key).join(key.slice(0, 4) + "...") : text);

function load(path) {
  if (!existsSync(path)) return {};
  try {
    const data = JSON.parse(readFileSync(path, "utf8") || "{}");
    return isObject(data) ? data : null;
  } catch {
    return null;
  }
}

function write(path, text) {
  mkdirSync(dirname(path), { recursive: true });
  const tmp = path + ".tokenheron-tmp";
  writeFileSync(tmp, text, "utf8");
  renameSync(tmp, path);
}

function diff(before, after, key) {
  const a = dump(before).split("\n");
  const b = dump(after).split("\n");
  const inB = new Set(b);
  const inA = new Set(a);
  const lines = ["--- settings.json (before)", "+++ settings.json (after)"];
  for (const l of a) if (!inB.has(l)) lines.push("-" + l);
  for (const l of b) if (!inA.has(l)) lines.push("+" + l);
  return mask(lines.join("\n"), key);
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

export function wantedTelemetry(url, key, sendText = false) {
  return {
    enabled: true,
    target: "local",
    otlpEndpoint: url.replace(/\/+$/, "") + "/v1/otlp",
    otlpProtocol: "http",
    otlpHeaders: `x-api-key=${key}` + (sendText ? ",x-mcm-send-text=true" : ""),
    logPrompts: Boolean(sendText),
  };
}

export async function connectGemini(url, key, { home, dryRun = false, force = false, yes = false, sendText = false, details = false, ask = null, out = console.log, join: inJoin = false, offerExact = false, report = {} } = {}) {
  const path = geminiPath(home);
  const settings = load(path);
  if (settings === null || (settings.telemetry !== undefined && !isObject(settings.telemetry))) {
    damaged(out, path);
    report.outcome = "blocked";
    return 1;
  }
  const existing = { ...(settings.telemetry || {}) };
  const wanted = wantedTelemetry(url, key, sendText);
  const conflicts = Object.keys(wanted).filter((k) => k in existing && !same(existing[k], wanted[k]));
  if (conflicts.length) {
    out("Gemini CLI already sends its usage somewhere else.");
    out("Switching it to TokenHeron would replace that. We keep a copy so undo can put it back.");
    const go = force || (ask && (await ask("Switch it to TokenHeron? You can undo this any time. [y/N] ")));
    if (!go) {
      out("Nothing was changed." + (ask ? "" : " To switch anyway, run the same command with --replace."));
      report.outcome = "blocked";
      return 1;
    }
  }
  const next = { ...settings, telemetry: { ...existing, ...wanted } };
  if (same(next, settings)) {
    out(ALREADY);
    report.outcome = "already";
    return 0;
  }
  const saved = load(geminiRecordPath(home));
  const old = saved && Object.keys(saved).length ? saved : {};
  const added = Object.keys(wanted).filter((k) => !(k in existing));
  const rec = {
    added: [...new Set([...(old.added || []), ...added])].sort(),
    replaced: { ...Object.fromEntries(conflicts.map((k) => [k, existing[k]])), ...(old.replaced || {}) },
    created_block: old.created_block ?? settings.telemetry === undefined,
    created_file: old.created_file ?? !existsSync(path),
  };
  const backupName = "settings.json" + BACKUP_SUFFIX;
  const verdict = await review({
    label: "Gemini CLI", command: "gemini-cli", out, ask, yes, dryRun, details, offerExact,
    lines: previewLines({ label: "Gemini CLI", path, existed: existsSync(path), count: added.length + conflicts.length, backupName, sendText }),
    exact: diff(settings, next, key),
  });
  report.outcome = verdict === "go" ? "connected" : verdict;
  if (verdict !== "go") return 0;
  const backup = path + BACKUP_SUFFIX;
  if (existsSync(path) && !existsSync(backup)) write(backup, readFileSync(path, "utf8"));
  write(path, dump(next));
  write(geminiRecordPath(home), dump(rec));
  report.backup = existsSync(backup);
  if (inJoin) {
    out("Done: Gemini CLI is connected.");
    if (report.backup) out("Done: copy of your old settings saved.");
    return 0;
  }
  out("Done: Gemini CLI now counts its AI calls.");
  if (report.backup) out(`Done: a copy of your old settings is saved as ${backupName}.`);
  GEMINI_NOTICE.forEach((l) => out(l));
  out("Next: restart Gemini CLI to start.");
  return 0;
}

export function undoGemini({ home, dryRun = false, out = console.log } = {}) {
  const path = geminiPath(home);
  const backup = path + BACKUP_SUFFIX;
  const settings = load(path);
  if (settings === null) {
    damaged(out, path);
    return 1;
  }
  const saved = load(geminiRecordPath(home));
  const rec = saved && Object.keys(saved).length ? saved : null;
  let next;
  if (rec) {
    next = { ...settings };
    const block = Object.fromEntries(Object.entries(next.telemetry || {}).filter(([k]) => !(rec.added || []).includes(k)));
    Object.assign(block, rec.replaced || {});
    if (Object.keys(block).length) next.telemetry = block;
    else delete next.telemetry;
    if (!Object.keys(next).length && rec.created_file) next = null;
  } else if (existsSync(backup)) {
    next = load(backup);
    if (next === null) {
      out("The saved copy of your old settings is damaged, so we changed nothing.");
      out(`File: ${backup}`);
      out("Next: ask us for help and send us this file name.");
      return 1;
    }
  } else {
    out("Nothing to undo: TokenHeron has not changed this tool.");
    return 0;
  }
  if (dryRun) {
    out("That was a preview. Nothing was changed.");
    return 0;
  }
  if (next === null) {
    if (existsSync(path)) unlinkSync(path);
  } else write(path, dump(next));
  if (existsSync(backup) && rec) unlinkSync(backup);
  if (existsSync(geminiRecordPath(home))) unlinkSync(geminiRecordPath(home));
  out("Undone. Gemini CLI is back as before.");
  out("Next: restart Gemini CLI.");
  return 0;
}

export function codexBlock(url, key, sendText = false) {
  const headers = `"x-api-key" = "${key}"` + (sendText ? ', "x-mcm-send-text" = "true"' : "");
  const endpoint = url.replace(/\/+$/, "") + "/v1/otlp/v1/logs";
  return `${CODEX_BEGIN}\n[otel]\nexporter = { otlp-http = { endpoint = "${endpoint}", protocol = "json", headers = { ${headers} } } }\n${CODEX_END}\n`;
}

export async function connectCodex(url, key, { home, dryRun = false, yes = false, sendText = false, details = false, ask = null, out = console.log, join: inJoin = false, offerExact = false, report = {} } = {}) {
  const path = codexPath(home);
  const text = existsSync(path) ? readFileSync(path, "utf8") : "";
  const block = codexBlock(url, key, sendText);
  const saved = load(codexRecordPath(home));
  if (text.includes(CODEX_BEGIN) && saved && Object.keys(saved).length) {
    out(ALREADY);
    out(CODEX_PREVIEW);
    report.outcome = "already";
    return 0;
  }
  if (OTEL_TABLE.test(text)) {
    out("Codex already has a usage setting and allows only one. We did not change it.");
    out(`File: ${path}`);
    out("Next: add these lines yourself (shown below).");
    out(mask(block, key));
    out(CODEX_PREVIEW);
    report.outcome = "blocked";
    return 1;
  }
  const appended = (!text || text.endsWith("\n") ? "" : "\n") + (text ? "\n" : "") + block;
  const exact = mask(appended.split("\n").filter((l, i, a) => i < a.length - 1 || l).map((l) => "+" + l).join("\n"), key);
  const verdict = await review({
    label: "Codex", command: "codex", out, ask, yes, dryRun, details, offerExact,
    lines: [...previewLines({ label: "Codex", path, existed: existsSync(path), count: block.trimEnd().split("\n").length, backupName: "config.toml" + BACKUP_SUFFIX, sendText }), CODEX_PREVIEW],
    exact,
  });
  report.outcome = verdict === "go" ? "connected" : verdict;
  if (verdict !== "go") return 0;
  const backup = path + BACKUP_SUFFIX;
  const createdFile = !existsSync(path);
  if (existsSync(path) && !existsSync(backup)) write(backup, text);
  write(path, text + appended);
  write(codexRecordPath(home), dump({ appended, created_file: createdFile }));
  report.backup = existsSync(backup);
  if (inJoin) {
    out("Done (preview): Codex is connected.");
    if (report.backup) out("Done: copy of your old settings saved.");
    return 0;
  }
  out("Done (preview): Codex now sends its call counts.");
  if (report.backup) out(`Done: a copy of your old settings is saved as config.toml${BACKUP_SUFFIX}.`);
  out("Next: restart Codex.");
  return 0;
}

export function undoCodex({ home, dryRun = false, out = console.log } = {}) {
  const path = codexPath(home);
  const saved = load(codexRecordPath(home));
  if (!saved || typeof saved.appended !== "string") {
    out("Nothing to undo: TokenHeron has not changed this tool.");
    return 0;
  }
  const text = existsSync(path) ? readFileSync(path, "utf8") : "";
  const at = text.indexOf(saved.appended);
  if (at < 0) {
    out("You edited what we added, so we did not touch it.");
    out(`Next: delete the lines marked TokenHeron in ${path} yourself.`);
    return 1;
  }
  const rest = text.slice(0, at) + text.slice(at + saved.appended.length);
  if (dryRun) {
    out("That was a preview. Nothing was changed.");
    return 0;
  }
  if (!rest.trim() && saved.created_file) {
    if (existsSync(path)) unlinkSync(path);
  } else write(path, rest);
  if (existsSync(path + BACKUP_SUFFIX)) unlinkSync(path + BACKUP_SUFFIX);
  unlinkSync(codexRecordPath(home));
  out("Undone. Codex is back as before.");
  out("Next: restart Codex.");
  return 0;
}
