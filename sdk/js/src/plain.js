/**
 * Plain-words helpers for the terminal: the same wording rules as the website (docs/company_portal/07_glossary.md, section 8).
 * Every error says what went wrong, why in one line, and the exact next thing to type. No stack traces unless `--details`.
 */

/** Prints an error in three parts. `detail` is the raw technical text: shown only when `details` is on. */
export function fail(out, { what, why = null, next = null, detail = null, details = false }) {
  out(what);
  if (why) out(`Why: ${why}`);
  if (next) out(`Next: ${next}`);
  if (detail && details) out(`Technical detail: ${String(detail).split("\n")[0]}`);
  else if (detail) out("(For technical detail, add --details.)");
}

/** The user's own words for a path: forward and back slashes both work, drive letters compare without case. */
export const normalisePath = (p) => {
  const text = String(p).replace(/\\/g, "/").replace(/\/+$/, "");
  return /^[a-zA-Z]:/.test(text) ? text.toLowerCase() : text; // Windows paths ignore capital letters
};

/** True when `child` is the folder `parent` or lies inside it. Works for Windows and POSIX style paths. */
export function isInside(parent, child) {
  const a = normalisePath(parent);
  const b = normalisePath(child);
  return b === a || b.startsWith(a + "/");
}

/** Keeps a long path readable in one line of words. */
export const shortKey = (key) => (key ? key.slice(0, 4) + "..." : "");

export const HELP_MAIN = [
  "TokenHeron: see what your AI use costs and where it can cost less.",
  "",
  "What you can do",
  "  join <code>     Join your company and start counting your AI calls.",
  "  connect <tool>  Count the AI calls of a tool you already use.",
  "  check           See if everything is set up and working.",
  "  login           Save your dashboard address and project key here.",
  "  run <file>      Start an app and count its AI calls.",
  "  undo            Put back what TokenHeron changed.",
  "  add-to-app      Add one line to your own app so its calls are counted.",
  "",
  "We never read what you type or what the AI answers.",
  "We count calls, models and cost.",
  "",
  "Example:  npx tokenheron join ACME-4F7K-92QX",
  "More help for one command:  npx tokenheron join --help",
];

export const HELP = {
  join: [
    "npx tokenheron join <code>",
    "  Join your company and start counting your AI calls.",
    "  What it does: signs you in with your code, finds the AI tools on",
    "                this computer, asks before changing anything, then",
    "                turns counting on.",
    "  What it never does: read or send what you type or what the AI answers.",
    "                It never writes into your own code folders.",
    "  Example:   npx tokenheron join ACME-4F7K-92QX",
    "  Options:   --yes          do not ask questions (for scripts)",
    "             --look-only    show what would change; change nothing",
    "             --details      show technical detail if something goes wrong",
    "             --address      the web address of your company dashboard",
    "  To undo:   npx tokenheron undo",
  ],
  connect: [
    "npx tokenheron connect <tool>",
    "  Count the AI calls of one tool you already use.",
    "  Tools: claude-code, gemini-cli, codex (preview)",
    "  What it never does: read or send what you type or what the AI answers",
    "                (unless you ask for it with --include-text).",
    "  Example:   npx tokenheron connect claude-code",
    "  Options:   --look-only      show the change and write nothing",
    "             --yes            do not ask questions",
    "             --replace        switch settings that point somewhere else",
    "             --include-text   also send what is typed and answered, with",
    "                              secrets blanked. Off by default.",
    "             --key            your project key",
    "             --address        your dashboard address",
    "             --details        show technical detail",
    "  To undo:   npx tokenheron undo claude-code",
  ],
  check: [
    "npx tokenheron check",
    "  See if everything is set up. Each line says OK or Needs fixing,",
    "  and what to type next. It sends no AI calls and never shows your key.",
    "  Example:   npx tokenheron check",
    "  Options:   --address  --key  --details",
  ],
  login: [
    "npx tokenheron login",
    "  Save your dashboard address and project key on this computer.",
    "  The key is hidden as you type and is never shown again.",
    "  Example:   npx tokenheron login --address https://my-dashboard.example.com",
    "  Options:   --address     your dashboard address",
    "             --for-worker  save the key for a Cloudflare app you run here",
    "             --folder      the app's folder (with --for-worker)",
    "  To undo:   npx tokenheron login --undo",
  ],
  run: [
    "npx tokenheron run <file>",
    "  Start an app and count its AI calls, without changing your code.",
    "  What it never does: change your files.",
    "  Example:   npx tokenheron run app.js",
    "  To undo:   just start the app the usual way.",
  ],
  undo: [
    "npx tokenheron undo [tool]",
    "  Put back what TokenHeron changed on this computer, byte for byte.",
    "  It does not remove you from your company (ask your admin for that).",
    "  Example:   npx tokenheron undo",
    "  One tool:  npx tokenheron undo claude-code",
    "  Options:   --yes (do not ask)  --look-only  --replace  --details",
  ],
  "add-to-app": [
    "npx tokenheron add-to-app",
    "  Add one line to your own app so TokenHeron can count its AI calls.",
    "  It shows the change first, asks, and saves a copy of each file.",
    "  What it never does: change the rest of your code, or write your key.",
    "  Example:   npx tokenheron add-to-app --folder my-app",
    "  Options:   --look-only  --yes  --folder  --file  --address  --details",
    "  To undo:   npx tokenheron undo",
  ],
  "sample-usage": [
    "npx tokenheron sample-usage   (for developers)",
    "  Waits for one sample of usage from a tool and saves it to a file.",
    "  Nothing leaves this computer.",
    "  Example:   npx tokenheron sample-usage --port 4319 --out sample.jsonl",
  ],
};

export const SHORT_USAGE = [
  "Join your company: npx tokenheron join <code>",
  "",
  "  join       Join your company and start counting your AI calls.",
  "  connect    Count the AI calls of a tool you already use.",
  "             Example: npx tokenheron connect claude-code",
  "  check      See if everything is set up and working.",
  "  login      Save your dashboard address and project key here.",
  "  undo       Put back what TokenHeron changed.",
  "",
  "More help: npx tokenheron --help",
];

export const WHAT_IS_SENT = "What is sent: how many calls, which model, how long, and if it worked.";
export const NEVER_SENT = "What is never sent: what you type or what the AI answers.";

/** The plain-words preview of one change to one tool's settings file. */
export function previewLines({ label, path, existed, count, backupName, sendText = false }) {
  return [
    `We will ${existed ? "change" : "create"} ONE file: ${path}`,
    `We will add ${count} lines so ${label} counts its AI calls (how many, which model, how long, did it work).`,
    sendText ? "We will ALSO send what you type and what the AI answers, with secrets blanked." : "We will NOT send what you type or what the AI answers.",
    existed ? `A copy of the file is saved first as ${backupName}.` : "The file is new, so there is nothing to copy first.",
  ];
}

/**
 * Shows the plain preview, optionally the exact change, then asks. Returns "go", "preview" (look-only) or "skipped".
 * `ask` is null when nobody can be asked (scripts): the change then goes ahead, as it always did.
 */
export async function review({ label, command, lines, exact, details = false, offerExact = false, dryRun = false, yes = false, ask = null, out }) {
  lines.forEach((l) => out(l));
  if (details) out(exact);
  else if (offerExact && ask && !yes && (await ask("Show the exact change first? [y/N] "))) out(exact);
  if (dryRun) {
    out("That was a preview. Nothing was changed.");
    return "preview";
  }
  if (ask && !yes && !(await ask(`Go ahead and connect ${label}? [y/N] `))) {
    out(`Skipped: ${label}. Nothing was changed.`);
    out(`You can connect it later with: npx tokenheron connect ${command}`);
    return "skipped";
  }
  return "go";
}

export const damaged = (out, path) => {
  out("Your settings file looks damaged, so we did not touch it.");
  out(`File: ${path}`);
  out("Next: open it and fix it, or rename it, then run the same command again.");
};

export const ALREADY = "Already connected. Nothing to change.";
