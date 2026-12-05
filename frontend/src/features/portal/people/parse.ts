/** Reading a list of people: pasted emails or a CSV file. Pure functions, no screen.
 *  Rules: at most 200 rows; a bad address and a repeated address are explained on their row and left out of what is sent. */
import type { GroupOption, InviteRole } from "./types";

export const MAX_BULK = 200;

/** Not a full check (the server has the last word): something, an at sign, a dot in the domain, no spaces. */
export function isEmail(s: string): boolean {
  return /^[^\s@,;<>()[\]]+@[^\s@,;<>()[\]]+\.[^\s@,;<>()[\]]{2,}$/.test(s.trim());
}

export type RawRow = { email: string; groupName: string | null };

/** Pasted text: one address per line, or several separated by commas, semicolons or spaces. */
export function parseEmails(text: string): RawRow[] {
  return text
    .split(/[\s,;]+/)
    .map((t) => t.replace(/^[<"']+|[>"']+$/g, "").trim())
    .filter(Boolean)
    .map((email) => ({ email, groupName: null }));
}

/** Split one CSV line; handles quotes and either a comma or a semicolon. */
function splitCsvLine(line: string, sep: string): string[] {
  const out: string[] = [];
  let cur = "";
  let quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (quoted) {
      if (c === '"' && line[i + 1] === '"') { cur += '"'; i++; }
      else if (c === '"') quoted = false;
      else cur += c;
    } else if (c === '"') quoted = true;
    else if (c === sep) { out.push(cur); cur = ""; }
    else cur += c;
  }
  out.push(cur);
  return out.map((s) => s.trim());
}

/** A CSV with the columns email and group (any order, the first row may be the column names). Returns null when it cannot be read. */
export function parseCsv(text: string): RawRow[] | null {
  const lines = text.replace(/^﻿/, "").split(/\r\n|\n|\r/).filter((l) => l.trim() !== "");
  if (lines.length === 0) return null;
  const sep = (lines[0].match(/;/g)?.length ?? 0) > (lines[0].match(/,/g)?.length ?? 0) ? ";" : ",";
  const first = splitCsvLine(lines[0], sep).map((c) => c.toLowerCase());
  const hasHeader = first.some((c) => ["email", "e-mail", "email address", "address"].includes(c));
  let emailAt = 0;
  let groupAt = 1;
  if (hasHeader) {
    emailAt = first.findIndex((c) => ["email", "e-mail", "email address", "address"].includes(c));
    groupAt = first.findIndex((c) => ["group", "team", "department"].includes(c));
  }
  const body = hasHeader ? lines.slice(1) : lines;
  const rows: RawRow[] = [];
  for (const line of body) {
    const cells = splitCsvLine(line, sep);
    const email = (cells[emailAt] ?? "").trim();
    if (!email) continue;
    const g = groupAt >= 0 ? (cells[groupAt] ?? "").trim() : "";
    rows.push({ email, groupName: g || null });
  }
  if (rows.length === 0) return null;
  // A file where nothing looks like an address is not the file we asked for.
  if (!rows.some((r) => isEmail(r.email))) return null;
  return rows;
}

export type DraftRow = {
  key: string;
  email: string;
  groupId: string | null;
  role: InviteRole;
  /** A plain-words problem found here, before the server is asked. */
  problem: string | null;
  /** A softer note (a group name we did not find); the row can still be made. */
  note: string | null;
  selected: boolean;
};

/** Turn raw rows into draft rows: trim, mark bad and repeated addresses, match group names to the layout, cap at 200. */
export function buildRows(raw: RawRow[], groups: GroupOption[], messages: { badAddress: string; listedTwice: string; groupMissing: (n: string) => string }, startKey = 0): { rows: DraftRow[]; cut: boolean } {
  const seen = new Set<string>();
  const kept = raw.slice(0, MAX_BULK);
  const rows = kept.map((r, i): DraftRow => {
    const email = r.email.trim();
    const lower = email.toLowerCase();
    let problem: string | null = null;
    if (!isEmail(email)) problem = messages.badAddress;
    else if (seen.has(lower)) problem = messages.listedTwice;
    else seen.add(lower);
    let groupId: string | null = null;
    let note: string | null = null;
    if (r.groupName) {
      const hit = groups.find((g) => g.name.toLowerCase() === r.groupName?.toLowerCase()) ?? groups.find((g) => g.path.toLowerCase() === r.groupName?.toLowerCase());
      if (hit) groupId = hit.id;
      else note = messages.groupMissing(r.groupName);
    }
    return { key: `r${startKey + i}`, email, groupId, role: "member", problem, note, selected: false };
  });
  return { rows, cut: raw.length > MAX_BULK };
}

/** Re-mark problems after rows were taken out or changed: a repeated address is only a problem for the later one. */
export function remark(rows: DraftRow[], messages: { badAddress: string; listedTwice: string }): DraftRow[] {
  const seen = new Set<string>();
  return rows.map((r) => {
    const lower = r.email.toLowerCase();
    let problem: string | null = null;
    if (!isEmail(r.email)) problem = messages.badAddress;
    else if (seen.has(lower)) problem = messages.listedTwice;
    else seen.add(lower);
    return { ...r, problem };
  });
}

/** The rows that will be sent: no problem found here. */
export const sendable = (rows: DraftRow[]) => rows.filter((r) => r.problem === null);
