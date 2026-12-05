# tokenheron

Sends a copy of each AI call to a TokenHeron dashboard, so you can see what your calls cost and whether a cheaper model would have been
good enough. It never throws into your app and never waits for the network.

```
npm install tokenheron
```

(Beta: install from the package file for now, `npm install ./tokenheron-0.0.1-beta.1.tgz`. `npx tokenheron connect claude-code|gemini-cli`
connects those coding tools; `connect codex` is a preview that receives Codex events but skips them. ChatGPT and other chat websites are not captured.)

**Join your company with one line.** Your admin gives you a code. Run `npx tokenheron join <code>`. It says what it will do and asks first, finds the AI tools on
this computer (Claude Code, Gemini CLI, Codex), and turns counting on for each one you agree to. It never reads what you type or what the AI answers.
`npx tokenheron join <code> --look-only` shows what would change and changes nothing. `npx tokenheron undo` puts every settings file back as it was. For one tool only: `npx tokenheron connect claude-code --address ADDRESS --key KEY`.

**You do not have to write any code.** Run `npx tokenheron add-to-app` (older name: `init`) in your project folder. It finds your Cloudflare Worker (even in a
sub-folder) or Node app, shows you everything it would change, and asks first.

- **Cloudflare Workers:** any module Worker, written any way, frameworks included. It adds one small generated file,
  `tokenheron.worker.js`, that wraps your Worker, changes the one `main` line of your wrangler config to start through it, and adds your
  dashboard address under `[vars]` (give it with `--address`, or type it when asked). Your own code is not touched. The one thing left for you
  is the key, which is never written to a file: `npx wrangler secret put TOKENHERON_API_KEY`.
- **Node:** an ES-module app gets one import at the top of its entry file; a CommonJS app has its `start` script changed to
  `node --import tokenheron/register ...`.

`--look-only` only shows the change, `--yes` applies without asking, and `npx tokenheron undo` puts everything back (it keeps a backup of each file it
changes). If your project is something it cannot handle safely, it changes nothing and tells you why. It never writes your key. Afterwards,
`npx tokenheron check` (older name: `doctor`) checks your two settings and that the dashboard accepts your key.

**Save your address and key with one command, no file or environment variable to edit.** `npx tokenheron login --address ADDRESS` asks for
your project key at a hidden prompt (it is never printed, never on the command line, never in your code) and saves both where the package
already looks (`~/.tokenheron/config`). For a Worker you run on your own computer, `npx tokenheron login --for-worker` sets the key in the Worker's
`.dev.vars`; a deployed Worker keeps its key on Cloudflare: `npx wrangler secret put TOKENHERON_API_KEY`. `--undo` removes what login saved.

**By hand, if you prefer — Node.** Add one line at the very top of the first file your app runs, or none at all:

```js
import "tokenheron/register";
// or, with no code change:   node --import tokenheron/register app.js
```

**By hand, if you prefer — Cloudflare Workers.** Add the import at the top of your main file and one line inside your `fetch` handler:

```js
import { instrument } from "tokenheron/edge";

export default {
  async fetch(request, env, ctx) {
    instrument(env, ctx, { fetch: true }); // fetch: true = AI calls made with a plain fetch()
    // ... your code, unchanged
  },
};
```

Set two settings once: `TOKENHERON_API_URL` (the address of your TokenHeron server) and `TOKENHERON_API_KEY` (your project key). On
Workers, put the address under `[vars]` in `wrangler.toml` and store the key with `wrangler secret put TOKENHERON_API_KEY`.

**What is sent.** For each call: the model, tokens in and out, tokens read from the cache, how long it took, and whether it worked, plus a
scrambled fingerprint of your own fixed instructions and the file and function of the call. The text of your end users' questions and
answers is not sent unless you set `TOKENHERON_SEND_TEXT=true`.

**What it never does.** It never changes your code, your settings or your provider traffic, and it never blocks or reroutes a call.

Optional: name a task in code with `await task("read-invoices", () => doTheWork())` (`import { task } from "tokenheron"`).

## Licence

MIT
