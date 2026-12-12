// Kept by hand on purpose: this is the strict, editor-friendly union of the rule kinds the dashboard can build. The contract types the
// rules loosely (a list of objects), and the server validates every rule on save (see src/agent_memory/checks/rules.py).

export type Rule =
  | { type: "non_empty" }
  | { type: "json_valid" }
  | { type: "json_schema"; schema: Record<string, unknown> }
  | { type: "required_keys"; keys: string[] }
  | { type: "regex"; pattern: string; must: "match" | "not_match" }
  | { type: "length"; min?: number; max?: number }
  | { type: "forbidden"; strings: string[] }
  | { type: "finish_ok" };

export type RulesConfig = { rules: Rule[] };

/** What the sample tester gets back: pass or fail and short codes, never the sample's content. */
export type CheckPreview = { passed: boolean; reasons: string[] };
