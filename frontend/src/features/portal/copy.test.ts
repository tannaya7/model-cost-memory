/** The plain-language guards for the company portal: words we never show, a hint on every number and chart,
 *  and short sentences. They read the portal's own source files, so a new screen is checked the day it is added. */
import { describe, expect, it } from "vitest";
import * as copy from "./copy";
import { HINTS, NAV_ACCESS, NAV_LABELS, NAV_ORDER, SUBTITLES, TITLES } from "./copy";
import { openingTags, portalFiles, read, rel, sentencesOf, visibleStrings, wordsIn } from "./testing/scan";

/** From docs/company_portal/07_glossary.md, section 2: "Words we never show". */
const NEVER_SHOW = [
  "Wilson", "Newcombe", "k-anonymity", "differencing", "closure table", "DAG", "adjacency list", "hierarchy",
  "p50", "p90", "p95", "p99", "percentile", "rollup", "roll-up", "ingest", "ingestion", "pipeline", "telemetry",
  "OTLP", "OpenTelemetry", "fingerprint", "cardinality", "schema", "payload", "endpoint", "SDK", "snippet",
  "tenant", "multi-tenant", "workspace", "node", "subtree", "ancestor", "descendant", "RBAC", "ACL",
  "regression", "attribution", "retention", "anomaly", "baseline", "canary", "idempotent", "latency", "TTFT",
  "SKU", "tier", "entitlement", "provisioning", "COGS", "MoM", "YoY", "ARPU", "MRR", "OPEX", "suppressed",
  "organisation", "organisations", "org", "cohort", "stack trace",
];
const banned = new RegExp(`(?<![\\w-])(?:${NEVER_SHOW.map((w) => w.replace(/[-/\\^$*+?.()|[\]{}]/g, "\\$&")).join("|")})(?![\\w-])`, "i");

/** Every string in the dictionary, with sample values for the ones that take a value. */
function dictionaryStrings(): string[] {
  const out: string[] = [];
  const walk = (v: unknown) => {
    if (typeof v === "string") out.push(v);
    else if (typeof v === "function") out.push(String((v as (...a: unknown[]) => unknown)("$1,200", "Design", 3)));
    else if (Array.isArray(v)) v.forEach(walk);
    else if (v && typeof v === "object") Object.values(v).forEach(walk);
  };
  walk(copy);
  return out;
}
const allText = () => [...dictionaryStrings(), ...portalFiles().flatMap((f) => visibleStrings(read(f)))];

describe("words we never show", () => {
  it("catches a banned word and leaves ordinary words alone", () => {
    for (const bad of ["The p99 call", "Pick a node", "Open the workspace", "k-anonymity is on", "A rollup of teams", "Send the payload"]) expect(banned.test(bad), bad).toBe(true);
    for (const good of ["Pick a group", "Open the company layout", "Hidden for privacy", "A person counts once", "The tiered pricing"]) expect(banned.test(good), good).toBe(false);
  });

  it("is absent from every dictionary string and every sentence in the portal's screens and components", () => {
    const hits = allText().filter((s) => banned.test(s));
    expect(hits).toEqual([]);
  });
});

describe("the dictionary", () => {
  it("keeps every hint to 140 characters or fewer", () => {
    const long = Object.entries(HINTS).filter(([, v]) => v.length > 140);
    expect(long).toEqual([]);
  });

  it("gives every nav item a name from the glossary and a role list; the page about the layout is Company layout", () => {
    expect(NAV_LABELS.tree).toBe("Company layout");
    expect(NAV_LABELS.alerts).toBe("Alerts");
    for (const k of NAV_ORDER) expect(NAV_ACCESS[k].length, k).toBeGreaterThan(0);
  });

  it("gives every screen a title and a 'who is this page for' line that starts with 'For '", () => {
    for (const k of Object.keys(SUBTITLES) as Array<keyof typeof SUBTITLES>) {
      expect(SUBTITLES[k], k).toMatch(/^For /);
      expect(TITLES[k], k).toBeTruthy();
    }
  });

  it("says 'Fewer than 5', never a count", () => {
    expect(copy.STATES.hiddenReason).toBe("Hidden to protect privacy: fewer than 5 people.");
    expect(copy.STATES.hiddenReason).not.toMatch(/\d of \d/);
  });
});

describe("every number and chart has a hint", () => {
  const files = portalFiles().filter((f) => f.endsWith(".tsx"));
  it("finds the tags it should be checking", () => {
    const tiles = files.flatMap((f) => openingTags(read(f), "StatTile"));
    const charts = files.flatMap((f) => openingTags(read(f), "ChartWithTable"));
    expect(tiles.length).toBeGreaterThanOrEqual(4);
    expect(charts.length).toBeGreaterThanOrEqual(1);
    expect(openingTags('<StatTile label="a" hint="home.spent" value={x => 1} />', "StatTile")).toHaveLength(1);
  });

  it("fails a StatTile used without a hint, and a chart used without a hint or a sentence", () => {
    const bad = (name: string, props: string[]) =>
      files.flatMap((f) => openingTags(read(f), name).filter((t) => props.some((p) => !new RegExp(`\\s${p}=`).test(t)))).map((t) => t.slice(0, 80));
    expect(bad("StatTile", ["hint", "label"])).toEqual([]);
    expect(bad("ChartWithTable", ["hint", "sentence", "summary"])).toEqual([]);
    expect(!/\shint=/.test('<StatTile label="x" value="1" />')).toBe(true); // the check itself works
  });

  it("only points at hints that exist and are not empty", () => {
    for (const f of files) {
      for (const m of read(f).matchAll(/\bhint="([a-z]+\.[A-Za-z]+)"|<Explain id="([a-z]+\.[A-Za-z]+)"/g)) {
        const key = (m[1] ?? m[2]) as keyof typeof HINTS;
        expect(HINTS[key], `${rel(f)}: ${key}`).toBeTruthy();
      }
    }
  });
});

describe("sentence length", () => {
  it("keeps sentences short: a warning above 25 words, a failure above 40", () => {
    const long: string[] = [];
    for (const s of allText()) for (const sentence of sentencesOf(s)) if (wordsIn(sentence) > 25) long.push(`${wordsIn(sentence)} words: ${sentence}`);
    if (long.length) console.warn(`Sentences over 25 words (keep them short):\n${long.join("\n")}`);
    expect(long.filter((l) => parseInt(l, 10) > 40)).toEqual([]);
  });
});
