import type { Rule } from "./types";

/** What the editor shows: one switch or field per everyday rule, plus an advanced JSON Schema box. */
export type EditorState = {
  notEmpty: boolean;
  validJson: boolean;
  keys: string; // field names, comma separated
  maxLength: string;
  forbidden: string; // one text per line
  pattern: string;
  patternMust: "match" | "not_match";
  notCutOff: boolean;
  schema: string; // JSON Schema text (advanced)
};

export const EMPTY_STATE: EditorState = {
  notEmpty: false, validJson: false, keys: "", maxLength: "", forbidden: "", pattern: "", patternMust: "match", notCutOff: false, schema: "",
};

const list = (text: string, split: RegExp) => text.split(split).map((s) => s.trim()).filter(Boolean);

/** The rules the editor describes, or an error in plain words (a schema box that is not JSON, a length that is not a number). */
export function toRules(s: EditorState): { rules: Rule[] } | { error: string } {
  const rules: Rule[] = [];
  if (s.notEmpty) rules.push({ type: "non_empty" });
  if (s.validJson) {
    rules.push({ type: "json_valid" });
    const keys = list(s.keys, /[,\n]/);
    if (keys.length) rules.push({ type: "required_keys", keys });
  }
  if (s.maxLength.trim()) {
    const max = Number(s.maxLength);
    if (!Number.isInteger(max) || max < 0) return { error: "Max length must be a whole number of characters." };
    rules.push({ type: "length", max });
  }
  const bad = list(s.forbidden, /\n/);
  if (bad.length) rules.push({ type: "forbidden", strings: bad });
  if (s.pattern.trim()) rules.push({ type: "regex", pattern: s.pattern.trim(), must: s.patternMust });
  if (s.notCutOff) rules.push({ type: "finish_ok" });
  if (s.schema.trim()) {
    try {
      const schema = JSON.parse(s.schema);
      if (schema === null || typeof schema !== "object" || Array.isArray(schema)) throw new Error("not an object");
      rules.push({ type: "json_schema", schema });
    } catch {
      return { error: "The JSON Schema is not valid JSON. Check the brackets and quotes." };
    }
  }
  if (rules.length === 0) return { error: "Pick at least one rule." };
  return { rules };
}

/** The editor state for saved rules. Rules the editor has no field for (for example a minimum length) are kept in `rest`. */
export function fromRules(rules: Rule[]): { state: EditorState; rest: Rule[] } {
  const state: EditorState = { ...EMPTY_STATE };
  const rest: Rule[] = [];
  for (const r of rules) {
    if (r.type === "non_empty") state.notEmpty = true;
    else if (r.type === "json_valid") state.validJson = true;
    else if (r.type === "required_keys") { state.validJson = true; state.keys = r.keys.join(", "); }
    else if (r.type === "length" && r.min === undefined && r.max !== undefined) state.maxLength = String(r.max);
    else if (r.type === "forbidden") state.forbidden = r.strings.join("\n");
    else if (r.type === "regex") { state.pattern = r.pattern; state.patternMust = r.must; }
    else if (r.type === "finish_ok") state.notCutOff = true;
    else if (r.type === "json_schema") state.schema = JSON.stringify(r.schema, null, 2);
    else rest.push(r);
  }
  return { state, rest };
}

const WORDS: Record<string, string> = {
  empty: "The answer is empty.",
  not_json: "The answer is not valid JSON.",
  not_object: "The answer is JSON, but not an object with fields.",
  too_short: "The answer is shorter than the minimum.",
  too_long: "The answer is longer than the maximum.",
  regex_no_match: "The answer does not match the pattern.",
  regex_matched: "The answer matches a pattern it must not match.",
  cut_off: "The answer was cut off at the length limit.",
};

/** A reason code in plain words. Codes never carry the answer's content, only a field name, a path or a position. */
export function reasonText(code: string): string {
  if (WORDS[code]) return WORDS[code];
  const [kind, detail = ""] = code.split(":");
  if (kind === "missing_key") return `The field "${detail}" is missing.`;
  if (kind === "forbidden") return `The answer contains a text you listed (number ${Number(detail) + 1}).`;
  if (kind === "schema_missing") return `The required field "${detail}" is missing.`;
  if (kind === "schema_type") return `"${detail}" has the wrong kind of value.`;
  if (kind === "schema_enum") return `"${detail}" is not one of the allowed values.`;
  if (kind === "schema_short") return `"${detail}" is too short.`;
  if (kind === "schema_long") return `"${detail}" is too long.`;
  return code;
}
