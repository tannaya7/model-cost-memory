/**
 * `npx tokenheron connect claude-code`: makes Claude Code count its AI calls for your dashboard, in one command.
 * Same behaviour as `python -m tokenheron connect claude-code` (src/agent_memory/connect.py): merges the usage-counting settings into the
 * `env` block of ~/.claude/settings.json, saves settings.json.tokenheron-backup first, shows the change in plain words (the exact lines with
 * --details or --look-only), supports --look-only and undo, records what it changed in a separate file
 * (~/.tokenheron/claude-code-connect.json, never inside Claude's own settings), and asks before replacing a setting that points elsewhere.
 * A `_mcm` key written inside settings.json by an earlier version is moved out. Node only.
 */
import { existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join } from "node:path";
import { ALREADY, NEVER_SENT, WHAT_IS_SENT, damaged, previewLines, review } from "./plain.js";

const BACKUP_SUFFIX = ".tokenheron-backup";
const MARKER = "_mcm"; // only the key an EARLIER version wrote inside settings.json: it is read and removed, never written
const RECORD_NAME = "claude-code-connect.json";
export const NOTICE = [WHAT_IS_SENT, NEVER_SENT, "Restart Claude Code to start."].join(" ");

export const settingsPath = (home = homedir()) => join(home, ".claude", "settings.json");
export const recordPath = (home = homedir()) => join(home, ".tokenheron", RECORD_NAME);

export function wantedEnv(url, key, sendText = false) {
  const env = {
    CLAUDE_CODE_ENABLE_TELEMETRY: "1",
    OTEL_LOGS_EXPORTER: "otlp",
    OTEL_METRICS_EXPORTER: "otlp",
    OTEL_EXPORTER_OTLP_PROTOCOL: "http/json",
    OTEL_EXPORTER_OTLP_ENDPOINT: url.replace(/\/+$/, "") + "/v1/otlp",
    OTEL_EXPORTER_OTLP_HEADERS: `x-api-key=${key}` + (sendText ? ",x-mcm-send-text=true" : ""),
  };
  if (sendText) Object.assign(env, { OTEL_LOG_USER_PROMPTS: "1", OTEL_LOG_ASSISTANT_RESPONSES: "1" });
  return env;
}

const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const dump = (data) => JSON.stringify(data, null, 2) + "\n";

/** {} when absent, null when not a JSON object. */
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

/** A small line diff (whole file, changed lines only is enough for a settings file). The key is shown shortened. Shown only with --details. */
function diff(before, after, key) {
  const a = dump(before).split("\n");
  const b = dump(after).split("\n");
  const inB = new Set(b);
  const inA = new Set(a);
  const lines = ["--- settings.json (before)", "+++ settings.json (after)"];
  for (const l of a) if (!inB.has(l)) lines.push("-" + l);
  for (const l of b) if (!inA.has(l)) lines.push("+" + l);
  const text = lines.join("\n");
  return key ? text.split(key).join(key.slice(0, 4) + "...") : text;
}

/**
 * options: home, dryRun (look-only), force (replace), yes, sendText, details, ask, out, join (quiet: the join command prints the ending),
 * offerExact (offer to show the exact lines), report ({ outcome } is set to connected | already | skipped | preview | blocked).
 */
export async function connect(url, key, { home, dryRun = false, force = false, yes = false, sendText = false, details = false, ask = null, out = console.log, join: inJoin = false, offerExact = false, report = {} } = {}) {
  const path = settingsPath(home);
  const settings = load(path);
  if (settings === null) {
    damaged(out, path);
    report.outcome = "blocked";
    return 1;
  }
  if (settings.env !== undefined && !isObject(settings.env)) {
    damaged(out, path);
    report.outcome = "blocked";
    return 1;
  }
  const existing = { ...(settings.env || {}) };
  const wanted = wantedEnv(url, key, sendText);
  const conflicts = Object.keys(wanted).filter((k) => k in existing && String(existing[k]) !== wanted[k]);
  if (conflicts.length) {
    out("Claude Code already sends its usage somewhere else.");
    out("Switching it to TokenHeron would replace that. We keep a copy so undo can put it back.");
    const go = force || (ask && (await ask("Switch it to TokenHeron? You can undo this any time. [y/N] ")));
    if (!go) {
      out("Nothing was changed." + (ask ? "" : " To switch anyway, run the same command with --replace."));
      report.outcome = "blocked";
      return 1;
    }
  }
  const added = Object.keys(wanted).filter((k) => !(k in existing));
  const previous = Object.fromEntries(conflicts.map((k) => [k, existing[k]]));
  const legacy = isObject(settings[MARKER]) ? settings[MARKER] : null;
  const saved = load(recordPath(home));
  const old = (saved && Object.keys(saved).length ? saved : null) || legacy || {};
  const next = { ...settings, env: { ...existing, ...wanted } };
  delete next[MARKER]; // an earlier version kept its record inside settings.json: move it out
  const record = {
    added: [...new Set([...(old.added || []), ...added])].sort(),
    replaced: { ...previous, ...(old.replaced || {}) },
    created_env: old.created_env ?? settings.env === undefined,
    created_file: old.created_file ?? !existsSync(path),
  };
  if (dump(next) === dump(settings) && !legacy) {
    out(ALREADY);
    report.outcome = "already";
    return 0;
  }
  const backupName = "settings.json" + BACKUP_SUFFIX;
  const count = added.length + conflicts.length;
  const verdict = await review({
    label: "Claude Code", command: "claude-code", out, ask, yes, dryRun, details, offerExact,
    lines: previewLines({ label: "Claude Code", path, existed: existsSync(path), count, backupName, sendText }),
    exact: diff(settings, next, key),
  });
  report.outcome = verdict === "go" ? "connected" : verdict;
  if (verdict !== "go") return 0;
  const backup = path + BACKUP_SUFFIX;
  const madeBackup = existsSync(path) && !existsSync(backup);
  if (madeBackup) write(backup, readFileSync(path, "utf8"));
  write(path, dump(next));
  write(recordPath(home), dump(record));
  report.backup = existsSync(backup);
  if (inJoin) {
    out("Done: Claude Code is connected.");
    if (report.backup) out("Done: copy of your old settings saved.");
    return 0;
  }
  out("Done: Claude Code now counts its AI calls.");
  if (report.backup) out(`Done: a copy of your old settings is saved as ${backupName}.`);
  out(WHAT_IS_SENT);
  out(NEVER_SENT);
  out("Next: restart Claude Code to start.");
  return 0;
}

export function undo({ home, dryRun = false, out = console.log } = {}) {
  const path = settingsPath(home);
  const backup = path + BACKUP_SUFFIX;
  const settings = load(path);
  if (settings === null) {
    damaged(out, path);
    return 1;
  }
  const saved = load(recordPath(home));
  const marker = (saved && Object.keys(saved).length ? saved : null) || settings[MARKER];
  let next;
  if (isObject(marker)) {
    next = { ...settings };
    delete next[MARKER];
    const env = Object.fromEntries(Object.entries(next.env || {}).filter(([k]) => !(marker.added || []).includes(k)));
    Object.assign(env, marker.replaced || {});
    if (Object.keys(env).length) next.env = env;
    else delete next.env;
    if (!Object.keys(next).length && marker.created_file) next = null;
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
  if (existsSync(backup) && isObject(marker)) unlinkSync(backup);
  if (existsSync(recordPath(home))) unlinkSync(recordPath(home));
  out("Undone. Claude Code is back as before.");
  out("Next: restart Claude Code.");
  return 0;
}
