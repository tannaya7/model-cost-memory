/** What the connect guide shows for the recorder package.
 *  PLACEHOLDER package name (tokenheron, same for npm and pip): the real name is not decided and nothing is published yet.
 *  Every line here is checked against sdk/js/src/{auto,edge,register}.js and sdk/python/src/tokenheron. */

export type PackageLanguage = "python" | "node" | "edge";

export const PACKAGE_LANGUAGES: Array<{ value: PackageLanguage; label: string }> = [
  { value: "python", label: "Python" },
  { value: "node", label: "Node" },
  { value: "edge", label: "Cloudflare Workers" },
];

export const PACKAGE_INSTALL: Record<PackageLanguage, string> = {
  python: "pip install tokenheron",
  node: "npm install tokenheron",
  edge: "npm install tokenheron",
};

/** The ONE startup line. */
export const PACKAGE_STARTUP: Record<PackageLanguage, string> = {
  python: "import tokenheron\ntokenheron.instrument()\n\n# or, with no code change at all:\n#   python -m tokenheron run app.py",
  node: 'import "tokenheron/register"\n\n// or, with no code change at all:\n//   node --import tokenheron/register app.js',
  edge: 'import { instrument } from "tokenheron/edge";\n\n// at the top of your fetch handler:\ninstrument(env, ctx, { fetch: true });   // fetch: true = calls made with a plain fetch()\n\n// calls made through an AI library (for example OpenAI) are picked up by naming it:\n//   instrument(env, ctx, { sdks: [OpenAI] })\n// or by wrapping one client:   const heron = instrument(env, ctx);  heron.wrap(client)',
};

export const PACKAGE_ENV = 'TOKENHERON_API_URL="https://your-dashboard-address"\nTOKENHERON_API_KEY="your project key (Settings)"';

export const PACKAGE_INSTALL_NOTE =
  "Until it is, the install lines above will not work. Install from the files you were given instead, for example npm install ./tokenheron-0.0.1-beta.1.tgz or pip install tokenheron-0.0.1b1-py3-none-any.whl.";

export const PACKAGE_OPTIONAL_TASK =
  'Optional: if you already named a task here, you can tie calls to it in code. Python: with tokenheron.task("name"): ... JavaScript: await task("name", () => doTheWork()) (import { task } from "tokenheron/auto"). You never have to.';

export const PACKAGE_LIMITS = [
  "Calls from an AI client your app created before the startup line ran are missed: pass that client to wrap(client) (JavaScript) or create it after the startup line.",
  "Streamed answers are recorded too. If OpenAI does not report usage for a stream, the size is estimated.",
  "Only a scrambled fingerprint of your own fixed instructions is sent. Your end users' text is not sent unless you set TOKENHERON_SEND_TEXT=true.",
];

export const PACKAGE_STEPS = ["Install the package", "Set it up with one command", "Save your address and key"] as const;

export const PACKAGE_THEN = "Then name your groups";

/** Where the ONE startup line goes, in plain words: the first file the app runs, at the very top. */
export const PACKAGE_STARTUP_WHERE: Record<PackageLanguage, string> = {
  python: "Put it at the very top of the first file your app runs: the one you start with python, often app.py or main.py. Nothing else in your code changes.",
  node: "Put it at the very top of the first file your app runs: the one you start with node, often index.js or server.js. Nothing else in your code changes.",
  edge: "Put it at the top of your worker's main file (the one named in wrangler.toml, often src/index.js), inside the fetch handler. Nothing else in your code changes.",
};

/** The two settings, with the real address and key when they are known (the key only on the screen that just made it). */
export function packageEnv(url?: string, key?: string): string {
  return `TOKENHERON_API_URL="${url || "https://your-dashboard-address"}"\nTOKENHERON_API_KEY="${key || "your project key (Settings)"}"`;
}

export const PACKAGE_LAUNCHER = "No code change at all: start your app through the package instead. Python: python -m tokenheron run app.py";

export const PACKAGE_NEXT = [
  "Run your app and use it once. Its first AI calls show up as New groups of AI calls on the AI tasks page.",
  "You name each group once. There is nothing to confirm for each call.",
];

export const PACKAGE_RECORDED = [
  "For each call: the model, tokens in and out, tokens read from the cache, how long it took, whether it worked, and the cost at list price.",
  "The text of the question and the answer is not sent, unless you set TOKENHERON_SEND_TEXT=true.",
];

export const KEY_ONCE_NOTE = "The key is shown only while this page is open. If you leave, make a new key in Settings (the old one stops working).";

/** The no-typing way to add the startup line: it shows the change, asks first, backs the file up and can undo. Written once, in plain words. */
export const PACKAGE_INIT: Record<PackageLanguage, string> = {
  python: "python -m tokenheron add-to-app",
  node: "npx tokenheron add-to-app",
  edge: "npx tokenheron add-to-app",
};

export const PACKAGE_INIT_NOTE =
  "You do not have to write any code. Run this in your project folder and the package sets itself up: it shows you exactly what it would change, asks first, and keeps a backup. Add --look-only to only look, and the word undo puts everything back. Afterwards, check your settings with the same command and the word check instead of add-to-app.";

/** Who it works for, in three honest groups. Matches what `add-to-app` (older name: init) really does in sdk/js/src/init.js and src/agent_memory/init_app.py, and nothing more. */
export const PACKAGE_COVERAGE = {
  works: [
    "Python apps: the command adds the two startup lines for you, or you add nothing and start the app with python -m tokenheron run app.py",
    "Node apps: the command adds the startup line for you (ES modules), or changes your start script (CommonJS)",
    "Cloudflare Workers, any module Worker and any way it is written, frameworks included: the command adds one small generated file, changes one line of your wrangler config and adds your dashboard address there. Your own code is not touched",
    "Claude Code and Gemini CLI on a flat plan: one pasted connect line",
    "Companies and teams: every person uses the same commands, in a company project made by an admin or in a personal project",
  ],
  byHand: [
    "A Node start script that is not a plain node file.js (nodemon, tsx and similar): start the app through the package with node --import tokenheron/register",
    "Several Workers or several entry files in one project: the command lists them and you choose with --dir or --entry",
    "Workers written in the older addEventListener style: they cannot be wrapped until they use the module style",
    "Next.js, Vercel, AWS Lambda, Bun and Deno: not tested yet. It may work, but we have not checked, so we do not promise it",
  ],
  notSupported: [
    "Browser or mobile apps that call an AI provider directly. The key would be exposed. Send the calls through your own server first, then connect that server",
    "Other languages such as Go, Java, Ruby or PHP: there is no package. You can send the same numbers to your dashboard yourself",
    "AI calls made outside your own code, such as hosted tools you do not control",
  ],
} as const;

export const PACKAGE_COVERAGE_HEADINGS = {
  works: "Works now",
  byHand: "Works, with one extra step from you",
  notSupported: "Not supported",
} as const;

/** Step 2: the command that connects the app. Only a Worker's setup takes the address (it goes into the Worker's wrangler config). */
export function packageInitCommand(language: PackageLanguage, url?: string): string {
  return language === "edge" ? `${PACKAGE_INIT.edge} --address ${url || "YOUR_DASHBOARD_ADDRESS"}` : PACKAGE_INIT[language];
}

/** Step 3: the command(s) that save the address and key. The key is typed at a hidden prompt: never on the command line, never in code. */
export function packageKeyCommand(language: PackageLanguage, url?: string): string {
  const address = url || "YOUR_DASHBOARD_ADDRESS";
  if (language === "python") return `python -m tokenheron login --address ${address}`;
  if (language === "node") return `npx tokenheron login --address ${address}`;
  return "# A Worker you deploy keeps the key on Cloudflare:\nnpx wrangler secret put TOKENHERON_API_KEY\n\n# A Worker you run on your own computer (wrangler dev) keeps it in .dev.vars:\nnpx tokenheron login --for-worker";
}

export const PACKAGE_KEY_NOTE =
  "It asks for your project key. What you type is hidden, and the key is never printed or written into your code. Copy the key from Settings, API keys (or from the box above if you just made this project). Afterwards, the same command with the word check (npx tokenheron check, or python -m tokenheron check) checks that everything is in place.";

export const PACKAGE_BY_HAND_TITLE = "Prefer to do it by hand?";

/** Which setup is for whom. The package is for people who pay per token; the others have their own commands. */
export const SETUP_BY_USER = [
  { who: "You pay per token (you have an API key)", what: "The package, below: install it, set it up with one command, save your key. No code to write." },
  { who: "You pay a monthly plan (Claude Code or Gemini CLI)", what: "One connect command from the Connect a flat-plan tool card. No code to write, and it can be undone with --undo." },
  { who: "You are in a company or team", what: "Admins make the company's projects. Everybody else makes a personal project with the same commands, then switches on Count my usage toward my team. An admin sees totals by team, never anyone's prompts or answers in the app and never one person's usage, and a team under five people stays hidden." },
] as const;
