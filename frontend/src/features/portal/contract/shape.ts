/** Test helper: the "shape" of a JSON answer, so two answers can be compared without comparing values.
 *  Objects compare by key names; arrays by the shape of their first element; null matches anything (a value that is
 *  sometimes empty is still the same field). */
export type Shape = string | Shape[] | { [k: string]: Shape };

export function shapeOf(v: unknown): Shape {
  if (v === null || v === undefined) return "null";
  if (Array.isArray(v)) return v.length ? [shapeOf(v[0])] : [];
  if (typeof v === "object") return Object.fromEntries(Object.keys(v as object).sort().map((k) => [k, shapeOf((v as Record<string, unknown>)[k])]));
  return typeof v;
}

/** The differences between what the real server sends and what a mock sends: a key the mock lacks or invents, or a changed kind of value. */
export function shapeDiff(real: unknown, mock: unknown, path = "$"): string[] {
  if (real === null || real === undefined || mock === null || mock === undefined) return [];
  if (Array.isArray(real) || Array.isArray(mock)) {
    if (!(Array.isArray(real) && Array.isArray(mock))) return [`${path}: array vs ${typeof (Array.isArray(real) ? mock : real)}`];
    if (!real.length || !mock.length) return [];
    return shapeDiff(real[0], mock[0], `${path}[]`);
  }
  if (typeof real === "object" && typeof mock === "object") {
    const a = real as Record<string, unknown>, b = mock as Record<string, unknown>;
    const out: string[] = [];
    for (const k of Object.keys(a)) if (!(k in b)) out.push(`${path}.${k}: missing in mock`);
    for (const k of Object.keys(b)) if (!(k in a)) out.push(`${path}.${k}: only in mock`);
    for (const k of Object.keys(a)) if (k in b) out.push(...shapeDiff(a[k], b[k], `${path}.${k}`));
    return out;
  }
  return typeof real === typeof mock ? [] : [`${path}: ${typeof real} vs ${typeof mock}`];
}
