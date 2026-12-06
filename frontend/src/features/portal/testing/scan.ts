/** Helpers for the copy tests: read the portal's own source files and pull out what a person can read.
 *  Used only by tests; lives apart so the scans skip it. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";

const SRC = join(__dirname, "..", "..", "..");
export const PORTAL_ROOTS = [join(SRC, "features", "portal"), join(SRC, "screens", "portal"), join(SRC, "mocks", "portal")];
const SKIP = [/\.test\.tsx?$/, /[\\/]testing[\\/]/, /[\\/]api[\\/]types\.ts$/, /\.d\.ts$/];

export function portalFiles(): string[] {
  const walk = (dir: string): string[] =>
    readdirSync(dir).flatMap((name) => {
      const full = join(dir, name);
      if (statSync(full).isDirectory()) return walk(full);
      return /\.tsx?$/.test(name) && !SKIP.some((re) => re.test(full)) ? [full] : [];
    });
  return PORTAL_ROOTS.flatMap((r) => walk(r));
}
export const rel = (file: string) => relative(SRC, file).replace(/\\/g, "/");
export const read = (file: string) => readFileSync(file, "utf8");

export function stripComments(src: string): string {
  return src.replace(/\/\*[\s\S]*?\*\//g, " ").replace(/(^|[^:\\"'`])\/\/[^\n]*/g, "$1");
}

/** Strings a person could read: quoted text with a space in it, and the text between JSX tags. Code is left out. */
export function visibleStrings(src: string): string[] {
  const code = stripComments(src).replace(/^\s*import[^\n]*$/gm, "");
  const out: string[] = [];
  for (const m of code.matchAll(/"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g)) out.push(m[1] ?? m[2] ?? m[3] ?? "");
  for (const m of code.matchAll(/>([^<>{}]*[A-Za-z][^<>{}]*)</g)) out.push(m[1]);
  return out
    .filter((s) => !/[;]|=>|&&|\|\||===|!==/.test(s))
    .map((s) => s.replace(/\$\{[^}]*\}/g, "X").replace(/\s+/g, " ").trim())
    .filter((s) => /\s/.test(s))
    // A list of style class names is code: every word has a dash, a colon, a bracket or a digit, or is a short style word.
    .filter((s) => !s.split(" ").every((w) => /^[a-z0-9:/\[\]()%#,.!@*&>_+=~'"-]+$/.test(w) && (/[-:[\]/0-9]/.test(w) || /^(flex|grid|block|inline|hidden|relative|absolute|fixed|sticky|truncate|italic|underline|contents|border|rounded|shadow|font-mono|tabular|panel)$/.test(w))));
}

/** The opening tag of every `<Name ...>` in a file, as text, so a test can check which props it was given. */
export function openingTags(src: string, name: string): string[] {
  const code = stripComments(src);
  const tags: string[] = [];
  let from = 0;
  for (;;) {
    const at = code.indexOf(`<${name}`, from);
    if (at < 0) break;
    const next = code[at + name.length + 1];
    if (next && /[A-Za-z0-9]/.test(next)) {
      from = at + 1;
      continue;
    }
    let depth = 0;
    let quote = "";
    let i = at + name.length + 1;
    for (; i < code.length; i++) {
      const c = code[i];
      if (quote) {
        if (c === quote && code[i - 1] !== "\\") quote = "";
      } else if (c === '"' || c === "'" || c === "`") quote = c;
      else if (c === "{") depth++;
      else if (c === "}") depth--;
      else if (c === ">" && depth === 0 && code[i - 1] !== "=") break;
    }
    tags.push(code.slice(at, i + 1));
    from = i;
  }
  return tags;
}

export const wordsIn = (s: string) => s.split(/\s+/).filter(Boolean).length;
export const sentencesOf = (s: string) => s.split(/(?<=[.!?])\s+/).map((x) => x.trim()).filter(Boolean);
